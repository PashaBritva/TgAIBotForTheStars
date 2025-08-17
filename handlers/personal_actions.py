import asyncio

from datetime import datetime

import structlog
from structlog.typing import FilteringBoundLogger

from aiogram import Router, F, Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, LabeledPrice, InlineKeyboardMarkup, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramRetryAfter

from fluent.runtime import FluentLocalization
from config_reader import get_config, BotConfig

from services.ai_service import AIService
from services.storage import DB, UserStorage, AssociativeMemory

import json
import re
import os

router = Router()
router.message.filter(F.chat.type == "private")
logger: FilteringBoundLogger = structlog.get_logger()

# Initialize services
bot_config: BotConfig = get_config(model=BotConfig, root_key="bot")
ai_service = AIService(os.getenv(bot_config.ai_api_key.get_secret_value()))
db = DB()
user_storage = UserStorage(db.conn, "personal_action")
memory = AssociativeMemory(ai_service=ai_service, persist_dir="data/memory")

def clean_ai_response(text: str) -> str:
    """Удаляет теги вроде <think>, <output>, <execute> и т.п."""
    # text = re.sub(
    #     r'<\s*think[^>]*>(.*?)<\s*/\s*think\s*>',
    #     r'🧠 Модель думает:\n\1\n',
    #     text,
    #     flags=re.DOTALL | re.IGNORECASE
    # )
    text = re.sub(
        r'<\s*think[^>]*>',
        r'🧠 Модель думает:\n',
        text,
        flags=re.IGNORECASE
    )
    text = re.sub(
        r'<\s*/\s*think\s*>',
        r'\n✅ Финальный ответ:',
        text,
        flags=re.IGNORECASE
    )
    text = re.sub(
        r'<\s*output[^>]*>(.*?)<\s*/\s*output\s*>',
        r'✅ Финальный ответ:\n\1',
        text,
        flags=re.DOTALL | re.IGNORECASE
    )
    text = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.*?)\*", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]*)`", r"<code>\1</code>", text)
    text = re.sub(r"```([^`]*)```", r"<code>\1</code>", text, flags=re.S)

    return text.strip()

async def process_ai_request(
    message: Message,
    user_id: int,
    input_text: str,
    l10n: FluentLocalization,
    bot: Bot,
    state: FSMContext
):
    """Общая логика для текста и файлов"""
    try:
        limits = user_storage.check_limits(user_id)
        if not limits.get("allowed", True) and not limits.get("is_friend", False):
            reset_in = limits.get("reset_in", 3600)
            hours, remainder = divmod(reset_in, 3600)
            minutes, _ = divmod(remainder, 60)
            await message.answer(
                l10n.format_value("ai-limit-reached", {"hours": hours, "minutes": minutes})
            )
            return
    except Exception as e:
        logger.error("Failed to check limits", user_id=user_id, error=str(e))
        await message.answer(l10n.format_value("ai-error"))
        return

    try:
        settings = user_storage.get_settings(user_id)
        base_system_prompt = settings.system_prompt
        use_stream = settings.stream
    except Exception as e:
        logger.error("Failed to get settings", user_id=user_id, error=str(e))
        base_system_prompt = "You are a helpful assistant"

    thinking_msg = None
    full_response = ""
    last_edited_text = ""

    try:
        relevant_memories = []
        try:
            relevant_memories = await memory.recall(user_id, input_text)
            logger.info("Memory recall successful", count=len(relevant_memories))
        except Exception as e:
            logger.warning("Memory recall failed", user_id=user_id, error=str(e))

        context = "\n".join([f"[Память] {m}" for m in relevant_memories])
        
        if context:
            enhanced_system_prompt = (
                f"{base_system_prompt}\n\n"
                "### Память о пользователе\n"
                "Ты ведёшь диалог с пользователем. Вот что ты помнишь из прошлых сообщений:\n"
                f"{context}\n\n"
                "Если пользователь спрашивает 'о чём мы говорили?', 'что я говорил?' или подобное — "
                "кратко перескажи суть предыдущих сообщений. Не говори 'мы не говорили'."
            )
        else:
            enhanced_system_prompt = base_system_prompt

        from copy import deepcopy
        enhanced_settings = deepcopy(settings)
        enhanced_settings.system_prompt = enhanced_system_prompt

        thinking_msg = await message.answer("⏳ " + l10n.format_value("ai-thinking"))

        last_typing_time = datetime.now()

        async def send_typing_if_needed():
            nonlocal last_typing_time
            now = datetime.now()
            if (now - last_typing_time).total_seconds() > 4.5:
                try:
                    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
                    last_typing_time = now
                except TelegramRetryAfter as e:
                    logger.warning("Flood control: retry after", retry_after=e.retry_after)
                    await asyncio.sleep(e.retry_after)
                    try:
                        await bot.send_chat_action(chat_id=message.chat.id, action="typing")
                        last_typing_time = now
                    except:
                        pass
                except Exception as e:
                    logger.error("Failed to send typing", error=str(e))

        await send_typing_if_needed()

        if use_stream:
            buffer = ""
            last_edit_time = datetime.now()

            async for chunk in ai_service.generate_response(user_id, input_text, enhanced_settings):
                if chunk.strip():
                    buffer += chunk

                    now = datetime.now()
                    time_since_last_edit = (now - last_edit_time).total_seconds()

                    if time_since_last_edit > 1.5 or len(buffer) > 5:
                        full_response += buffer
                        buffer = ""

                        cleaned = clean_ai_response(full_response)
                        if cleaned != last_edited_text:
                            try:
                                await thinking_msg.edit_text(cleaned, parse_mode="HTML")
                                last_edited_text = cleaned
                                last_edit_time = now
                            except TelegramBadRequest as e:
                                if "message is not modified" not in str(e):
                                    logger.error("Failed to edit message", error=str(e))
                            except Exception as e:
                                logger.error("Unexpected error editing message", error=str(e))

                        if (now - last_typing_time).total_seconds() > 4.5:
                            await send_typing_if_needed()

            if buffer:
                full_response += buffer
                cleaned = clean_ai_response(full_response)
                if cleaned != last_edited_text:
                    try:
                        await thinking_msg.edit_text(cleaned, parse_mode="HTML")
                    except TelegramBadRequest:
                        pass
        else:
            full_response = ""
            async for chunk in ai_service.generate_response(user_id, input_text, enhanced_settings):
                full_response += chunk

        cleaned_final = clean_ai_response(full_response)

        if not use_stream:
            if cleaned_final:
                if cleaned_final != last_edited_text:
                    try:
                        await thinking_msg.edit_text(cleaned_final, parse_mode="HTML")
                    except TelegramBadRequest:
                        pass
            elif not cleaned_final:
                await thinking_msg.edit_text(l10n.format_value("ai-empty-response"))

        if input_text.strip():
            await memory.store_message(user_id, input_text, "user")
        if cleaned_final.strip():
            await memory.store_message(user_id, cleaned_final, "assistant")

    except Exception as e:
        logger.error("ai_request_failed", user_id=user_id, error=str(e), exc_info=True)
        try:
            if thinking_msg:
                await thinking_msg.edit_text(l10n.format_value("ai-error"))
            else:
                await message.answer(l10n.format_value("ai-error"))
        except:
            pass

# FSM for settings
class SettingsStates(StatesGroup):
    waiting_for_prompt = State()
    waiting_for_temperature = State()
    waiting_for_import = State()

@router.message(Command("start"))
async def cmd_start(message: Message, l10n: FluentLocalization):
    user_id = message.from_user.id
    username = message.from_user.username
    
    user_storage.update_username(user_id, username.lower())

    await message.answer(
        l10n.format_value("hello-msg")
    )

# Settings handlers
@router.message(Command("settings"))
async def cmd_settings(message: Message, l10n: FluentLocalization):
    logger.info("cmd_settings_called", user_id=message.from_user.id)
    kb = InlineKeyboardBuilder()
    kb.button(text=l10n.format_value("settings-model"), callback_data="settings:model")
    kb.button(text=l10n.format_value("settings-prompt"), callback_data="settings:prompt")
    kb.button(text=l10n.format_value("settings-advanced"), callback_data="settings:advanced")
    kb.button(text=l10n.format_value("settings-import"), callback_data="settings:import")
    kb.button(text=l10n.format_value("settings-export"), callback_data="settings:export")
    kb.adjust(2, 2, 1)

    await message.answer(
        l10n.format_value("settings-menu"),
        reply_markup=kb.as_markup()
    )

@router.callback_query(F.data.startswith("settings:"))
async def settings_menu(callback: CallbackQuery, l10n: FluentLocalization, state: FSMContext):
    logger.info("settings_menu_called", user_id=callback.from_user.id, data=callback.data)
    action = callback.data.split(":")[1]
    
    user_id = callback.from_user.id

    if action == "model":
        logger.info("settings_model_selected", user_id=callback.from_user.id)
        models = await ai_service.get_available_models()
        kb = InlineKeyboardBuilder()
        for model in models:
            kb.button(
                text=f"{model.name} ({model.context_window} tokens)",
                callback_data=f"model:set:{model.id}"
            )
        kb.button(text=l10n.format_value("back"), callback_data="settings:main")
        kb.adjust(1)
        await callback.message.edit_text(
            l10n.format_value("settings-model-select"),
            reply_markup=kb.as_markup()
        )
    
    elif action == "prompt":
        logger.info("settings_prompt_selected", user_id=callback.from_user.id)
        current = user_storage.get_settings(callback.from_user.id).system_prompt
        await callback.message.edit_text(
            l10n.format_value("settings-prompt-enter", {"current": current}),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                {"text": l10n.format_value("back"), "callback_data": "settings:main"}
            ]])
        )
        await state.set_state(SettingsStates.waiting_for_prompt)
    
    elif action == "advanced":
        logger.info("settings_advanced_selected", user_id=callback.from_user.id)
        settings = user_storage.get_settings(callback.from_user.id)
        kb = InlineKeyboardBuilder()
        kb.button(
            text=l10n.format_value("settings-temperature", {"value": settings.temperature}),
            callback_data="settings:temperature"
        )
        kb.button(
            text=l10n.format_value("settings-stream", {"status": "✅" if settings.stream else "❌"}),
            callback_data="settings:stream"
        )
        kb.button(text=l10n.format_value("back"), callback_data="settings:main")
        kb.adjust(1)
        await callback.message.edit_text(
            l10n.format_value("settings-advanced-title"),
            reply_markup=kb.as_markup()
        )
    
    elif action == "import":
        logger.info("settings_import_selected", user_id=callback.from_user.id)
        await callback.message.edit_text(
            l10n.format_value("settings-import-instructions"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                {"text": l10n.format_value("back"), "callback_data": "settings:main"}
            ]])
        )
        await state.set_state(SettingsStates.waiting_for_import)
    
    elif action == "export":
        logger.info("settings_export_selected", user_id=callback.from_user.id)
        settings = user_storage.export_settings(callback.from_user.id)
        await callback.message.answer(
            f"```json\n{json.dumps(settings, indent=2, ensure_ascii=False)}\n```",
            parse_mode="MarkdownV2"
        )
        await callback.message.edit_text(
            l10n.format_value("settings-export-complete"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                {"text": l10n.format_value("back"), "callback_data": "settings:main"}
            ]])
        )
    
    elif action == "main":
        logger.info("settings_main_selected", user_id=callback.from_user.id)
        kb = InlineKeyboardBuilder()
        kb.button(text=l10n.format_value("settings-model"), callback_data="settings:model")
        kb.button(text=l10n.format_value("settings-prompt"), callback_data="settings:prompt")
        kb.button(text=l10n.format_value("settings-advanced"), callback_data="settings:advanced")
        kb.button(text=l10n.format_value("settings-import"), callback_data="settings:import")
        kb.button(text=l10n.format_value("settings-export"), callback_data="settings:export")
        kb.adjust(2, 2, 1)
        await callback.message.edit_text(
            l10n.format_value("settings-menu"),
            reply_markup=kb.as_markup()
        )
    
    elif action == "stream":
        logger.info("toggle_stream_handler_called", user_id=callback.from_user.id)
        settings = user_storage.get_settings(user_id)
        settings.stream = not settings.stream
        user_storage.update_settings(user_id, settings)

        status = "✅" if settings.stream else "❌"
        
        kb = InlineKeyboardBuilder()
        kb.button(
            text=l10n.format_value("settings-temperature", {"value": round(settings.temperature, 2)}),
            callback_data="settings:temperature"
        )
        kb.button(
            text=l10n.format_value("settings-stream", {"status": status}),
            callback_data="settings:stream"
        )
        kb.button(text=l10n.format_value("back"), callback_data="settings:main")
        kb.adjust(1)
        
        try:
            await callback.message.edit_text(
                l10n.format_value("settings-advanced-title"),
                reply_markup=kb.as_markup()
            )
        except TelegramBadRequest:
            pass
        
        status = "✅" if settings.stream else "❌"
        await callback.answer(l10n.format_value("settings-stream-toggled", {"status": status}))

    elif action == "temperature":
        logger.info("settings_temperature_handler_called", user_id=callback.from_user.id)
        await callback.message.edit_text(
            l10n.format_value("settings-temperature-prompt"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                {"text": l10n.format_value("back"), "callback_data": "settings:advanced"}
            ]])
        )
        await state.update_data(prev_message_id=callback.message.message_id)
        await state.set_state(SettingsStates.waiting_for_temperature)
        await callback.answer()

    await callback.answer()

@router.callback_query(F.data.startswith("model:set:"))
async def set_model(callback: CallbackQuery, l10n: FluentLocalization, state: FSMContext):
    logger.info("set_model_handler_called", user_id=callback.from_user.id)
    model_id = callback.data.split(":")[2]
    user_id = callback.from_user.id
    settings = user_storage.get_settings(user_id)
    settings.model = model_id
    user_storage.update_settings(user_id, settings)
    
    await callback.answer(l10n.format_value("settings-model-set", {"model": model_id}))
    await settings_menu(callback, l10n, state)

@router.message(SettingsStates.waiting_for_temperature)
async def process_temperature(message: Message, l10n: FluentLocalization, state: FSMContext):
    logger.info("process_temperature_handler_called", user_id=message.from_user.id)
    try:
        temperature = float(message.text)
        if not (0.0 <= temperature <= 1.0):
            raise ValueError("Temperature must be between 0.0 and 1.0")
        
        user_id = message.from_user.id
        settings = user_storage.get_settings(user_id)
        settings.temperature = temperature
        user_storage.update_settings(user_id, settings)
        
        data = await state.get_data()
        prev_message_id = data.get("prev_message_id")
        
        kb = InlineKeyboardBuilder()
        kb.button(
            text=l10n.format_value("settings-temperature", {"value": round(settings.temperature, 2)}),
            callback_data="settings:temperature"
        )
        kb.button(
            text=l10n.format_value("settings-stream", {"status": "✅" if settings.stream else "❌"}),
            callback_data="settings:stream"
        )
        kb.button(text=l10n.format_value("back"), callback_data="settings:main")
        kb.adjust(1)
        
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=prev_message_id,
                text=l10n.format_value("settings-advanced-title"),
                reply_markup=kb.as_markup()
            )
        except TelegramBadRequest:
            pass
        
        await message.answer(
            text=l10n.format_value("settings-temperature-saved", {"value": round(temperature, 2)}),
            reply_markup=kb.as_markup()
        )
        
    except Exception as e:
        logger.error("temperature_processing_error", user_id=message.from_user.id, error=str(e))
        await message.answer(
            l10n.format_value("settings-temperature-error", {"error": str(e)})
        )
    
    await state.clear()

@router.message(SettingsStates.waiting_for_prompt)
async def process_new_prompt(message: Message, l10n: FluentLocalization, state: FSMContext):
    logger.info("process_new_prompt_called", user_id=message.from_user.id)
    user_id = message.from_user.id
    new_prompt = message.text
    
    settings = user_storage.get_settings(user_id)
    settings.system_prompt = new_prompt
    user_storage.update_settings(user_id, settings)
    
    await message.answer(
        l10n.format_value("settings-prompt-saved"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            {"text": l10n.format_value("back"), "callback_data": "settings:main"}
        ]])
    )
    await state.clear()

@router.message(SettingsStates.waiting_for_import)
async def process_import_settings(message: Message, l10n: FluentLocalization, state: FSMContext):
    logger.info("process_import_settings_called", user_id=message.from_user.id)
    try:
        settings_data = json.loads(message.text, strict=False)
        user_storage.import_settings(message.from_user.id, settings_data)
        await message.answer(l10n.format_value("settings-import-success"))
    except Exception as e:
        logger.error("settings_import_failed", user_id=message.from_user.id, error=str(e))
        await message.answer(l10n.format_value("settings-import-error"))
    
    await state.clear()
    await cmd_settings(message, l10n)

@router.message(Command("subscribe"))
async def cmd_subscribe(message: Message, l10n: FluentLocalization):
    user_id = message.from_user.id
    subscription = user_storage.get_subscription(user_id)
    
    if subscription and subscription["active"]:
        expires_at = subscription["expires_at"]
        now = datetime.now()
        days_left = (expires_at - now).days + 1
        
        if subscription["id"].startswith("admin_"):
            plan = subscription["id"][6:]
        else:
            plan = subscription["id"].split('_')[0]
        
        plan_info = bot_config.subscription_plans.get(plan, {
            "price": "N/A",
            "duration": "N/A"
        })
        
        kb = InlineKeyboardBuilder()
        kb.button(
            text=l10n.format_value("subscribe-renew", {"plan": plan}),
            callback_data=f"subscribe:{plan}"
        )
        kb.button(
            text=l10n.format_value("subscribe-cancel"),
            callback_data="subscribe:cancel_subscription"
        )
        kb.adjust(1)
        
        await message.answer(
            l10n.format_value(
                "subscribe-current",
                {
                    "plan": plan,
                    "days_left": days_left,
                    "price": plan_info["price"],
                    "duration": plan_info["duration"]
                }
            ),
            reply_markup=kb.as_markup()
        )
    else:
        premium_price, premium_days = bot_config.subscription_plans["premium"]["price"], bot_config.subscription_plans["premium"]["duration"]
        basic_price, basic_days = bot_config.subscription_plans["basic"]["price"], bot_config.subscription_plans["basic"]["duration"]
        pro_price, pro_days = bot_config.subscription_plans["pro"]["price"], bot_config.subscription_plans["pro"]["duration"]
        
        kb = InlineKeyboardBuilder()
        kb.button(
            text=l10n.format_value("subscribe-premium", {"price": premium_price, "duration": premium_days}),
            callback_data="subscribe:premium"
        )
        kb.button(
            text=l10n.format_value("subscribe-basic", {"price": basic_price, "duration": basic_days}),
            callback_data="subscribe:basic"
        )
        kb.button(
            text=l10n.format_value("subscribe-pro", {"price": pro_price, "duration": pro_days}),
            callback_data="subscribe:pro"
        )
        kb.adjust(1)
        
        await message.answer(
            l10n.format_value("subscribe-description"),
            reply_markup=kb.as_markup()
        )

@router.callback_query(F.data.startswith("subscribe:"))
async def process_subscription(callback: CallbackQuery, l10n: FluentLocalization):
    logger.info("process_subscription_called", user_id=callback.from_user.id, data=callback.data)
    plan = callback.data.split(":")[1]

    user_id=callback.from_user.id

    if plan == "cancel":
        await callback.message.delete()
    
    elif plan == "cancel_subscription":
        kb = InlineKeyboardBuilder()
        kb.button(
            text=l10n.format_value("subscribe-cancel-confirm"),
            callback_data="subscribe:confirm_cancel"
        )
        kb.button(
            text=l10n.format_value("cancel"),
            callback_data="subscribe:back_to_subscription"
        )
        kb.adjust(1)
        
        await callback.message.edit_text(
            l10n.format_value("subscribe-cancel-confirmation"),
            reply_markup=kb.as_markup()
        )
        await callback.answer()
    
    elif plan == "confirm_cancel":
        user_id = callback.from_user.id
        user_storage.cancel_subscription(user_id)
        
        await cmd_subscribe(callback.message, l10n)
        await callback.answer(l10n.format_value("subscribe-cancelled"))

    elif plan == "back_to_subscription":
        await cmd_subscribe(callback.message, l10n)
        await callback.answer()

    if plan not in bot_config.subscription_plans:
        await callback.answer(l10n.format_value("subscribe-invalid"))
        return
    
    plan_data = bot_config.subscription_plans[plan]
    price = plan_data["price"]
    duration = plan_data["duration"]
    
    prices = [LabeledPrice(label=f"{plan.capitalize()} Subscription", amount=price)]
    
    kb = InlineKeyboardBuilder()
    kb.button(
        text=l10n.format_value("subscribe-pay", {"plan": plan, "price": price}),
        pay=True
    )
    kb.button(
        text=l10n.format_value("cancel"),
        callback_data="subscribe:cancel"
    )
    kb.adjust(1)
    
    await callback.message.answer_invoice(
        title=l10n.format_value("subscribe-invoice-title", {"plan": plan}),
        description=l10n.format_value("subscribe-invoice-desc", {"plan": plan, "duration": duration}),
        prices=prices,
        provider_token="",
        payload=f"subscribe:{plan}",
        currency="XTR",
        reply_markup=kb.as_markup()
    )
    await callback.answer()

@router.message(F.successful_payment)
async def on_successful_subscription(message: Message, l10n: FluentLocalization):
    logger.info("on_successful_subscription_called", user_id=message.from_user.id)
    payload = message.successful_payment.invoice_payload
    if not payload.startswith("subscribe:"):
        return
    
    plan = payload.split(":")[1]
    if plan not in bot_config.subscription_plans:
        return
    
    duration = bot_config.subscription_plans[plan]["duration"]
    
    user_storage.activate_subscription(
        user_id=message.from_user.id,
        subscription_id=f"{plan}_{message.successful_payment.telegram_payment_charge_id}",
        duration_days=duration
    )
    
    await message.answer(
        l10n.format_value("subscribe-success", {"plan": plan, "days": duration}),
        message_effect_id="5159385139981059251"  # Heart reaction
    )

@router.message(F.document)
async def handle_txt_file(message: Message, l10n: FluentLocalization, bot: Bot, state: FSMContext):
    logger.info("handle_txt_file_called", user_id=message.from_user.id)
    user_id = message.from_user.id
    username = message.from_user.username
    
    user_storage.update_username(user_id, username.lower())
    
    if not message.document.file_name.endswith('.txt'):
        return

    current_state = await state.get_state()
    if current_state is not None:
        return

    file = await bot.get_file(message.document.file_id)
    file_content = await bot.download_file(file.file_path)
    try:
        text = file_content.read().decode('utf-8')
    except UnicodeDecodeError:
        await message.answer(l10n.format_value("file-encoding-error"))
        return

    await process_ai_request(
        message=message,
        user_id=message.from_user.id,
        input_text=text,
        l10n=l10n,
        bot=bot,
        state=state
    )

# Main AI handler
@router.message(F.text, ~F.text.startswith("/"))
async def handle_ai_request(message: Message, l10n: FluentLocalization, bot: Bot, state: FSMContext):
    logger.info("handle_ai_request_called", user_id=message.from_user.id)
    user_id = message.from_user.id
    username = message.from_user.username
    
    user_storage.update_username(user_id, username.lower())

    current_state = await state.get_state()
    if current_state is not None:
        return

    await process_ai_request(
        message=message,
        user_id=message.from_user.id,
        input_text=message.text,
        l10n=l10n,
        bot=bot,
        state=state
    )

@router.shutdown()
async def shutdown():
    await ai_service.close()