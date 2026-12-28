"""Titles stay unique, a clone keeps the settings, and a refused save changes nothing."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from access_codes.models import SubscriptionCode
from utils.dare_api import DareApiError

from .chat_settings import bot_chat_settings
from .models import Bot, BotGroup, BotModelPreference, BotPrompt, BotQuickPrompt, BotTheme

TITLE_TAKEN = {'title': ['A chatbot in this group already has this title. Choose another one.']}


class BotEditingTestCase(APITestCase):
    def setUp(self):
        self.owner = self._creator('owner')
        self.group = BotGroup.objects.create(owner=self.owner, title='National parks')
        self.bot = self._bot('Ranger')
        self.bots_url = f'/api/bot-groups/{self.group.pk}/bots/'
        self.client.force_authenticate(self.owner)
        patcher = patch('access_codes.services.auth_client.sync_access_code_to_dare')
        self.sync = patcher.start()
        self.addCleanup(patcher.stop)

    def _creator(self, name):
        user = get_user_model().objects.create_user(
            email=f'{name}@example.com', name=name, password='local-test',
            external_user_id=get_user_model().objects.count() + 1,
        )
        user._cached_role = 'CREATOR'
        return user

    def _bot(self, title, **fields):
        fields = {'user': self.owner, 'bot_group': self.group, **fields}
        return Bot.objects.create(title=title, subject='Parks', topic='Trails', **fields)

    def _url(self, bot):
        return f'{self.bots_url}{bot.pk}/'


class CloneTests(BotEditingTestCase):
    def _clone(self, bot):
        response = self.client.post(f'{self._url(bot)}clone/')
        self.assertEqual(response.status_code, 201)
        return Bot.objects.get(pk=response.json()['id'])

    def test_every_clone_gets_a_free_title(self):
        titles = [self._clone(self.bot).title for _ in range(3)]
        self.assertEqual(titles, ['Copy - Ranger', 'Copy - Ranger (2)', 'Copy - Ranger (3)'])

    def test_a_long_title_is_cut_to_fit(self):
        bot = self._bot('R' * 255)
        titles = [self._clone(bot).title for _ in range(2)]
        self.assertEqual(titles, ['Copy - ' + 'R' * 248, 'Copy - ' + 'R' * 244 + ' (2)'])

    def test_a_clone_has_the_settings_of_the_original(self):
        bot = self._bot(
            'Guide', dare_file_ids=[4, 5], is_advanced=True, is_active=False,
            web_search_enabled=True, rag_mode='agentic', max_context_snippets=7,
            document_similarity_threshold=0.4, chat_history_limit=20, tracking_history_limit=30,
        )
        BotModelPreference.objects.create(
            bot=bot, chat_model_dare_id='42', tracking_model_dare_id='43'
        )
        BotPrompt.objects.create(
            bot=bot, greeting='Hi', chat_prompt='Ask', tracking_prompt='Track', learning_goals='Maps'
        )
        BotTheme.objects.create(bot=bot, primary_color='#112233', font_family='serif')
        for order, title in enumerate(('Hint', 'Quiz')):
            BotQuickPrompt.objects.create(bot=bot, title=title, prompt=f'{title} me', order=order)

        clone = self._clone(bot)

        original_settings, settings = bot_chat_settings(bot), bot_chat_settings(clone)
        self.assertEqual(settings['bot_meta'].pop('title'), 'Copy - Guide')
        original_settings['bot_meta'].pop('title')
        self.assertEqual(settings, original_settings)
        self.assertFalse(clone.is_active)
        self.assertEqual(clone.prompts.greeting, 'Hi')
        self.assertEqual((clone.theme.primary_color, clone.theme.font_family), ('#112233', 'serif'))
        for quick_prompts in (clone.quick_prompts, bot.quick_prompts):
            self.assertEqual(
                list(quick_prompts.values_list('title', 'prompt')),
                [('Hint', 'Hint me'), ('Quiz', 'Quiz me')],
            )

    def test_a_clone_starts_private_unspent_and_without_a_code(self):
        bot = self._bot('Guide', is_publicly_deployed=True, budget=10, budget_used=3)
        SubscriptionCode.objects.create(code='TRAILS', bot=bot, created_by=self.owner)

        clone = self._clone(bot)

        self.assertEqual(
            (clone.is_publicly_deployed, clone.budget, clone.budget_used), (False, None, 0)
        )
        self.assertFalse(clone.subscription_codes.exists())
        self.assertGreater(clone.created_at, bot.created_at)
        bot.refresh_from_db()
        self.assertEqual((bot.is_publicly_deployed, bot.budget, bot.budget_used), (True, 10, 3))

    def test_a_clone_is_all_or_nothing(self):
        BotPrompt.objects.create(bot=self.bot)
        self.client.raise_request_exception = False
        with patch.object(BotPrompt, 'save', side_effect=RuntimeError):
            response = self.client.post(f'{self._url(self.bot)}clone/')

        self.assertEqual(response.status_code, 500)
        self.assertEqual(Bot.objects.count(), 1)
