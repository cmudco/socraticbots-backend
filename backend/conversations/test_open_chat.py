"""Opening a chat needs access to the bot, and a bot that is active."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from access_codes.models import SubscriptionCode, SubscriptionCodeAcceptance
from bots.models import Bot, BotGroup


def _user(name, role):
    users = get_user_model().objects
    user = users.create_user(
        email=f'{name}@example.com', name=name, password='local-test',
        external_user_id=users.count() + 1,
    )
    user._cached_role = role
    return user


@patch('conversations.views.get_conversations_client')
class OpenChatTests(APITestCase):
    def setUp(self):
        self.owner = _user('owner', 'CREATOR')
        self.collaborator = _user('collaborator', 'CREATOR')
        self.bot_student = _user('bot-student', 'SB_USER')
        self.group_student = _user('group-student', 'SB_USER')
        self.outsider = _user('outsider', 'CREATOR')
        group = BotGroup.objects.create(owner=self.owner, title='National parks')
        group.collaborators.add(self.collaborator)
        self.bot = Bot.objects.create(
            user=self.owner, bot_group=group, title='Ranger', subject='Parks', topic='Trails',
        )
        for student, target in (
            (self.bot_student, {'bot': self.bot}), (self.group_student, {'bot_group': group}),
        ):
            code = SubscriptionCode.objects.create(created_by=self.owner, **target)
            SubscriptionCodeAcceptance.objects.create(subscription_code=code, user=student)
        self.members = (self.owner, self.collaborator, self.bot_student, self.group_student)

    def _open(self, user):
        self.client.force_authenticate(user)
        return self.client.post(
            f'/api/conversations/bots/{self.bot.pk}/conversations/',
            HTTP_AUTHORIZATION='Bearer dare-token',
        )

    def test_everyone_with_access_opens_an_active_bot(self, dare_client):
        dare_client.return_value.get_conversations_by_bot_id.return_value = [
            {'conversationId': 'park-chat'}
        ]
        for user in self.members:
            with self.subTest(user=user.name):
                response = self._open(user)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['dareConversationId'], 'park-chat')

    def test_nobody_opens_an_inactive_bot(self, dare_client):
        Bot.objects.filter(pk=self.bot.pk).update(is_active=False)
        for user in self.members:
            with self.subTest(user=user.name):
                response = self._open(user)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json(), {
                    'code': 'BOT_INACTIVE', 'message': 'This bot is currently inactive',
                })
        dare_client.assert_not_called()

    def test_without_access_the_answer_does_not_depend_on_the_bots_status(self, dare_client):
        for is_active in (True, False):
            with self.subTest(is_active=is_active):
                Bot.objects.filter(pk=self.bot.pk).update(is_active=is_active)
                response = self._open(self.outsider)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json(), {'error': 'You do not have access to this bot'})
        dare_client.assert_not_called()
