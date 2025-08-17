import structlog
from aiogram import Router, F, Bot
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

from datetime import datetime, timedelta

from fluent.runtime import FluentLocalization
from filters.is_owner import IsOwnerFilter
from services.storage import DB, UserStorage

# Declare router
router = Router()
router.message.filter(F.chat.type == "private", IsOwnerFilter(is_owner=True)) # allow bot admin actions only for bot owner

# Declare logger
logger = structlog.get_logger()

# Initialize services
db = DB()
user_storage = UserStorage(db.conn, "admin_actions")

def subscription_keyboard(user_id: int, plan: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❌ Отменить", callback_data=f"sub_cancel:{user_id}"
                ),
                InlineKeyboardButton(
                    text="⏳ Продлить", callback_data=f"sub_extend:{user_id}"
                ),
                InlineKeyboardButton(
                    text="🔄 Заменить", callback_data=f"sub_replace:{user_id}:{plan}"
                ),
            ]
        ]
    )

# Handlers:
@router.message(Command("start"))
async def cmd_owner_hello(message: Message, l10n: FluentLocalization):
    user_id = message.from_user.id
    username = message.from_user.username
    
    user_storage.update_username(user_id, username.lower())

    await message.answer(
        l10n.format_value("hello-owner")
    )

@router.message(
    IsOwnerFilter(is_owner=True),
    Command(commands=["ping"]),
)
async def cmd_ping_bot(message: Message, l10n: FluentLocalization):
    await message.reply(l10n.format_value("ping-msg"))

@router.message(
    IsOwnerFilter(is_owner=True),
    Command(commands=["give_subscription", "gs"]),
)
async def cmd_give_subscription(message: Message, command: CommandObject, l10n: FluentLocalization):
    """
    /give_subscription @username plan [days]
    Пример: /give_subscription @user123 premium 30
    """
    args = command.args
    if not args:
        await message.answer(l10n.format_value("give-subscription-usage"))
        return

    parts = args.split()
    if len(parts) < 2:
        await message.answer(l10n.format_value("give-subscription-usage"))
        return

    username = parts[0].lstrip('@')
    plan = parts[1].lower()

    duration = 30
    if len(parts) >= 3 and parts[2].isdigit():
        duration = int(parts[2])

    user_id = user_storage.get_user_id_by_username(username)
    if not user_id:
        await message.answer(l10n.format_value("user-not-found", {"username": username}))
        return

    bot_config = user_storage.bot_config
    if plan not in bot_config.subscription_plans:
        await message.answer(l10n.format_value("invalid-subscription-plan", {"plan": plan}))
        return

    active_sub = user_storage.get_subscription(user_id)
    if active_sub:
        await message.answer(
            l10n.format_value(
                "subscription-already-active",
                {"username": username, "plan": active_sub["plan"], "expires": active_sub["expires_at"]}
            )
        )
        return

    user_storage.activate_subscription(
        user_id=user_id,
        subscription_id=f"admin_{plan}",
        duration_days=duration
    )

    await message.answer(
        l10n.format_value(
            "subscription-given",
            {"username": username, "plan": plan, "days": duration}
        )
    )

@router.message(
    IsOwnerFilter(is_owner=True),
    Command(commands=["subscriptions", "subs"]),
)
async def cmd_list_subscriptions(message: Message, l10n: FluentLocalization):
    all_subs = user_storage.get_all_active_subscriptions()
    if not all_subs:
        await message.answer(l10n.format_value("no-active-subscriptions"))
        return

    await show_subscription_page(message, 0, all_subs, l10n)

async def show_subscription_page(message, page: int, all_subs, l10n: FluentLocalization):
    sub = all_subs[page]
    username = user_storage.get_username_by_id(sub["user_id"]) or "Неизвестно"
    plan = sub.get("plan", "Не задан")
    expires = sub["expires"].strftime("%Y-%m-%d") if sub["expires"] else "∞"

    text = (
        f"👤 {username} (ID: {sub['user_id']})\n"
        f"📦 План: {plan}\n"
        f"⏳ До: {expires}\n"
        f"Страница {page + 1} из {len(all_subs)}"
    )

    buttons = []

    if page > 0:
        buttons.append([InlineKeyboardButton("⏮️ Назад", callback_data=f"subs_page:{page-1}")])

    buttons.append([InlineKeyboardButton("❌ Отменить", callback_data=f"sub_cancel:{sub['user_id']}"),
                    InlineKeyboardButton("⏳ Продлить", callback_data=f"sub_extend:{sub['user_id']}")])

    if page < len(all_subs) - 1:
        buttons.append([InlineKeyboardButton("⏭️ Вперед", callback_data=f"subs_page:{page+1}")])

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    if isinstance(message, CallbackQuery):
        await message.message.edit_text(text, reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)

@router.callback_query(F.data.startswith("subs_page:"))
async def cb_subs_page(callback: CallbackQuery):
    page = int(callback.data.split(":")[1])
    all_subs = user_storage.get_all_active_subscriptions()
    if not all_subs:
        await callback.answer("Нет активных подписок", show_alert=True)
        return

    await show_subscription_page(callback, page, all_subs, FluentLocalization.load_locale("ru"))

@router.callback_query(F.data.startswith("sub_cancel:"))
async def cb_sub_cancel(callback: CallbackQuery):
    user_id = int(callback.data.split(":")[1])
    user_storage.cancel_subscription(user_id)
    await callback.answer("Подписка отменена", show_alert=True)
    await callback.message.edit_reply_markup(reply_markup=None)


@router.callback_query(F.data.startswith("sub_extend:"))
async def cb_sub_extend(callback: CallbackQuery):
    user_id = int(callback.data.split(":")[1])
    new_date = datetime.now() + timedelta(days=30)
    user_storage.extend_subscription(user_id, new_date)
    await callback.answer("Подписка продлена", show_alert=True)
    await callback.message.edit_text(
        callback.message.text + f"\n✅ Продлено до {new_date.strftime('%Y-%m-%d')}"
    )

@router.callback_query(F.data.startswith("sub_replace:"))
async def cb_sub_replace(callback: CallbackQuery):
    _, user_id, current_plan = callback.data.split(":")
    user_id = int(user_id)

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔵 Basic", callback_data=f"sub_set:{user_id}:basic")],
            [InlineKeyboardButton(text="🟠 Pro", callback_data=f"sub_set:{user_id}:pro")],
            [InlineKeyboardButton(text="🔴 Premium", callback_data=f"sub_set:{user_id}:pro")],
        ]
    )
    await callback.message.answer("Выбери новый план:", reply_markup=kb)


@router.callback_query(F.data.startswith("sub_set:"))
async def cb_sub_set(callback: CallbackQuery):
    _, user_id, new_plan = callback.data.split(":")
    user_id = int(user_id)
    user_storage.replace_subscription(user_id, new_plan)
    await callback.answer("План изменён", show_alert=True)
    await callback.message.edit_text(
        callback.message.text + f"\n✅ Новый план: {new_plan}"
    )
