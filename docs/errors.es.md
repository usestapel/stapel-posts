# Errors — Español

`83` error keys. Canonical texts live in the code (`register_service_errors`); localized texts in `translations/errors.es.json`.

| Código | Estado | Parámetros | Acción | Texto |
|---|---|---|---|---|
| `error.400.bad_request` | 400 | — | `fix_input` | Solicitud incorrecta |
| `error.400.captcha_invalid` | 400 | — | `retry` | La verificación del captcha ha fallado. Inténtalo de nuevo. |
| `error.400.captcha_required` | 400 | — | `retry` | Se requiere el token del captcha. |
| `error.400.expected_account_invalid` | 400 | — | `bug` | La cuenta esperada no es un identificador de cuenta válido |
| `error.400.expected_list` | 400 | — | `fix_input` | Se esperaba una lista de elementos |
| `error.400.field.blank` | 400 | `field` | `fix_input` | {field} no puede estar vacío |
| `error.400.field.does_not_exist` | 400 | `field` | `fix_input` | {field} no existe |
| `error.400.field.invalid` | 400 | `field` | `fix_input` | {field} no es válido |
| `error.400.field.invalid_choice` | 400 | `field` | `fix_input` | {field} no es una opción válida |
| `error.400.field.max_length` | 400 | `field`, `max_length` | `fix_input` | {field} debe tener como máximo {max_length} caracteres |
| `error.400.field.max_value` | 400 | `field`, `max_value` | `fix_input` | {field} debe ser como máximo {max_value} |
| `error.400.field.min_length` | 400 | `field`, `min_length` | `fix_input` | {field} debe tener al menos {min_length} caracteres |
| `error.400.field.min_value` | 400 | `field`, `min_value` | `fix_input` | {field} debe ser como mínimo {min_value} |
| `error.400.field.null` | 400 | `field` | `fix_input` | {field} no puede ser nulo |
| `error.400.field.required` | 400 | `field` | `fix_input` | {field} es obligatorio |
| `error.400.field.unique` | 400 | `field` | `fix_input` | {field} debe ser único |
| `error.400.invalid_ad_id` | 400 | — | `fix_input` | ID de anuncio no válido |
| `error.400.posts_assignee_invalid` | 400 | — | `fix_input` | Esta persona no se puede asignar aquí |
| `error.400.posts_audience_invalid` | 400 | `keys` | `fix_input` | Destinatarios desconocidos: {keys} |
| `error.400.posts_audience_not_allowed` | 400 | — | `fix_input` | Este tipo de publicación no se puede dirigir a un grupo |
| `error.400.posts_body_too_long` | 400 | `max` | `fix_input` | El texto supera los {max} caracteres |
| `error.400.posts_category_required` | 400 | — | `fix_input` | Elige una categoría |
| `error.400.posts_category_unknown` | 400 | `category` | `fix_input` | Categoría desconocida {category} |
| `error.400.posts_cover_not_an_image` | 400 | — | `fix_input` | La portada debe ser una de las imágenes de la publicación |
| `error.400.posts_empty_post` | 400 | — | `fix_input` | Una publicación necesita un título, un texto o al menos una imagen |
| `error.400.posts_expires_in_past` | 400 | — | `fix_input` | La fecha de vigencia debe estar en el futuro |
| `error.400.posts_extra_not_allowed` | 400 | — | `fix_input` | Este tipo de publicación no admite datos adicionales |
| `error.400.posts_extra_required` | 400 | — | `fix_input` | Este tipo de publicación necesita datos adicionales |
| `error.400.posts_extra_too_large` | 400 | `max` | `fix_input` | Los datos adicionales superan los {max} bytes |
| `error.400.posts_image_ref_invalid` | 400 | — | `fix_input` | Esta imagen no es una referencia de subida válida |
| `error.400.posts_no_lifecycle` | 400 | — | `fix_input` | Este tipo de publicación no tiene un estado que cambiar |
| `error.400.posts_note_required` | 400 | — | `fix_input` | Indica el motivo del cambio |
| `error.400.posts_reach_invalid` | 400 | — | `fix_input` | Elige quién lee la publicación: todo el espacio o solo quienes la gestionan |
| `error.400.posts_reach_not_allowed` | 400 | — | `fix_input` | En este tipo de publicación no se elige quién la lee |
| `error.400.posts_status_not_allowed` | 400 | `status` | `fix_input` | Una publicación de este tipo no se puede guardar como {status} |
| `error.400.posts_title_not_allowed` | 400 | — | `fix_input` | Este tipo de publicación no lleva título |
| `error.400.posts_title_required` | 400 | — | `fix_input` | Este tipo de publicación necesita un título |
| `error.400.posts_too_many_images` | 400 | `max` | `fix_input` | Una publicación admite como máximo {max} imágenes |
| `error.400.posts_unknown_kind` | 400 | — | `fix_input` | Tipo de publicación desconocido |
| `error.400.too_many_ids` | 400 | `requested`, `limit` | `fix_input` | Demasiados identificadores: {requested} solicitados, como máximo {limit} por solicitud por lotes |
| `error.400.validation_error` | 400 | — | `fix_input` | Error de validación |
| `error.400.verification_failed` | 400 | — | `verify` | La verificación ha fallado |
| `error.400.verification_invalid_factor` | 400 | — | `verify` | Este factor de verificación no está disponible |
| `error.401.unauthorized` | 401 | — | `reauthenticate` | Se requiere autenticación |
| `error.402.payment_required` | 402 | — | `retry` | Se requiere pago |
| `error.403.delegation_scope` | 403 | — | `bug` | El acceso delegado no cubre esta solicitud |
| `error.403.forbidden` | 403 | — | `retry` | No tienes permiso para realizar esta acción |
| `error.403.network_blocked` | 403 | — | `contact_support` | No se permiten solicitudes desde esta red. |
| `error.403.posts_forbidden` | 403 | — | `retry` | No puedes hacer esto aquí |
| `error.403.posts_image_not_owned` | 403 | — | `retry` | Adjunta archivos que hayas subido tú |
| `error.403.posts_write_requires_account` | 403 | — | `reauthenticate` | Inicia sesión para publicar |
| `error.403.verification_enrollment_required` | 403 | — | `verify` | Es necesario registrar un factor de verificación. |
| `error.403.verification_required` | 403 | — | `verify` | Se requiere verificación adicional |
| `error.404.ad_not_found` | 404 | — | `retry` | Anuncio no encontrado |
| `error.404.not_found` | 404 | — | `retry` | Recurso solicitado no encontrado |
| `error.404.posts_post_not_found` | 404 | — | `retry` | Publicación no encontrada |
| `error.404.verification_challenge_not_found` | 404 | — | `verify` | Desafío de verificación no encontrado o caducado |
| `error.405.method_not_allowed` | 405 | — | `retry` | Método no permitido |
| `error.406.not_acceptable` | 406 | — | `retry` | No aceptable |
| `error.408.request_timeout` | 408 | — | `retry` | Tiempo de espera de la solicitud agotado |
| `error.409.account_mismatch` | 409 | — | `reauthenticate` | Esta solicitud se hizo para una cuenta que no tiene la sesión iniciada aquí |
| `error.409.conflict` | 409 | — | `fix_input` | El recurso ya existe |
| `error.409.posts_client_key_reused` | 409 | — | `fix_input` | Esta clave de solicitud ya se usó en otro lugar; envía una nueva |
| `error.409.posts_not_assignable` | 409 | — | `fix_input` | Solo se puede asignar una publicación ya publicada |
| `error.409.posts_not_editable` | 409 | — | `fix_input` | Esta publicación ya no se puede editar |
| `error.409.posts_state_conflict` | 409 | `state` | `retry` | El estado ha cambiado entretanto; ahora es {state} |
| `error.409.posts_status_move_not_allowed` | 409 | `from_status`, `to_status` | `fix_input` | La publicación no puede pasar de {from_status} a {to_status} |
| `error.409.posts_transition_not_allowed` | 409 | `from_state`, `to_state` | `fix_input` | El estado no puede pasar de {from_state} a {to_state} |
| `error.410.gone` | 410 | — | `retry` | El recurso se ha eliminado permanentemente |
| `error.413.payload_too_large` | 413 | — | `retry` | El cuerpo de la solicitud es demasiado grande |
| `error.415.unsupported_media_type` | 415 | — | `retry` | Tipo de contenido no compatible |
| `error.422.unprocessable_entity` | 422 | — | `wait_and_retry` | Entidad no procesable |
| `error.423.locked` | 423 | — | `wait_and_retry` | El recurso está bloqueado |
| `error.423.verification_locked` | 423 | — | `wait_and_retry` | Demasiados intentos fallidos — verificación bloqueada |
| `error.429.rate_limit` | 429 | `retry_after_display`, `retry_after`, `retry_after_minutes` | `wait_and_retry` | Demasiados intentos. Inténtalo de nuevo en {retry_after_display} ({retry_after} s, unos {retry_after_minutes} min). |
| `error.429.too_many_requests` | 429 | — | `wait_and_retry` | Demasiadas solicitudes. Inténtalo de nuevo más tarde. |
| `error.500.internal` | 500 | — | `contact_support` | Algo salió mal |
| `error.503.mandate_unavailable` | 503 | — | `retry` | No se puede verificar el mandato del espacio de trabajo |
| `error.503.posts_assignee_unverifiable` | 503 | — | `wait_and_retry` | Ahora no se puede comprobar el responsable; inténtalo en breve |
| `error.503.posts_assignees_unavailable` | 503 | — | `contact_support` | La lista de personas asignables no está disponible aquí |
| `error.503.posts_audience_unavailable` | 503 | — | `wait_and_retry` | Ahora no se pueden comprobar los destinatarios; inténtalo en breve |
| `error.503.posts_discussion_unavailable` | 503 | — | `wait_and_retry` | El debate no está disponible por el momento; inténtalo de nuevo en breve |
| `error.503.posts_image_unavailable` | 503 | — | `wait_and_retry` | Ahora no se pueden comprobar los archivos; inténtalo en breve |
