from rest_framework import permissions

from common.permissions import CanManageBot

from .models import BotGroup


class BotGroupPermission(permissions.BasePermission):
    """Reading follows the queryset; creator roles make groups and change their own.

    A group carries a sign-up code, so whoever manages one decides who gets an account.
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        # Other writes need an object check
        return request.user.is_creator and (view.action == 'create' or view.detail)

    def has_object_permission(self, request, view, obj):
        return request.method in permissions.SAFE_METHODS or obj.owner_id == request.user.id


class BotPermission(permissions.BasePermission):
    """Reading follows the queryset; changing a bot is for creator roles who manage it."""

    def has_permission(self, request, view):
        # Auth required
        if not request.user or not request.user.is_authenticated:
            return False

        # For creation, ensure a creator owns the parent bot group
        if getattr(view, 'action', None) == 'create':
            if not request.user.is_creator:
                return False
            bot_group_pk = view.kwargs.get('bot_group_pk')
            if not bot_group_pk:
                return False
            try:
                return BotGroup.objects.filter(id=bot_group_pk, owner=request.user).exists()
            except Exception:
                return False

        # Writes without a bot to check are closed
        return request.method in permissions.SAFE_METHODS or view.detail

    def has_object_permission(self, request, view, obj):
        # Safe methods allowed
        if request.method in permissions.SAFE_METHODS:
            return True

        if not request.user.is_creator:
            return False

        # Only the bot creator can update/delete
        if getattr(view, 'action', None) in {'update', 'partial_update', 'destroy'}:
            return getattr(obj, 'user_id', None) == getattr(request.user, 'id', None)

        return CanManageBot().has_object_permission(request, view, obj)

