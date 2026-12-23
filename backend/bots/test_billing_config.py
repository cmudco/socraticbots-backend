from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import Bot, BotGroup, BotModelPreference, BotPrompt


@override_settings(DARE_INTERNAL_KEY='internal-secret')
class BotBillingConfigTests(APITestCase):
    """DARE reads a bot's files from here, never from the chatter's browser."""

    def setUp(self):
        owner = get_user_model().objects.create_user(
            email='config-owner@example.com', name='Owner', password='local-test',
            external_user_id=41,
        )
        group = BotGroup.objects.create(owner=owner, title='Config')
        self.bot = Bot.objects.create(
            user=owner, bot_group=group, title='Tutor', subject='Science',
            topic='Energy', dare_file_ids=[12, 15],
        )
        self.url = f'/api/bots/internal/{self.bot.pk}/billing-config/'

    def test_names_the_bots_files_and_owner_to_dare_only(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

        response = self.client.get(self.url, HTTP_X_INTERNAL_KEY='internal-secret')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['dareFileIds'], [12, 15])
        self.assertEqual(response.json()['ownerDareUserId'], 41)

    def test_gives_dare_the_settings_a_visitors_chat_runs_with(self):
        BotModelPreference.objects.create(
            bot=self.bot, chat_model_dare_id='54', tracking_model_dare_id='56',
        )
        BotPrompt.objects.create(
            bot=self.bot, chat_prompt='Ask about geysers', tracking_prompt='Rate it',
            learning_goals='Explain a geyser',
        )

        body = self.client.get(self.url, HTTP_X_INTERNAL_KEY='internal-secret').json()

        settings = body['chatSettings']
        self.assertEqual(settings['modelId'], '54')
        self.assertEqual(settings['embeddingIds'], [12, 15])
        self.assertTrue(settings['enableProgress'])
        self.assertEqual(settings['botMeta']['chatPrompt'], 'Ask about geysers')
