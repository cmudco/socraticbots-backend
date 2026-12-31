from rest_framework import permissions

from common.permissions import CanManageBot

from .models import BotGroup


class BotGroupPermission(permissions.BasePermission):
    """Allow authenticated access generally, but restrict modifications to the owner."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        # Any signed-in user may read or create; other writes need an object check
        return request.method in permissions.SAFE_METHODS or view.action == 'create' or view.detail

    def has_object_permission(self, request, view, obj):
        # Safe methods always allowed
        if request.method in permissions.SAFE_METHODS:
            return True

        # Only the owner can modify or perform custom actions
        owner_required_actions = {
            'update', 'partial_update', 'destroy', 'add_collaborator', 'remove_collaborator'
        }
        if getattr(view, 'action', None) in owner_required_actions:
            return getattr(obj, 'owner_id', None) == getattr(request.user, 'id', None)

        # Default to owner-only for non-safe methods
        return getattr(obj, 'owner_id', None) == getattr(request.user, 'id', None)


class BotPermission(permissions.BasePermission):
    """Reading follows the queryset; changing a bot is for creator roles who manage it."""

    def has_permission(self, request, view):
        # Auth required
        if not request.user or not request.user.is_authenticated:
            return False

        # For creation, ensure the user owns the parent bot group
        if getattr(view, 'action', None) == 'create':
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

