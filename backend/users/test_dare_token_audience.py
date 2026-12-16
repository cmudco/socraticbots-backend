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
from utils.dare_api import DareApiError

KEY = "k" * 48


def _token(without=(), **claims):
    payload = {
        "token_type": "access",
        "aud": "dare",
        "email": "student@example.com",
        "exp": int(time.time()) + 600,
        **claims,
    }
    for claim in without:
        del payload[claim]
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

    def test_a_dare_access_token_signs_in(self, _info):
        user, _ = self._authenticate(_token())

        self.assertEqual(user, self.user)

    def test_anything_but_a_live_dare_access_token_is_refused(self, info):
        for label, token in {
            "no audience": _token(without=["aud"]),
            "another product": _token(aud="research-tools"),
            "refresh token": _token(token_type="refresh"),
            "no token type": _token(without=["token_type"]),
            "no expiry": _token(without=["exp"]),
            "expired": _token(exp=int(time.time()) - 60),
        }.items():
            with self.subTest(label), self.assertRaises(AuthenticationFailed):
                self._authenticate(token)
        info.assert_not_called()

    def test_a_session_dare_rejects_is_refused(self, info):
        info.side_effect = DareApiError("Token is invalid", status_code=401)

        with self.assertRaises(AuthenticationFailed):
            self._authenticate(_token())

    def test_an_unavailable_dare_leaves_the_least_role(self, info):
        for status_code in (None, 500, 503):
            with self.subTest(status_code=status_code):
                info.side_effect = DareApiError("down", status_code=status_code)
                user, _ = self._authenticate(_token())
                self.assertEqual(user._cached_role, "USER")
                self.assertFalse(user._cached_is_superuser)
