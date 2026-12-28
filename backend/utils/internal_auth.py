"""
Shared X-Internal-Key validator for service-to-service endpoints.

Used by internal endpoints that DARE calls back into Socratic Bots (e.g.
``update_bot_budget``) to confirm the caller is the trusted DARE backend.
The same key is configured on both sides via ``DARE_INTERNAL_KEY`` env.

Usage::

    from utils.internal_auth import require_internal_key

    @api_view(['POST'])
    @require_internal_key
    def my_internal_endpoint(request):
        ...
"""
from functools import wraps

from django.conf import settings
from django.utils.crypto import constant_time_compare
from rest_framework import status
from rest_framework.response import Response


def has_internal_key(request) -> bool:
    """Whether the request carries our key; always False while none is configured."""
    expected = settings.DARE_INTERNAL_KEY
    provided = request.headers.get('X-Internal-Key', '')
    return bool(expected) and constant_time_compare(provided, expected)


def require_internal_key(view_func):
    """Reject requests missing or mismatching the X-Internal-Key header.

    Place it below ``@api_view``: the callers are our own services, so it also
    lifts the per-address visitor limit.
    """

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not has_internal_key(request):
            return Response(
                {'error': 'unauthorized', 'message': 'Invalid or missing X-Internal-Key'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return view_func(request, *args, **kwargs)

    _wrapped.throttle_classes = []
    return _wrapped
