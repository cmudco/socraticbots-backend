"""Only creators who manage a bot may change it; everyone with access may read it."""

from unittest.mock import Mock

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from access_codes.models import SubscriptionCode

from .models import Bot, BotGroup
from .permissions import BotPermission


def _user(name, role):
    user = get_user_model().objects.create_user(
        email=f'{name}@example.com', name=name.title(), password='local-test',
        external_user_id=get_user_model().objects.count() + 1,
    )
    user._cached_role = role
    return user


class BotWriteAccessTests(APITestCase):
    def setUp(self):
        self.owner = _user('owner', 'CREATOR')
        self.collaborator = _user('collaborator', 'CREATOR')
        self.student = _user('student', 'SB_USER')
        self.group = BotGroup.objects.create(owner=self.owner, title='National parks')
        self.group.collaborators.add(self.collaborator)
        self.bot = Bot.objects.create(
            user=self.owner, bot_group=self.group, title='Ranger', subject='Parks',
            topic='Trails', dare_file_ids=[1, 2, 3],
        )
        SubscriptionCode.objects.create(
            code='PARKS-1', bot_group=self.group, created_by=self.owner, limit=9
        )
        self.group_url = f'/api/bot-groups/{self.group.pk}/'
        self.bot_url = f'{self.group_url}bots/{self.bot.pk}/'

    def _redeem_as_student(self):
        self.client.force_authenticate(self.student)
        response = self.client.post(
            '/api/access-codes/redeem/', {'access_code': 'PARKS-1'}, format='json'
        )
        self.assertEqual(response.status_code, 201)

    def test_a_student_redeems_and_reads_but_changes_nothing(self):
        self._redeem_as_student()
        for url in (self.group_url, self.bot_url):
            self.assertEqual(self.client.get(url).status_code, 200)

        bot_actions = ('attach_files', 'detach_files', 'clone')
        group_actions = ('add_collaborator', 'remove_collaborator')
        for method, url in (
            *(('post', f'{self.bot_url}{action}/') for action in bot_actions),
            *(('post', f'{self.group_url}{action}/') for action in group_actions),
            ('patch', self.bot_url), ('delete', self.bot_url),
            ('patch', self.group_url), ('delete', self.group_url),
        ):
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, {'file_ids': [2]}, format='json')
                self.assertIn(response.status_code, (403, 405))
        self.bot.refresh_from_db()
        self.assertEqual(self.bot.dare_file_ids, [1, 2, 3])

    def test_managers_change_the_bots_files(self):
        for user, removed, left in (
            (self.owner, 1, [2, 3]), (self.collaborator, 2, [3]),
        ):
            with self.subTest(user=user.name):
                self.client.force_authenticate(user)
                response = self.client.post(
                    f'{self.bot_url}detach_files/', {'file_ids': [removed]}, format='json'
                )
                self.assertEqual(response.status_code, 200)
                self.bot.refresh_from_db()
                self.assertEqual(self.bot.dare_file_ids, left)

    def test_a_student_makes_and_changes_no_bot_group_or_bot(self):
        group = BotGroup.objects.create(owner=self.student, title='State parks')
        bot = Bot.objects.create(
            user=self.student, bot_group=group, title='Guide', subject='Parks', topic='Trails'
        )
        url = f'/api/bot-groups/{group.pk}/bots/{bot.pk}/'
        self.client.force_authenticate(self.student)

        self.assertEqual(self.client.get(url).status_code, 200)
        group_url = f'/api/bot-groups/{group.pk}/'
        for method, path in (
            ('post', '/api/bot-groups/'), ('patch', group_url), ('post', f'{group_url}bots/'),
            ('post', f'{group_url}add_collaborator/'),
            ('patch', url), ('delete', url), ('post', f'{url}clone/'),
            ('post', f'{url}attach_files/'), ('post', f'{url}detach_files/'),
        ):
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(
                    path, {'title': 'Renamed', 'access_code': 'FREE-1'}, format='json'
                )
                self.assertEqual(response.status_code, 403)
        self.assertFalse(SubscriptionCode.objects.filter(code='FREE-1').exists())

    def test_a_creator_names_collaborators_by_email(self):
        newcomer = _user('newcomer', 'CREATOR')
        self.client.force_authenticate(self.owner)

        for body, status in (({'user_id': newcomer.pk}, 404), ({'email': newcomer.email}, 200)):
            with self.subTest(body=body):
                response = self.client.post(
                    f'{self.group_url}add_collaborator/', body, format='json'
                )
                self.assertEqual(response.status_code, status)
        self.assertIn(newcomer, self.group.collaborators.all())

    def test_a_new_action_is_closed_to_readers(self):
        view = Mock(action='publish', detail=True)
        for user, allowed in ((self.student, False), (self.collaborator, True)):
            with self.subTest(user=user.name):
                request = Mock(method='POST', user=user)
                self.assertEqual(
                    BotPermission().has_object_permission(request, view, self.bot), allowed
                )

    def test_only_managers_see_collaborators_emails(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(
            self.client.get(self.group_url).json()['collaborators'], [self.collaborator.email]
        )
        self._redeem_as_student()
        self.assertEqual(self.client.get(self.group_url).json()['collaborators'], ['Collaborator'])
