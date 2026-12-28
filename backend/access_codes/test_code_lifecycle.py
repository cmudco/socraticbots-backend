"""Limits, and what deleting a code means for the students who redeemed it."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from access_codes.models import SubscriptionCode, SubscriptionCodeAcceptance
from bots.models import Bot, BotGroup
from utils.dare_api import DareApiError
from voice.models import VoiceAgent

SYNC = 'access_codes.services.auth_client.sync_access_code_to_dare'
REDEEM_URL = '/api/access-codes/redeem/'
REGISTER_URL = '/api/access-codes/register/'


def make_user(name, role):
    users = get_user_model().objects
    user = users.create_user(
        email=f'{name}@example.com', name=name, password='local-test',
        external_user_id=users.count() + 1,
    )
    user._cached_role = role
    return user


class CodeLifecycleTests(APITestCase):
    def setUp(self):
        self.teacher = make_user('teacher', 'CREATOR')
        self.student = make_user('student', 'SB_USER')
        self.group = BotGroup.objects.create(owner=self.teacher, title='National parks')
        self.bot = Bot.objects.create(
            user=self.teacher, bot_group=self.group, title='Ranger', subject='Parks', topic='Trails'
        )
        self.group_url = f'/api/bot-groups/{self.group.pk}/'
        self.bot_url = f'{self.group_url}bots/{self.bot.pk}/'
        self.targets = ((self.bot_url, {'bot': self.bot}), (self.group_url, {'bot_group': self.group}))
        patcher = patch(SYNC)
        self.sync = patcher.start()
        self.addCleanup(patcher.stop)

    def _as(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def _save(self, url, **fields):
        response = self._as(self.teacher).patch(url, fields, format='json')
        self.assertEqual(response.status_code, 200)

    def _redeem(self, user, code):
        return self._as(user).post(REDEEM_URL, {'access_code': code}, format='json').status_code

    def _my_codes(self):
        return self._as(self.student).get('/api/access-codes/my-list/').json()['redeemedCodes']

    def _opens(self, user):
        return self._as(user).get(self.bot_url).status_code == 200

    def test_a_limit_of_zero_lets_everyone_in(self):
        for url, target in self.targets:
            with self.subTest(url=url):
                self._save(url, access_code='TRAILS', access_code_limit=0)

                self.assertEqual(self._redeem(self.student, 'TRAILS'), 201)
                SubscriptionCode.objects.filter(**target).delete()

    def test_any_other_limit_is_enforced(self):
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=1)

        self.assertEqual(self._redeem(self.student, 'TRAILS'), 201)
        self.assertEqual(self._redeem(make_user('late', 'SB_USER'), 'TRAILS'), 400)

    def test_signing_up_with_an_unlimited_code_opens_the_bot(self):
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=0)
        dare = {'exists': True, 'availableSlots': 9999, 'defaultRole': 'SB_USER'}
        with (
            patch('access_codes.serializers.auth_client.check_access_code_exists', return_value=dare),
            patch('access_codes.serializers.auth_client.register_user', return_value={}),
        ):
            response = APIClient().post(REGISTER_URL, {
                'name': 'New', 'email': 'new@example.com', 'password': 'local-test-1',
                'confirm_password': 'local-test-1', 'access_code': 'TRAILS',
            }, format='json')

        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            SubscriptionCodeAcceptance.objects.filter(user__email='new@example.com').exists()
        )

    def test_deleting_a_code_keeps_the_students_who_joined(self):
        for url, _ in self.targets:
            with self.subTest(url=url):
                student = make_user(f'joined{len(url)}', 'SB_USER')
                self._save(url, access_code='TRAILS', access_code_limit=5)
                self._redeem(student, 'TRAILS')

                self._save(url, access_code='', access_code_limit=0)

                self.assertEqual(self.sync.call_args.kwargs['action'], 'delete')
                self.assertEqual(self.sync.call_args.kwargs['access_code'], 'TRAILS')
                self.assertTrue(self._opens(student))
                self.assertEqual(self._redeem(self.student, 'TRAILS'), 400)

    def test_a_redemption_stays_with_the_code_it_was_made_with(self):
        """A new code never reaches the students of the old one, deleted or replaced."""
        for delete_first in (True, False):
            with self.subTest(delete_first=delete_first):
                self._save(self.bot_url, access_code='TRAILS', access_code_limit=1)
                self._redeem(self.student, 'TRAILS')
                if delete_first:
                    self._save(self.bot_url, access_code='')
                self._save(self.bot_url, access_code='SUMMIT', access_code_limit=1)

                self.assertEqual([row['code'] for row in self._my_codes()], [None])
                self.assertTrue(self._opens(self.student))
                newcomer = make_user(f'newcomer{delete_first}', 'SB_USER')
                self.assertEqual(self._redeem(newcomer, 'SUMMIT'), 201)
                SubscriptionCode.objects.all().delete()

    def test_a_replaced_code_stops_working_in_dare(self):
        self._save(self.bot_url, access_code='TRAILS')
        self._save(self.bot_url, access_code='SUMMIT')

        synced = [(c.kwargs['access_code'], c.kwargs.get('action')) for c in self.sync.call_args_list]
        self.assertEqual(synced, [('TRAILS', None), ('SUMMIT', None), ('TRAILS', 'delete')])

    def test_nothing_changes_when_dare_refuses(self):
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=5)
        refused = DareApiError('Please try again.', status_code=503)

        for fields, answers in (
            ({'access_code': ''}, [refused]),
            ({'access_code_limit': 9}, [refused]),
            ({'access_code': 'SUMMIT'}, [refused]),
            # DARE takes the new code but refuses to remove the old one.
            ({'access_code': 'SUMMIT'}, [None, refused]),
        ):
            with self.subTest(fields=fields, answers=len(answers)):
                self.sync.side_effect = answers
                response = self._as(self.teacher).patch(self.bot_url, fields, format='json')

                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {'accessCode': ['Please try again.']})
                self.assertEqual(
                    list(SubscriptionCode.objects.values_list('code', 'limit')), [('TRAILS', 5)]
                )

    def test_a_bot_is_not_created_when_dare_refuses_its_code(self):
        self.sync.side_effect = DareApiError('Please try again.', status_code=503)
        response = self._as(self.teacher).post(f'{self.group_url}bots/', {
            'title': 'Guide', 'subject': 'Parks', 'topic': 'Maps', 'access_code': 'TRAILS',
        }, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Bot.objects.filter(title='Guide').exists())

    def test_saving_a_bot_with_the_same_code_does_not_ask_dare(self):
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=5)
        self.sync.reset_mock()
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=5, title='Guide')

        self.sync.assert_not_called()

    def test_a_code_in_use_elsewhere_is_refused_before_dare_hears_of_it(self):
        other_group = BotGroup.objects.create(owner=self.teacher, title='City parks')
        SubscriptionCode.objects.create(code='TAKEN', bot_group=other_group, created_by=self.teacher)
        VoiceAgent.objects.create(
            user=self.teacher, name='Oral exam', system_prompt='Ask', access_code='SPOKEN'
        )
        generate_url = (
            f'/api/access-codes/bot-groups/{self.group.pk}/bots/{self.bot.pk}/generate/'
        )
        teacher = self._as(self.teacher)
        for code in ('TAKEN', 'SPOKEN'):
            for response in (
                teacher.patch(self.bot_url, {'title': 'New', 'access_code': code}, format='json'),
                teacher.patch(self.group_url, {'title': 'New', 'access_code': code}, format='json'),
                teacher.post(generate_url, {'code': code}, format='json'),
            ):
                with self.subTest(code=code, url=response.request['PATH_INFO']):
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(
                        response.json(),
                        {'accessCode': ['This code is already in use. Choose another one.']},
                    )
        self.sync.assert_not_called()
        self.bot.refresh_from_db()
        self.group.refresh_from_db()
        self.assertEqual((self.bot.title, self.group.title), ('Ranger', 'National parks'))
        self.assertEqual(teacher.post(generate_url, {'code': 'FREE'}, format='json').status_code, 201)

    def test_a_code_or_limit_that_does_not_fit_is_refused(self):
        for field, value, refused in (
            ('access_code', 'A' * 256, 'accessCode'),
            ('access_code_limit', -1, 'accessCodeLimit'),
            ('access_code_limit', 99_999_999_999, 'accessCodeLimit'),
        ):
            with self.subTest(refused=refused, value=value):
                response = self._as(self.teacher).patch(
                    self.bot_url, {'access_code': 'TRAILS', field: value}, format='json'
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.json()), [refused])
        self.sync.assert_not_called()

    def test_a_deleted_code_can_be_used_again_anywhere(self):
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=5)
        self._redeem(self.student, 'TRAILS')
        self._save(self.bot_url, access_code='')
        self._save(self.group_url, access_code='TRAILS')
        self._save(self.bot_url, access_code='SUMMIT')

        self.assertTrue(self._opens(self.student))
        self.assertEqual(self._redeem(make_user('second', 'SB_USER'), 'SUMMIT'), 201)

    def test_code_and_limit_change_on_their_own(self):
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=5)
        self._save(self.bot_url, access_code_limit=9)
        code = SubscriptionCode.objects.get()
        self.assertEqual((code.code, code.limit), ('TRAILS', 9))

        self._save(self.bot_url, access_code='SUMMIT')
        code = SubscriptionCode.objects.get(code__isnull=False)
        self.assertEqual((code.code, code.limit), ('SUMMIT', 9))
        self.assertEqual(self.sync.call_args_list[-2].kwargs['max_capacity'], 9)

    def test_the_students_list_of_codes_survives_a_deletion(self):
        self._save(self.bot_url, access_code='TRAILS', access_code_limit=5)
        self._redeem(self.student, 'TRAILS')
        self._save(self.bot_url, access_code='')

        self.assertEqual(
            [(row['code'], row['targetType']) for row in self._my_codes()], [(None, 'bot')]
        )
