# CONFIG.MD — stapel-posts

Config registry for **stapel-posts**. One row per configuration key the
module reads, its **source** (`env` = the process environment / the
`STAPEL_POSTS` settings dict), what it is for, whether it is required, and
its default.

Every key is read through `posts_settings` (`stapel_posts.conf`, namespace
`STAPEL_POSTS`). Resolution order per key: `settings.STAPEL_POSTS` dict → a
flat Django setting of the same name → environment variable → the default
below. `WRITE_REQUIRES_ACCOUNT` is a CTO-facing config axis.

## stapel-posts

| Key | Source | Purpose | Required | Default |
|-----|--------|---------|----------|---------|
| KINDS | settings | open registry of post kinds merged over the built-in `post`; malformed is E001. | no | {} |
| LIFECYCLES | settings | lifecycle state machines named by kinds; inconsistent is E002. | no | {} |
| SCOPE_PROVIDER | settings | dotted path to the ScopeProvider (scope, read, capabilities); not a provider is E004, the shipped one with workspaces is E005. | no | stapel_posts.scope.DefaultScopeProvider |
| WRITE_REQUIRES_ACCOUNT | env | axis: a guest session is refused on every write with `error.403.posts_write_requires_account`. | no | true |
| MAX_IMAGES | env | images per post (0..100, E003). | no | 10 |
| MAX_BODY_LENGTH | env | body ceiling in characters (1..20000, E003). | no | 10000 |
| DISCUSSION_FUNCTION | env | comm Function that gets-or-creates the room about a post; "" turns discussions off; unreachable is W001. | no | chat.open_subject_room |
| DISCUSSION_SUBJECT_TYPE | env | the chat subject type the host registered for posts. | no | post |
| CARDS_FUNCTION | env | comm Function for author cards, batched per page; "" disables. | no | profiles.public_cards |
| MEDIA_FUNCTION | env | comm Function for image metadata; "" disables. | no | cdn.describe_many |
| NOTIFY | env | best-effort state-change notifications to the author. | no | true |
| POST_URL_TEMPLATE | env | `{post_id}` template for notification and moderation links; empty = none. | no | "" |
| AUDIENCE_RESOLVER | env | comm Function {scope_key, user_id} -> {keys}: the audience keys a user belongs to; one call per request; empty = nobody belongs to a key. | no | "" |
| AUDIENCE_RECIPIENTS | env | comm Function {scope_key, keys, count_only} -> {count, unknown_keys, user_ids?}: validation, preview, important announcements; required by audience kinds (E006). | no | "" |
| DUE_HOURS_FUNCTION | env | comm Function {scope_key, kind, lifecycle, due_hours} -> {due_hours}: per-scope due time; failure falls back to the lifecycle's. | no | "" |
| MODERATION_TARGET_TYPE | env | stapel-moderation target type registered for posts when installed and undeclared; "" registers nothing. | no | posts_post |
| EXTRA_MAX_BYTES | env | ceiling of a create request's opaque `extra` object (compact JSON bytes); larger is `error.400.posts_extra_too_large`. | no | 16384 |
