"""How a bot or bot group gets, changes and loses its subscription code.

A target is ``{'bot': bot}`` or ``{'bot_group': bot_group}``.
"""

from typing import Any, Dict, Mapping, Optional

from utils.dare_api import auth_client

from .models import SubscriptionCode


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

    current = SubscriptionCode.objects.filter(**target, code__isnull=False).first()
    if current and limit is not None:
        set_code(target, current.code, limit, user=user, user_token=user_token)


def set_code(
    target: Dict[str, Any], code: str, limit: Optional[int], *, user, user_token: str
) -> SubscriptionCode:
    """Give the target this code. Without a ``limit`` it keeps the one it has."""
    values: Dict[str, Any] = {'code': code}
    if limit is not None:
        values['limit'] = limit
    subscription_code, _ = SubscriptionCode.objects.update_or_create(
        **target, defaults=values, create_defaults={**values, 'created_by': user}
    )
    auth_client.sync_access_code_to_dare(
        user_token=user_token, access_code=code, max_capacity=subscription_code.limit
    )
    return subscription_code


def delete_code(target: Dict[str, Any], *, user_token: str) -> bool:
    """Stop new redemptions. The row stays without its code, because the students
    who redeemed it keep their access through it.

    Returns:
        Whether there was a code to delete.
    """
    current = SubscriptionCode.objects.filter(**target, code__isnull=False).first()
    if current is None:
        return False
    auth_client.sync_access_code_to_dare(
        user_token=user_token, access_code=current.code, action='delete'
    )
    current.code = None
    current.save(update_fields=['code', 'updated_at'])
    return True


def _parse_limit(value: Any) -> Optional[int]:
    if value == '':
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
