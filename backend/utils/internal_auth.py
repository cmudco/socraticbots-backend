"""
Shared X-Internal-Key validator for service-to-service endpoints.

Used by the endpoints that DARE and the voice runtime call, to confirm the caller
is one of our own services. All sides share the key through ``DARE_INTERNAL_KEY``.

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


def require_internal_key(view_func):
    """Reject requests without our key, and every request while none is configured.

    Our own services are not visitors, so this also lifts the per-address limit.
    Place it below ``@api_view``, which reads ``throttle_classes`` off the view.
    """

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        expected = settings.DARE_INTERNAL_KEY
        provided = request.headers.get('X-Internal-Key', '')
        if not expected or not constant_time_compare(provided, expected):
            return Response(
                {'error': 'unauthorized', 'message': 'Invalid or missing X-Internal-Key'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return view_func(request, *args, **kwargs)

    _wrapped.throttle_classes = []
    return _wrapped
