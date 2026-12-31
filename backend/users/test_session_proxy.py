"""
The session is DARE's. These endpoints relay it and keep its refresh token in an
HttpOnly cookie, so no page script ever sees it.
"""

import time
from unittest.mock import Mock, patch

import jwt
import requests
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient
from rest_framework.throttling import AnonRateThrottle

from users import session_cookie

LOGIN = '/api/users/login/'
REFRESH = '/api/users/token/refresh/'
LOGOUT = '/api/users/logout/'


def _refresh_token(name):
    claims = {'jti': name, 'exp': int(time.time()) + 3600}
    return jwt.encode(claims, 'k' * 32, algorithm='HS256')


R1, R2 = _refresh_token('r1'), _refresh_token('r2')


def _dare(status_code, body=None, cookie=None):
    response = Mock(status_code=status_code, content=b'{}')
    response.json.return_value = {} if body is None else body
    response.cookies = {'dare_refresh': cookie} if cookie else {}
    return response


def _browser(refresh=R1):
    client = APIClient()
    if refresh:
        client.cookies[session_cookie.NAME] = refresh
    return client


@patch('utils.dare_api.auth.requests.post')
class SessionProxyTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_a_renewal_returns_the_access_token_and_rotates_the_cookie(self, post):
        # DARE sends the rotated token as a cookie, and before dare-backend#598
        # in the body or, without rotation, not at all.
        for dare, expected in (
            (_dare(200, {'access': 'a2'}, cookie=R2), R2),
            (_dare(200, {'access': 'a2', 'refresh': R2}), R2),
            (_dare(200, {'access': 'a2'}), None),
        ):
            with self.subTest(expected=expected):
                post.return_value = dare
                response = _browser().post(REFRESH)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {'access': 'a2'})
                cookie = response.cookies.get(session_cookie.NAME)
                self.assertEqual(cookie and cookie.value, expected)
        self.assertEqual(post.call_args.kwargs['cookies'], {'dare_refresh': R1})

    def test_the_cookie_is_out_of_reach_of_scripts_and_other_sites(self, post):
        post.return_value = _dare(200, {'access': 'a2'}, cookie=R2)

        cookie = _browser().post(REFRESH).cookies[session_cookie.NAME]

        self.assertTrue(cookie['httponly'])
        self.assertTrue(cookie['secure'])
        self.assertEqual(cookie['samesite'], 'Strict')
        self.assertEqual(cookie['path'], '/api/users/')

    def test_a_malformed_success_from_dare_is_a_502(self, post):
        not_json = _dare(200)
        not_json.json.side_effect = requests.exceptions.JSONDecodeError('bad', '', 0)
        for dare in (not_json, *(_dare(200, body) for body in ({}, [], {'access': ''}, {'access': 5}))):
            with self.subTest(body=dare.json.return_value):
                post.return_value = dare
                self.assertEqual(_browser().post(REFRESH).status_code, 502)

    def test_a_refused_or_missing_refresh_token_is_a_401(self, post):
        self.assertEqual(_browser(None).post(REFRESH).status_code, 401)
        post.assert_not_called()

        post.return_value = _dare(401)
        self.assertEqual(_browser().post(REFRESH).status_code, 401)

    def test_an_unreachable_dare_is_not_an_expired_session(self, post):
        post.side_effect = requests.ConnectionError()
        self.assertEqual(_browser().post(REFRESH).status_code, 503)

        # The cookie stays, so signing out can be retried.
        response = _browser().post(LOGOUT)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(session_cookie.NAME, response.cookies)

    def test_logout_revokes_at_dare_and_clears_the_cookie(self, post):
        for status_code in (200, 401):
            with self.subTest(dare=status_code):
                post.return_value = _dare(status_code)
                response = _browser().post(LOGOUT)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.cookies[session_cookie.NAME].value, '')
        self.assertTrue(post.call_args.args[0].endswith('/dj-rest-auth/logout/'))
        self.assertEqual(post.call_args.kwargs['cookies'], {'dare_refresh': R1})

    def test_renewals_cannot_use_up_the_allowance_for_signing_in_or_out(self, post):
        post.return_value = _dare(200, {'access': 'a2'})
        rates = {**AnonRateThrottle.THROTTLE_RATES, 'anon': '1/day', 'session_renewal': '2/minute'}
        with patch.object(AnonRateThrottle, 'THROTTLE_RATES', rates):
            codes = [_browser().post(REFRESH).status_code for _ in range(3)]
            self.assertEqual(codes, [200, 200, 429])
            self.assertEqual(_browser().post(LOGOUT).status_code, 200)
            self.assertEqual(_browser().post(LOGIN, {}, format='json').status_code, 400)


@patch('utils.dare_api.auth.requests.post')
class SignInTests(TestCase):
    def test_sign_in_moves_the_refresh_token_into_the_cookie(self, post):
        cache.clear()
        user = {'id': 7, 'email': 'student@example.com', 'name': 'Student'}
        post.return_value = _dare(200, {'access': 'a1', 'refresh': '', 'user': user}, cookie=R1)

        response = _browser(None).post(
            LOGIN, {'email': user['email'], 'password': 'x'}, format='json'
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['access'], 'a1')
        self.assertNotIn('refresh', response.json())
        self.assertEqual(response.cookies[session_cookie.NAME].value, R1)

    def test_sign_in_logs_the_account_by_id_not_by_email(self, post):
        cache.clear()
        user = {'id': 7, 'email': 'ranger@example.com', 'name': 'Ranger'}
        post.return_value = _dare(200, {'access': 'a1', 'refresh': '', 'user': user}, cookie=R1)

        with self.assertLogs('security') as local, self.assertLogs('utils.dare_api') as dare:
            _browser(None).post(LOGIN, {'email': user['email'], 'password': 'x'}, format='json')

        logs = '\n'.join(local.output + dare.output)
        self.assertIn('DARE login (ID 7)', logs)
        self.assertNotIn(user['email'], logs)
