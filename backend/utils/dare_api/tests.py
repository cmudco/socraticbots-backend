"""A failed call to DARE is reported by its kind, not by the URL it was made to."""

from unittest.mock import patch

import requests
from django.test import SimpleTestCase

from utils.dare_api.base import DareApiError
from utils.dare_api.conversations import get_conversations_client


class UnreachableDareTests(SimpleTestCase):
    def test_the_error_names_the_failure_without_the_session_id(self):
        def refuse(url, params=None, **kwargs):
            url = requests.Request('GET', url, params=params).prepare().url
            raise requests.ConnectionError(f'Max retries exceeded with url: {url}')

        with (
            patch('utils.dare_api.conversations.requests.get', side_effect=refuse),
            self.assertRaises(DareApiError) as raised,
        ):
            get_conversations_client().get_conversations_by_bot_id(1, 'park-session')
        self.assertIn('ConnectionError', raised.exception.message)
        self.assertNotIn('park-session', raised.exception.message)
