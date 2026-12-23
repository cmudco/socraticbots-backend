from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import Bot, BotGroup


@override_settings(DARE_INTERNAL_KEY='internal-secret')
class BotSpendTests(APITestCase):
    def test_replies_that_cost_a_fraction_of_a_cent_reach_the_cap(self):
        owner = get_user_model().objects.create_user(email='ranger@example.com', name='Ranger')
        group = BotGroup.objects.create(owner=owner, title='Parks')
        bot = Bot.objects.create(
            user=owner, bot_group=group, title='Guide', subject='Geology', topic='Half Dome',
            is_publicly_deployed=True, budget='0.01',
        )

        answers = [
            self.client.post(
                '/api/bots/internal/update-budget/', {'botId': bot.pk, 'cost': '0.0025'},
                format='json', HTTP_X_INTERNAL_KEY='internal-secret',
            ).json()
            for _ in range(4)
        ]

        self.assertEqual(
            [answer['capStatus'] for answer in answers],
            ['OK', 'OK', 'OK', 'CAP_REACHED'],
        )
