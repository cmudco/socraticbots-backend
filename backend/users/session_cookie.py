"""DARE's refresh token, kept in an HttpOnly cookie no page script can read."""

from datetime import datetime, timezone

import jwt
from django.conf import settings
from rest_framework.response import Response

NAME = 'socratic_refresh'
# Only the endpoints that renew and end a session live here and read it.
PATH = '/api/users/'


def set_refresh_cookie(response: Response, refresh: str) -> None:
    # Read unverified: the token is DARE's and only its expiry is needed here.
    expires = jwt.decode(refresh, options={'verify_signature': False})['exp']
    response.set_cookie(
        NAME,
        refresh,
        expires=datetime.fromtimestamp(expires, tz=timezone.utc),
        path=PATH,
        httponly=True,
        secure=not settings.DEBUG,
        samesite='Strict',
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(NAME, path=PATH, samesite='Strict')
