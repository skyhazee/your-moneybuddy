import logging
from functools import wraps

from telegram import Update
from telegram.ext import ContextTypes

from app.db.users import get_or_create_user

logger = logging.getLogger(__name__)


def with_user(func):
    """
    Decorator that auto-resolves user_id from the Telegram update.

    Usage:
        @with_user
        async def my_handler(update, context, user_id):
            ...
    """
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = get_or_create_user(
            update.effective_user.id,
            update.effective_user.username
        )
        logger.info(
            "/%s from @%s (uid=%s)",
            update.message.text.split()[0].lstrip("/") if update.message and update.message.text else "callback",
            update.effective_user.username,
            user_id,
        )
        return await func(update, context, user_id, *args, **kwargs)
    return wrapper
