# Errors — Русский

`83` error keys. Canonical texts live in the code (`register_service_errors`); localized texts in `translations/errors.ru.json`.

| Код | Статус | Параметры | Действие | Текст |
|---|---|---|---|---|
| `error.400.bad_request` | 400 | — | `fix_input` | Некорректный запрос |
| `error.400.captcha_invalid` | 400 | — | `retry` | Проверка капчи не пройдена. Пожалуйста, попробуйте ещё раз. |
| `error.400.captcha_required` | 400 | — | `retry` | Требуется токен капчи. |
| `error.400.expected_account_invalid` | 400 | — | `bug` | Ожидаемый аккаунт указан в недопустимом формате |
| `error.400.expected_list` | 400 | — | `fix_input` | Ожидался список элементов |
| `error.400.field.blank` | 400 | `field` | `fix_input` | Поле «{field}» не может быть пустым |
| `error.400.field.does_not_exist` | 400 | `field` | `fix_input` | «{field}» не существует |
| `error.400.field.invalid` | 400 | `field` | `fix_input` | Поле «{field}» содержит недопустимое значение |
| `error.400.field.invalid_choice` | 400 | `field` | `fix_input` | Недопустимый вариант для поля «{field}» |
| `error.400.field.max_length` | 400 | `field`, `max_length` | `fix_input` | Поле «{field}» должно содержать не более {max_length} символов |
| `error.400.field.max_value` | 400 | `field`, `max_value` | `fix_input` | Значение поля «{field}» должно быть не больше {max_value} |
| `error.400.field.min_length` | 400 | `field`, `min_length` | `fix_input` | Поле «{field}» должно содержать не менее {min_length} символов |
| `error.400.field.min_value` | 400 | `field`, `min_value` | `fix_input` | Значение поля «{field}» должно быть не меньше {min_value} |
| `error.400.field.null` | 400 | `field` | `fix_input` | Поле «{field}» не может быть null |
| `error.400.field.required` | 400 | `field` | `fix_input` | Поле «{field}» обязательно |
| `error.400.field.unique` | 400 | `field` | `fix_input` | Значение поля «{field}» должно быть уникальным |
| `error.400.invalid_ad_id` | 400 | — | `fix_input` | Недопустимый идентификатор объявления |
| `error.400.posts_assignee_invalid` | 400 | — | `fix_input` | Этого человека нельзя назначить здесь |
| `error.400.posts_audience_invalid` | 400 | `keys` | `fix_input` | Неизвестные получатели: {keys} |
| `error.400.posts_audience_not_allowed` | 400 | — | `fix_input` | Этот вид поста нельзя адресовать группе |
| `error.400.posts_body_too_long` | 400 | `max` | `fix_input` | Текст длиннее {max} символов |
| `error.400.posts_category_required` | 400 | — | `fix_input` | Выберите категорию |
| `error.400.posts_category_unknown` | 400 | `category` | `fix_input` | Неизвестная категория {category} |
| `error.400.posts_cover_not_an_image` | 400 | — | `fix_input` | Обложка должна быть одним из изображений поста |
| `error.400.posts_empty_post` | 400 | — | `fix_input` | Посту нужен заголовок, текст или хотя бы одно изображение |
| `error.400.posts_expires_in_past` | 400 | — | `fix_input` | Дата актуальности должна быть в будущем |
| `error.400.posts_extra_not_allowed` | 400 | — | `fix_input` | Для такого поста дополнительные данные не принимаются |
| `error.400.posts_extra_required` | 400 | — | `fix_input` | Для такого поста нужны дополнительные данные |
| `error.400.posts_extra_too_large` | 400 | `max` | `fix_input` | Дополнительные данные больше {max} байт |
| `error.400.posts_image_ref_invalid` | 400 | — | `fix_input` | Это изображение не является корректной ссылкой на загрузку |
| `error.400.posts_no_lifecycle` | 400 | — | `fix_input` | У этого вида поста нет статуса, который можно изменить |
| `error.400.posts_note_required` | 400 | — | `fix_input` | Укажите причину изменения |
| `error.400.posts_reach_invalid` | 400 | — | `fix_input` | Выберите, кто читает пост: всё пространство или только те, кто его обрабатывает |
| `error.400.posts_reach_not_allowed` | 400 | — | `fix_input` | Для этого вида поста круг читателей не выбирается отдельно |
| `error.400.posts_status_not_allowed` | 400 | `status` | `fix_input` | Пост этого вида нельзя сохранить как {status} |
| `error.400.posts_title_not_allowed` | 400 | — | `fix_input` | У этого вида поста нет заголовка |
| `error.400.posts_title_required` | 400 | — | `fix_input` | Для этого вида поста нужен заголовок |
| `error.400.posts_too_many_images` | 400 | `max` | `fix_input` | К посту можно прикрепить не более {max} изображений |
| `error.400.posts_unknown_kind` | 400 | — | `fix_input` | Неизвестный вид поста |
| `error.400.too_many_ids` | 400 | `requested`, `limit` | `fix_input` | Слишком много идентификаторов: запрошено {requested}, максимум {limit} за один запрос |
| `error.400.validation_error` | 400 | — | `fix_input` | Ошибка валидации |
| `error.400.verification_failed` | 400 | — | `verify` | Проверка не пройдена |
| `error.400.verification_invalid_factor` | 400 | — | `verify` | Этот способ подтверждения недоступен |
| `error.401.unauthorized` | 401 | — | `reauthenticate` | Требуется аутентификация |
| `error.402.payment_required` | 402 | — | `retry` | Требуется оплата |
| `error.403.delegation_scope` | 403 | — | `bug` | Делегированный доступ не распространяется на этот запрос |
| `error.403.forbidden` | 403 | — | `retry` | У вас нет прав для выполнения этого действия |
| `error.403.network_blocked` | 403 | — | `contact_support` | Запросы из этой сети не разрешены. |
| `error.403.posts_forbidden` | 403 | — | `retry` | Здесь вам это недоступно |
| `error.403.posts_image_not_owned` | 403 | — | `retry` | Прикрепите файлы, которые загрузили вы сами |
| `error.403.posts_write_requires_account` | 403 | — | `reauthenticate` | Войдите, чтобы публиковать |
| `error.403.verification_enrollment_required` | 403 | — | `verify` | Требуется регистрация фактора подтверждения. |
| `error.403.verification_required` | 403 | — | `verify` | Требуется дополнительная проверка |
| `error.404.ad_not_found` | 404 | — | `retry` | Объявление не найдено |
| `error.404.not_found` | 404 | — | `retry` | Запрошенный ресурс не найден |
| `error.404.posts_post_not_found` | 404 | — | `retry` | Пост не найден |
| `error.404.verification_challenge_not_found` | 404 | — | `verify` | Запрос на подтверждение не найден или истёк |
| `error.405.method_not_allowed` | 405 | — | `retry` | Метод не разрешён |
| `error.406.not_acceptable` | 406 | — | `retry` | Недопустимый формат ответа |
| `error.408.request_timeout` | 408 | — | `retry` | Время ожидания запроса истекло |
| `error.409.account_mismatch` | 409 | — | `reauthenticate` | Запрос отправлен от имени аккаунта, в который здесь не выполнен вход |
| `error.409.conflict` | 409 | — | `fix_input` | Ресурс уже существует |
| `error.409.posts_client_key_reused` | 409 | — | `fix_input` | Этот ключ запроса уже использован в другом месте, отправьте новый |
| `error.409.posts_not_assignable` | 409 | — | `fix_input` | Назначить исполнителя можно только опубликованному посту |
| `error.409.posts_not_editable` | 409 | — | `fix_input` | Этот пост больше нельзя редактировать |
| `error.409.posts_state_conflict` | 409 | `state` | `retry` | Статус уже изменился, сейчас он {state} |
| `error.409.posts_status_move_not_allowed` | 409 | `from_status`, `to_status` | `fix_input` | Публикацию нельзя перевести из {from_status} в {to_status} |
| `error.409.posts_transition_not_allowed` | 409 | `from_state`, `to_state` | `fix_input` | Статус нельзя изменить с {from_state} на {to_state} |
| `error.410.gone` | 410 | — | `retry` | Ресурс был безвозвратно удалён |
| `error.413.payload_too_large` | 413 | — | `retry` | Тело запроса слишком большое |
| `error.415.unsupported_media_type` | 415 | — | `retry` | Неподдерживаемый тип данных |
| `error.422.unprocessable_entity` | 422 | — | `wait_and_retry` | Невозможно обработать данные запроса |
| `error.423.locked` | 423 | — | `wait_and_retry` | Ресурс заблокирован |
| `error.423.verification_locked` | 423 | — | `wait_and_retry` | Слишком много неудачных попыток — подтверждение заблокировано |
| `error.429.rate_limit` | 429 | `retry_after_display`, `retry_after`, `retry_after_minutes` | `wait_and_retry` | Слишком много попыток. Повторите попытку через {retry_after_display} ({retry_after} с, около {retry_after_minutes} мин). |
| `error.429.too_many_requests` | 429 | — | `wait_and_retry` | Слишком много запросов. Пожалуйста, повторите попытку позже. |
| `error.500.internal` | 500 | — | `contact_support` | Что-то пошло не так |
| `error.503.mandate_unavailable` | 503 | — | `retry` | Не удалось проверить доступ к рабочему пространству |
| `error.503.posts_assignee_unverifiable` | 503 | — | `wait_and_retry` | Сейчас нельзя проверить исполнителя, попробуйте чуть позже |
| `error.503.posts_assignees_unavailable` | 503 | — | `contact_support` | Список тех, кого можно назначить, здесь недоступен |
| `error.503.posts_audience_unavailable` | 503 | — | `wait_and_retry` | Сейчас нельзя проверить получателей, попробуйте чуть позже |
| `error.503.posts_discussion_unavailable` | 503 | — | `wait_and_retry` | Обсуждение временно недоступно, попробуйте чуть позже |
| `error.503.posts_image_unavailable` | 503 | — | `wait_and_retry` | Сейчас нельзя проверить файлы, попробуйте чуть позже |
