"""
The browser holds DARE's tokens, so renewing and ending a session go to DARE.
"""

from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from rest_framework.test import APIClient


def _dare_response(status_code, body=None):
    response = Mock(status_code=status_code)
    response.json.return_value = body or {}
    return response


@patch("utils.dare_api.auth.requests.post")
class SessionProxyTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_a_refresh_returns_dares_new_pair(self, post):
        post.return_value = _dare_response(200, {"access": "a2", "refresh": "r2"})

        response = self.client.post(
            "/api/users/token/refresh/", {"refresh": "r1"}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"access": "a2", "refresh": "r2"})
        self.assertTrue(
            post.call_args.args[0].endswith("/users/api/dj-rest-auth/token/refresh/")
        )
        self.assertEqual(post.call_args.kwargs["json"], {"refresh": "r1"})

    def test_a_refresh_dare_refuses_ends_the_session(self, post):
        post.return_value = _dare_response(401, {"detail": "Token is blacklisted"})

        response = self.client.post(
            "/api/users/token/refresh/", {"refresh": "r1"}, format="json"
        )

        self.assertEqual(response.status_code, 401)

    def test_logout_revokes_the_refresh_token_at_dare(self, post):
        post.return_value = _dare_response(200)

        response = self.client.post(
            "/api/users/logout/", {"refresh": "r1"}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(post.call_args.args[0].endswith("/users/api/dj-rest-auth/logout/"))
        self.assertEqual(post.call_args.kwargs["json"], {"refresh": "r1"})

    def test_a_request_without_a_refresh_token_is_refused(self, post):
        for url in ("/api/users/token/refresh/", "/api/users/logout/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, {}, format="json").status_code, 400)
        post.assert_not_called()
