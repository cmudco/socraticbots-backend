"""Calls with the internal key come from our own services, not from visitors."""

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

SERVICE_URLS = (
    '/api/voice/runtime/conversation-started/',
    '/api/voice/runtime/conversation-ended/',
    '/api/voice/runtime/sessions/unknown/context/',
    '/api/users/internal/delete-user/',
    '/api/bots/internal/update-budget/',
)


@override_settings(DARE_INTERNAL_KEY='shared-secret')
class InternalKeyTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_service_calls_are_not_held_to_the_visitor_limit(self):
        for url in SERVICE_URLS:
            with self.subTest(url=url):
                cache.clear()
                codes = {
                    self.client.post(url, {}, format='json', HTTP_X_INTERNAL_KEY='shared-secret').status_code
                    for _ in range(101)
                }
                self.assertLessEqual(codes, {400, 404})

    def test_a_missing_or_wrong_key_is_refused(self):
        for url in SERVICE_URLS:
            for headers in ({}, {'HTTP_X_INTERNAL_KEY': 'nope'}):
                with self.subTest(url=url, headers=headers):
                    response = self.client.post(url, {}, format='json', **headers)
                    self.assertEqual(response.status_code, 401)
