"""The group page, the bot list and the bot page agree on which bots a person sees."""

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from access_codes.models import SubscriptionCode, SubscriptionCodeAcceptance

from .models import Bot, BotGroup

ROLES = ('SB_USER', 'CREATOR', 'RESEARCHER', 'SUPERVISOR', 'SUPERADMIN')


class BotVisibilityTests(APITestCase):
    def setUp(self):
        self.owner = self._user('owner', 'CREATOR')
        self.group = BotGroup.objects.create(owner=self.owner, title='National parks')
        self.trails, self.rivers = (
            Bot.objects.create(
                user=self.owner, bot_group=self.group, title=title, subject='Parks', topic=title,
            )
            for title in ('Trails', 'Rivers')
        )
        self.group_url = f'/api/bot-groups/{self.group.pk}/'

    def _user(self, name, role):
        users = get_user_model().objects
        user = users.create_user(
            email=f'{name}@example.com', name=name, password='local-test',
            external_user_id=users.count() + 1,
        )
        user._cached_role = role
        return user

    def _redeem(self, user, **target):
        code, _ = SubscriptionCode.objects.get_or_create(created_by=self.owner, **target)
        SubscriptionCodeAcceptance.objects.create(subscription_code=code, user=user)

    def _assert_sees(self, user, *bots):
        self.client.force_authenticate(user)
        titles = [bot.title for bot in bots]
        group = self.client.get(self.group_url).json()
        self.assertEqual([bot['title'] for bot in group['bots']], titles)
        self.assertEqual(group['botsCount'], len(titles))
        listed = self.client.get(f'{self.group_url}bots/').json()
        self.assertEqual([bot['title'] for bot in listed], titles)
        for bot in (self.trails, self.rivers):
            response = self.client.get(f'{self.group_url}bots/{bot.pk}/')
            self.assertEqual(response.status_code, 200 if bot in bots else 404)

    def test_a_bot_code_opens_that_bot_for_every_role(self):
        for role in ROLES:
            with self.subTest(role=role):
                user = self._user(role.lower(), role)
                self._redeem(user, bot=self.trails)
                self._assert_sees(user, self.trails)

    def test_a_group_code_opens_every_bot_for_every_role(self):
        for role in ROLES:
            with self.subTest(role=role):
                user = self._user(role.lower(), role)
                self._redeem(user, bot_group=self.group)
                self._assert_sees(user, self.trails, self.rivers)

    def test_the_owner_and_collaborators_see_every_bot(self):
        collaborator = self._user('collaborator', 'CREATOR')
        self.group.collaborators.add(collaborator)
        for user in (self.owner, collaborator):
            with self.subTest(user=user.name):
                self._assert_sees(user, self.trails, self.rivers)

    def test_a_group_without_access_is_not_found(self):
        self.client.force_authenticate(self._user('visitor', 'CREATOR'))
        for url in (self.group_url, f'{self.group_url}bots/'):
            self.assertEqual(self.client.get(url).status_code, 404)
