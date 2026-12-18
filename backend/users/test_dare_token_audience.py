"""
Signed-in requests carry DARE's token. Research Tools signs its tokens with the
same key, so the audience stamp is what tells a DARE session apart.
"""

import time
from unittest.mock import patch

import jwt
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIRequestFactory

from users.authentication import JWTAuthentication

KEY = "k" * 48


def _token(**claims):
    payload = {"email": "student@example.com", "exp": int(time.time()) + 600, **claims}
    return jwt.encode(payload, KEY, algorithm="HS256")


@override_settings(DARE_SSO_JWT_KEY=KEY)
@patch(
    "users.authentication.auth_client.get_user_info",
    return_value={"platformRole": "USER", "isSuperuser": False},
)
class DareTokenAudienceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email="student@example.com", name="Student", external_user_id=7
        )

    def _authenticate(self, token):
        request = APIRequestFactory().get("/", HTTP_AUTHORIZATION=f"Bearer {token}")
        return JWTAuthentication().authenticate(request)

    def test_a_token_stamped_for_dare_signs_in(self, _info):
        user, _ = self._authenticate(_token(aud="dare"))

        self.assertEqual(user, self.user)

    def test_an_unstamped_dare_token_still_signs_in_during_the_rollout(self, _info):
        user, _ = self._authenticate(_token())

        self.assertEqual(user, self.user)

    def test_a_token_stamped_for_another_product_is_refused(self, _info):
        with self.assertRaises(AuthenticationFailed):
            self._authenticate(_token(aud="research-tools"))
