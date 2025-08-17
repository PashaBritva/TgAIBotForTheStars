hello-msg =
    <b>👊 Привет!</b>
    Я ИИ-бот, готовый помочь вам с любыми вопросами. Используйте команды ниже для настройки и взаимодействия:

    • /settings - настроить ИИ
    • /subscribe - оформить подписку

    Что бы задавть вопрос ИИ, просто что то напишите или отправьте <code>txt</code> документ

hello-owner =
    <b>👊 Привет, владелец!</b>
    Вы можете использовать следующие команды:

    • /settings - настроить ИИ
    • /subscriptions (subs) - управлять подписками
    • /give_subscription (gs) - выдать подписку
    • /ping - проверить работоспособность

donate-invoice-title =
    Донат автору

donate-invoice-description =
    На сумму в {$amount ->
        [one] {$amount} звезду
        [few] {$amount} звезды
       *[other] {$amount} звёзд
    }

donate-button-pay =
    Оплатить {$amount} XTR

donate-button-cancel =
    Отменить операцию

donate-input-error =
    Пожалуйста, введите сумму в формате <code>/donate [ЧИСЛО]</code>, где [ЧИСЛО] это сумма доната, от ⭐️ 1 до ⭐️ 2500.

    Примеры:
    • <code>/donate 100</code> - задонатить 100 ⭐️
    • <code>/donate 500</code> - задонатить 500 ⭐️
    • <code>/donate 1000</code> - задонатить 1000 ⭐️

donate-paysupport-tid-tip =
    <blockquote>Получить его вы можете после того, как оплатите донат.
    Просто нажмите на сообщение <b>"Вы успешно перевели ⭐️ .."</b> и скопируйте оттуда ID транзакции.</blockquote>

donate-paysupport-message =
    Если вы хотите оформить рефанд, воспользуйтесь командой /refund

    🤓 Вам понадобится ID транзакции.
    {donate-paysupport-tid-tip}

donate-refund-input-error =
    Пожалуйста, укажите идентификатор транзакции в формате <code>/refund [id]</code>, где [id] это идентификатор транзакции, который вы получили после доната.

    {donate-paysupport-tid-tip}

donate-refund-success =
    Рефанд произведен успешно. Потраченные звёзды уже вернулись на ваш счёт в Telegram.

donate-refund-code-not-found =
    Транзакция с указанным идентификатором не найдена. Пожалуйста, проверьте введенные данные и повторите ещё раз.

donate-refund-already-refunded =
    Рефанд по этой транзакции уже был ранее произведен.

donate-cancel-payment =
    😢 Донат отменен.

donate-successful-payment =
    <b>🫡 Спасибо!</b>
    Ваш донат успешно принят.

ping-msg =
    <b>👊 Up & Running!</b>

# AI bot specific strings
ai-limit-reached = 
    Лимит бесплатных запросов исчерпан. Пожалуйста, подождите { $hours }ч { $minutes }м или оформите подписку.

ai-error = 
    Произошла ошибка при обработке запроса. Пожалуйста, попробуйте позже.

ai-thinking = 
    думаю...

ai-empty-response = 
    ИИ не вернул ответ. Пожалуйста, попробуйте перефразировать запрос.

settings-menu = 
    <b>⚙️ Настройки ИИ-бота</b>
    Выберите категорию настроек:

settings-model = 
    🤖 Модель ИИ

settings-prompt = 
    📝 Системный промт

settings-advanced = 
    ⚙️ Дополнительные настройки

settings-import = 
    📥 Импорт настроек

settings-export = 
    📤 Экспорт настроек

settings-model-select = 
    <b>🤖 Выбор модели ИИ</b>
    Выберите модель, которую хотите использовать:

settings-model-set = 
    Модель { $model } успешно установлена.

settings-prompt-enter = 
    <b>📝 Системный промт</b>
    Текущий промт: "{ $current }"
    
    Отправьте новое сообщение с желаемым системным промтом.

settings-prompt-saved = 
    Системный промт успешно обновлен.

settings-temperature = 
    🔥 Температура: { $value }

settings-temperature-prompt = 
    Отправьте новое значение температуры (от 0.0 до 1.0).

settings-temperature-saved = 
    Температура успешно установлена на { $value }.

settings-stream = 
    📡 Потоковая передача: { $status }

settings-stream-toggled = 
    Потоковая передача { $status }.

settings-advanced-title = 
    <b>⚙️ Дополнительные настройки</b>
    Настройте дополнительные параметры ИИ:

give-subscription-usage = 
    Использование: /give_subscription @username план [дни]\nПример: /give_subscription @user123 premium 30

user-not-found = 
    Пользователь { $username } не найден в базе данных.

subscribe-description = 
    <b>🌟 Подписка на ИИ-бота</b>
    Выберите подходящий тарифный план:

subscribe-basic = 
    🌱 Базовый ({ $price } ⭐ на { $duration } дней)

subscribe-premium = 
    🌿 Премиум ({ $price } ⭐ на { $duration } дней)

subscribe-pro = 
    🌳 Про ({ $price } ⭐ на { $duration } дней)

subscribe-invalid = 
    Неверный тарифный план.

subscribe-invoice-title = 
    Подписка: { $plan }

subscribe-invoice-desc = 
    Подписка уровня { $plan } на { $duration } дней

subscribe-pay = 
    Оплатить { $plan } ({ $price } ⭐)

subscribe-success = 
    <b>✅ Подписка активирована!</b>
    Ваша подписка уровня { $plan } активна на { $days } дней.

subscription-required = 
    Для продолжения работы требуется подписка. Бесплатные запросы станут доступны через { $reset_in }.

subscribe-cancelled = 
    <b>🚫 Подписка не оформлена</b>
    Вы отменили оформление подписки.

subscribe-current = 
    <b>✅ Ваша текущая подписка: { $plan }</b>
    Активна еще { $days_left } дней.
    Стоимость: { $price } ⭐ за { $duration } дней

subscribe-renew = 
    🔁 Продлить подписку { $plan }

subscribe-cancel = 
    ❌ Отменить подписку

subscribe-cancel-confirmation = 
    <b>⚠️ Вы уверены, что хотите отменить подписку?</b>
    Это действие нельзя отменить.

subscribe-cancel-confirm = 
    ✅ Подписка отменена

subscription-required = 
    Для продолжения работы требуется подписка. Бесплатные запросы станут доступны через { $reset_in }.

subscription-given = 
    <b>✅ Подписка активирована!</b>
    Подписка для <code>{ $username }</code> уровня <code>{ $plan }</code> активна на <code>{ $days }</code> дней.

no-active-subscriptions = 

settings-import-instructions = 
    <b>📥 Инструкция по импорту</b>
    Отправьте JSON с настройками, который вы получили при экспорте.

settings-import-success = 
    Настройки успешно импортированы.

settings-import-error = 
    Ошибка при импорте настроек. Пожалуйста, проверьте формат данных.

settings-export-complete = 
    <b>📤 Экспорт завершен</b>
    Настройки экспортированы. Вы можете скопировать JSON и использовать его для восстановления настроек.

back = 
    ◀️ Назад

cancel = 
    Отмена