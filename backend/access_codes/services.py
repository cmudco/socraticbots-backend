"""How a bot or bot group gets, changes and loses its subscription code.

A target is ``{'bot': bot}`` or ``{'bot_group': bot_group}``. DARE signs students up
with the same codes, so a change that DARE refuses is not made here either.
"""

from typing import Any, Dict, Mapping, Optional

from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from utils.dare_api import DareApiError, auth_client
from voice.access_codes import live_agents_for_code

from .models import SubscriptionCode


class _CodeFields(serializers.Serializer):
    access_code = serializers.CharField(max_length=255)
    access_code_limit = serializers.IntegerField(min_value=0, max_value=2_147_483_647)


def update_access_code(
    target: Dict[str, Any], data: Mapping[str, Any], *, user, user_token: str
) -> None:
    """Apply ``access_code`` and ``access_code_limit`` from a bot or bot group save.

    A blank code deletes the current one. A field that is not sent keeps its value.
    """
    limit = _parse_limit(data.get('access_code_limit'))
    if 'access_code' in data:
        code = (data['access_code'] or '').strip()
        if code:
            set_code(target, code, limit, user=user, user_token=user_token)
        else:
            delete_code(target, user_token=user_token)
        return

    current = _current_code(target)
    if current:
        set_code(target, current.code, limit, user=user, user_token=user_token)


@transaction.atomic
def set_code(
    target: Dict[str, Any], code: str, limit: Optional[int], *, user, user_token: str
) -> SubscriptionCode:
    """Give the target this code. Without a ``limit`` it keeps the one it has.

    Another code gets a row of its own, so a redemption stays with the code it was
    made with.
    """
    current = _current_code(target)
    if limit is None:
        limit = current.limit if current else 0
    _CodeFields(data={'access_code': code, 'access_code_limit': limit}).is_valid(raise_exception=True)

    if current and current.code == code:
        if current.limit != limit:
            current.limit = limit
            current.save(update_fields=['limit', 'updated_at'])
            _sync(user_token, access_code=code, max_capacity=limit)
        return current

    if _is_taken(code):
        raise ValidationError({'access_code': ['This code is already in use. Choose another one.']})
    issued = SubscriptionCode.objects.create(**target, code=code, limit=limit, created_by=user)
    _sync(user_token, access_code=code, max_capacity=limit)
    if current:
        _retire(current, user_token)
    return issued


def delete_code(target: Dict[str, Any], *, user_token: str) -> bool:
    """Stop new redemptions, and tell whether there was a code to delete."""
    current = _current_code(target)
    if current is None:
        return False
    _retire(current, user_token)
    return True


def _current_code(target: Dict[str, Any]) -> Optional[SubscriptionCode]:
    return SubscriptionCode.objects.filter(**target, code__isnull=False).first()


def _is_taken(code: str) -> bool:
    """A code opens one bot, one group or a creator's voice assignments, never a mix."""
    return (
        SubscriptionCode.objects.filter(code=code).exists()
        or live_agents_for_code(code).exists()
    )


def _retire(subscription_code: SubscriptionCode, user_token: str) -> None:
    """The row stays without its code: students keep their access through it."""
    _sync(user_token, access_code=subscription_code.code, action='delete')
    subscription_code.code = None
    subscription_code.save(update_fields=['code', 'updated_at'])


def _sync(user_token: str, **change: Any) -> None:
    try:
        auth_client.sync_access_code_to_dare(user_token=user_token, **change)
    except DareApiError as error:
        raise ValidationError({'access_code': [error.message]}) from error


def _parse_limit(value: Any) -> Optional[int]:
    if value == '':
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
