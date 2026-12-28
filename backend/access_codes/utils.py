"""
Utility functions for access code-based permissions
"""
from django.db.models import Q

from .models import SubscriptionCodeAcceptance


def user_has_bot_access(user, bot):
    """
    Check if a user has access to a bot via access codes.
    
    Args:
        user: User instance
        bot: Bot instance
        
    Returns:
        bool: True if user has access to the bot
    """
    if user.is_creator:
        # Professors have access to bots they created/collaborate on
        # or that they have redeemed via access codes
        has_role_access = (
            bot.user == user or
            bot.bot_group.owner == user or
            bot.bot_group.collaborators.filter(id=user.id).exists()
        )
        if has_role_access:
            return True
        return SubscriptionCodeAcceptance.objects.filter(
            user=user,
            subscription_code__bot=bot,
        ).exists() or SubscriptionCodeAcceptance.objects.filter(
            user=user,
            subscription_code__bot_group=bot.bot_group,
        ).exists()
    
    # Students have access via:
    # 1. Direct bot-level access codes
    # 2. Bot group-level access codes for the bot's group
    return SubscriptionCodeAcceptance.objects.filter(
        user=user
    ).filter(
        Q(subscription_code__bot=bot) | Q(subscription_code__bot_group=bot.bot_group)
    ).exists()
