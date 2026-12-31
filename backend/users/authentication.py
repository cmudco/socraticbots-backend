import jwt
import logging
from django.contrib.auth import get_user_model
from django.conf import settings
from rest_framework import authentication
from rest_framework import exceptions

from utils.dare_api import auth_client, DareApiError

User = get_user_model()
logger = logging.getLogger(__name__)


class JWTAuthentication(authentication.BaseAuthentication):
    """
    Custom JWT authentication for DRF that works with DARE JWT tokens.
    This authentication class extracts the email claim from DARE JWT tokens,
    authenticates users from the SocraticBots database, and fetches
    the platform_role from DARE backend.

    The platform_role is fetched from DARE to ensure it's always current,
    since role changes in DARE should be immediately reflected in SocraticBots.
    """

    def authenticate(self, request):
        """
        Authenticate the request and return a two-tuple of (user, token).
        """
        # Get JWT token from Authorization header
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')

        if not auth_header.startswith('Bearer '):
            return None

        jwt_token = auth_header.replace('Bearer ', '')

        if not settings.DARE_SSO_JWT_KEY:
            logger.error("JWT Auth: SSO_JWT_KEY is not configured; cannot verify DARE tokens")
            return None

        # DARE identifies users by email in its JWTs (shared SSO contract)
        email = self._access_claims(jwt_token).get('email')
        if not email:
            return None

        try:
            user = User.objects.get(email__iexact=email, external_user_id__isnull=False)
        except User.DoesNotExist:
            logger.warning("JWT Auth: No DARE-linked user found for the token's email")
            return None
        except User.MultipleObjectsReturned:
            duplicate_ids = list(User.objects.filter(email__iexact=email).values_list('id', flat=True))
            logger.error(f"JWT Auth: DUPLICATE USERS with one email: ids={duplicate_ids}. Database integrity issue - please clean up duplicates.")
            raise exceptions.AuthenticationFailed('Account error. Please contact support.')

        # Cache role information on the user object for permission checks
        user._cached_role, user._cached_is_superuser = self._dare_role(jwt_token)
        return (user, jwt_token)

    def _access_claims(self, jwt_token):
        """The claims of a live DARE access token."""
        try:
            claims = jwt.decode(
                jwt_token,
                settings.DARE_SSO_JWT_KEY,
                algorithms=['HS256'],
                audience=settings.DARE_JWT_AUDIENCE,
                leeway=10,
                options={'require': ['exp']},
            )
        except jwt.ExpiredSignatureError:
            logger.warning("JWT Auth: Token has expired")
            raise exceptions.AuthenticationFailed('Token has expired')
        except jwt.InvalidTokenError as e:
            logger.warning(f"JWT Auth: Invalid token - {e}")
            raise exceptions.AuthenticationFailed('Invalid token')
        # A refresh token has the same key and audience but lives for days: only
        # the renewal and logout endpoints take one.
        if claims.get('token_type') != 'access':
            logger.warning("JWT Auth: Not an access token")
            raise exceptions.AuthenticationFailed('Invalid token')
        return claims

    def _dare_role(self, jwt_token):
        """The platform role and superuser flag DARE has for this session."""
        try:
            info = auth_client.get_user_info(jwt_token)
        except DareApiError as e:
            if e.status_code == 401:
                logger.warning("JWT Auth: DARE rejected the session")
                raise exceptions.AuthenticationFailed('Your session has expired.')
            # DARE is unreachable: the token is good, so carry on with the least role.
            logger.warning(f"JWT Auth: Could not fetch DARE user info, using default role: {e}")
            return 'USER', False
        return info.get('platformRole', 'USER'), info.get('isSuperuser', False)

    def authenticate_header(self, request):
        """
        Return the authorization header that should be used for authentication.
        """
        return 'Bearer'
