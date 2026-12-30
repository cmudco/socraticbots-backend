"""A class signing up together shares one address."""

from django.core.cache import cache
from rest_framework.test import APITestCase


class SignUpLimitTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_one_address_gets_120_sign_up_requests_a_minute(self):
        codes = [
            self.client.post('/api/access-codes/register/', {}, format='json').status_code
            for _ in range(121)
        ]

        self.assertEqual(codes, [400] * 120 + [429])
