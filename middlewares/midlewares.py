from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery
from services.storage import UserStorage
from config_reader import get_config, BotConfig

class SubscriptionMiddleware(BaseMiddleware):
    def __init__(self):
        self.user_storage = UserStorage()
        self.bot_config = get_config(BotConfig, "bot")
    
    async def __call__(self, handler, event: Message | CallbackQuery, data: dict):
        user_id = event.from_user.id
        
        # Skip checks for friends and owners
        if user_id in self.bot_config.friends or user_id in self.bot_config.owners:
            return await handler(event, data)
        
        # Check if this is an AI-related command
        is_ai_command = False
        if isinstance(event, Message):
            if event.text and not event.text.startswith("/"):
                is_ai_command = True
            elif event.text and event.text.startswith("/ask"):
                is_ai_command = True
        elif isinstance(event, CallbackQuery) and event.data.startswith("ai:"):
            is_ai_command = True
        
        if is_ai_command:
            limits = self.user_storage.check_limits(user_id)
            if not limits["allowed"] and not limits.get("is_friend"):
                # User has exceeded free tier limits and has no active subscription
                l10n = data.get("l10n")
                if l10n:
                    await event.answer(
                        l10n.format_value(
                            "subscription-required",
                            {"reset_in": self._format_time(limits["reset_in"])}
                        )
                    )
                return
        
        return await handler(event, data)
    
    def _format_time(self, seconds: int) -> str:
        hours, remainder = divmod(seconds, 3600)
        minutes, _ = divmod(remainder, 60)
        return f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"