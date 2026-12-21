"""A creator reads the visitor chats of their own bots, without the visitors' session ids."""

from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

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
