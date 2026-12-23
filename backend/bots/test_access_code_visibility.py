"""Access codes and their creator's email reach only the people who manage the bot."""

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from access_codes.models import SubscriptionCode, SubscriptionCodeAcceptance

from .models import Bot, BotGroup, BotModelPreference, BotPrompt

BOT_CODE, GROUP_CODE = 'TRAILS-1', 'PARKS-1'


def _user(name, role):
    user = get_user_model().objects.create_user(
        email=f'{name}@example.com', name=name, password='local-test',
        external_user_id=get_user_model().objects.count() + 1,
    )
    user._cached_role = role
    return user


class AccessCodeVisibilityTests(APITestCase):
    def setUp(self):
        self.owner = _user('owner', 'CREATOR')
        self.collaborator = _user('collaborator', 'CREATOR')
        self.supervisor = _user('supervisor', 'SUPERVISOR')
        self.student = _user('student', 'SB_USER')
        self.other_creator = _user('other', 'CREATOR')

        group = BotGroup.objects.create(owner=self.owner, title='National parks')
        group.collaborators.add(self.collaborator)
        self.bot = Bot.objects.create(
            user=self.owner, bot_group=group, title='Ranger', subject='Parks', topic='Trails',
            is_publicly_deployed=True, budget=10,
        )
        SubscriptionCode.objects.create(
            code=BOT_CODE, bot=self.bot, created_by=self.owner, limit=9
        )
        group_code = SubscriptionCode.objects.create(
            code=GROUP_CODE, bot_group=group, created_by=self.owner, limit=9
        )
        for user in (self.student, self.other_creator, self.supervisor):
            SubscriptionCodeAcceptance.objects.create(subscription_code=group_code, user=user)

        self.group_url = f'/api/bot-groups/{group.pk}/'
        self.bot_url = f'{self.group_url}bots/{self.bot.pk}/'
        self.urls = (
            '/api/bot-groups/', self.group_url, f'{self.group_url}bots/', self.bot_url,
        )

    def test_people_who_redeemed_a_code_do_not_get_it_back(self):
        for user in (self.student, self.other_creator, self.supervisor):
            self.client.force_authenticate(user)
            for url in self.urls:
                with self.subTest(user=user.name, url=url):
                    response = self.client.get(url)
                    self.assertContains(response, 'Ranger')
                    for secret in (BOT_CODE, GROUP_CODE, self.owner.email):
                        self.assertNotContains(response, secret)

    def test_managers_see_the_codes(self):
        for user in (self.owner, self.collaborator):
            with self.subTest(user=user.name):
                self.client.force_authenticate(user)
                bot = self.client.get(self.bot_url).json()
                self.assertEqual(bot['accessCode']['code'], BOT_CODE)
                self.assertEqual(bot['botGroup']['accessCode']['code'], GROUP_CODE)

    def test_visitors_get_only_what_the_public_chat_uses(self):
        BotModelPreference.objects.create(bot=self.bot, chat_model_dare_id='7')
        BotPrompt.objects.create(bot=self.bot, greeting='Welcome to Yosemite')
        body = self.client.get(f'/api/conversations/public/bots/{self.bot.pk}/info/').json()
        self.assertEqual(
            set(body),
            {
                'id', 'title', 'subject', 'topic', 'theme', 'prompts', 'quickPrompts',
                'modelPreference', 'createdByDareId', 'dareFileIds', 'isAdvanced',
                'webSearchEnabled', 'ragMode', 'maxContextSnippets',
                'documentSimilarityThreshold', 'chatHistoryLimit', 'trackingHistoryLimit',
                'budget', 'budgetUsed',
            },
        )
        self.assertEqual(body['prompts']['greeting'], 'Welcome to Yosemite')
        self.assertEqual(body['modelPreference']['chatModelDareId'], '7')
