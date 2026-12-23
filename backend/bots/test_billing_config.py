from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import Bot, BotGroup


@override_settings(DARE_INTERNAL_KEY='internal-secret')
class BotBillingConfigTests(APITestCase):
    """DARE reads a bot's files from here, never from the chatter's browser."""

    def setUp(self):
        owner = get_user_model().objects.create_user(
            email='config-owner@example.com', name='Owner', password='local-test',
            external_user_id=41,
        )
        group = BotGroup.objects.create(owner=owner, title='Config')
        bot = Bot.objects.create(
            user=owner, bot_group=group, title='Tutor', subject='Science',
            topic='Energy', dare_file_ids=[12, 15],
        )
        self.url = f'/api/bots/internal/{bot.pk}/billing-config/'

    def test_names_the_bots_files_and_owner_to_dare_only(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

        response = self.client.get(self.url, HTTP_X_INTERNAL_KEY='internal-secret')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['dareFileIds'], [12, 15])
        self.assertEqual(response.json()['ownerDareUserId'], 41)
