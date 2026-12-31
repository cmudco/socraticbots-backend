"""The settings a bot's chats run with, in the keys DARE's chat socket uses."""

from typing import Any, Dict

from .models import Bot


def is_progress_tracked(bot: Bot) -> bool:
    """Tracking needs a model, goals and a prompt."""
    prompts = getattr(bot, 'prompts', None)
    models = getattr(bot, 'model_preference', None)
    return bool(
        models and models.tracking_model_dare_id
        and prompts and prompts.learning_goals.strip() and prompts.tracking_prompt.strip()
    )


def bot_chat_settings(bot: Bot) -> Dict[str, Any]:
    prompts = getattr(bot, 'prompts', None)
    models = getattr(bot, 'model_preference', None)
    return {
        'model_id': models.chat_model_dare_id if models else None,
        'progress_llm_id': models.tracking_model_dare_id if models else None,
        'enable_progress': is_progress_tracked(bot),
        'embedding_ids': bot.dare_file_ids or [],
        'rag_mode': bot.rag_mode,
        'web_search_enabled': bot.web_search_enabled,
        'max_context_snippets': bot.max_context_snippets,
        'document_similarity_threshold': bot.document_similarity_threshold,
        'is_advanced': bot.is_advanced,
        'socratic_history_limit': bot.chat_history_limit,
        'tracking_history_limit': bot.tracking_history_limit,
        'bot_meta': {
            'title': bot.title,
            'subject': bot.subject,
            'topic': bot.topic,
            'chat_prompt': prompts.chat_prompt if prompts else '',
            'tracking_prompt': prompts.tracking_prompt if prompts else '',
            'learning_goals': prompts.learning_goals if prompts else '',
        },
    }
