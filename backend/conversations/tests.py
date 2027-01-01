"""
A creator reads the visitor chats of their own bots, without the visitors' session ids.
A class on one address can open a public bot.
"""

from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from access_codes.models import SubscriptionCode, SubscriptionCodeAcceptance
from bots.models import Bot, BotGroup

VISITOR_CHAT = {
    'conversationId': 'park-chat',
    'title': 'Yosemite trails',
    'createdAt': '2026-12-01T10:00:00+00:00',
    'messageCount': 4,
    'botId': 1,
}


def _creator(name, dare_id):
    user = get_user_model().objects.create_user(
        email=f'{name}@example.com', name=name, password='local-test', external_user_id=dare_id,
    )
    user._cached_role = 'CREATOR'
    return user


@patch('utils.dare_api.conversations.requests.get')
class VisitorChatTests(APITestCase):
    def setUp(self):
        self.owner = _creator('owner', 1)
        self.collaborator = _creator('collaborator', 2)
        self.other_creator = _creator('other', 3)
        group = BotGroup.objects.create(owner=self.owner, title='National parks')
        group.collaborators.add(self.collaborator)
        self.bot = Bot.objects.create(
            user=self.owner, bot_group=group, title='Ranger', subject='Parks', topic='Trails',
        )
        self.url = f'/api/conversations/bot-groups/{group.pk}/bots/{self.bot.pk}'

    def _get(self, user, path):
        self.client.force_authenticate(user)
        return self.client.get(f'{self.url}/{path}/', HTTP_AUTHORIZATION='Bearer dare-token')

    def test_the_bots_creators_list_visitor_chats_without_session_ids(self, dare_get):
        dare_get.return_value = Mock(
            status_code=200,
            json=lambda: {'conversations': [{**VISITOR_CHAT, 'sessionId': 'visitor-session'}]},
        )
        for user in (self.owner, self.collaborator):
            with self.subTest(user=user.name):
                response = self._get(user, 'anonymous-conversations')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['conversations'], [VISITOR_CHAT])

    def test_another_creator_is_refused(self, dare_get):
        for path in ('anonymous-conversations', 'conversations/park-chat/messages'):
            with self.subTest(path=path):
                self.assertEqual(self._get(self.other_creator, path).status_code, 403)
        dare_get.assert_not_called()

    def test_messages_are_requested_for_the_authorized_bot(self, dare_get):
        dare_get.return_value = Mock(status_code=200, json=lambda: {'messages': []})
        self.assertEqual(self._get(self.owner, 'conversations/park-chat/messages').status_code, 200)
        self.assertEqual(dare_get.call_args.kwargs['params'], {'bot_id': self.bot.pk})

    def test_a_creator_sees_only_people_who_use_the_bot(self, dare_get):
        dare_get.return_value = Mock(status_code=200, json=lambda: {'conversations': []})
        student = _creator('student', 4)
        code = SubscriptionCode.objects.create(
            code='PARKS-1', bot=self.bot, created_by=self.owner, limit=9
        )
        SubscriptionCodeAcceptance.objects.create(subscription_code=code, user=student)

        for user, expected in (
            (student, 200), (self.collaborator, 200), (self.other_creator, 404),
        ):
            with self.subTest(user=user.name):
                response = self._get(self.owner, f'users/{user.pk}/conversations')
                self.assertEqual(response.status_code, expected)
                self.assertEqual(user.email in str(response.json()), expected == 200)


class PublicBotLimitTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_one_address_gets_120_public_bot_requests_a_minute(self):
        owner = _creator('owner', 1)
        group = BotGroup.objects.create(owner=owner, title='National parks')
        bot = Bot.objects.create(
            user=owner, bot_group=group, title='Ranger', subject='Parks', topic='Trails',
            is_publicly_deployed=True,
        )
        url = f'/api/conversations/public/bots/{bot.pk}/info/'

        codes = [self.client.get(url).status_code for _ in range(121)]

        self.assertEqual(codes, [200] * 120 + [429])
