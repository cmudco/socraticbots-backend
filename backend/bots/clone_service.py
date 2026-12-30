"""Make a copy of a bot, with its settings, in the same group."""

from itertools import count

from django.db import models, transaction

from users.models import CustomUser

from .models import Bot, BotGroup, BotModelPreference, BotPrompt, BotQuickPrompt, BotTheme

# Everything else on the bot is a setting, and the copy gets it.
NOT_CLONED = {'is_publicly_deployed': False, 'budget': None, 'budget_used': 0}
SETTINGS_MODELS = (BotModelPreference, BotPrompt, BotTheme, BotQuickPrompt)


@transaction.atomic
def clone_bot(bot: Bot, user: CustomUser) -> Bot:
    """Give ``user`` a copy of the bot, without its subscription code or public access."""
    # Two clones at once would otherwise pick the same free title.
    BotGroup.objects.select_for_update().get(pk=bot.bot_group_id)

    clone = Bot.objects.get(pk=bot.pk)
    _insert_copy(clone, user=user, title=_free_title(bot, user), **NOT_CLONED)
    for model in SETTINGS_MODELS:
        for row in model.objects.filter(bot=bot):
            _insert_copy(row, bot=clone)
    return clone


def _insert_copy(row: models.Model, **changes: object) -> None:
    """Save a loaded row as a new one that differs only in ``changes``."""
    row.pk = None
    row._state.adding = True
    for field, value in changes.items():
        setattr(row, field, value)
    row.save()


def _free_title(bot: Bot, user: CustomUser) -> str:
    """Copy - Ranger, then Copy - Ranger (2) and so on, cut to fit the column.

    A save trims a trailing space, so the cut must not leave one."""
    max_length = Bot._meta.get_field('title').max_length
    taken = set(
        Bot.objects.filter(bot_group=bot.bot_group_id, user=user).values_list('title', flat=True)
    )
    for number in count(1):
        suffix = f' ({number})' if number > 1 else ''
        title = f'Copy - {bot.title}'[:max_length - len(suffix)].rstrip() + suffix
        if title not in taken:
            return title
