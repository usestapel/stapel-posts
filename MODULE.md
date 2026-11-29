# stapel-posts — MODULE.md

> Agent-facing map of this module: what it provides, where to extend it
> without forking, and what not to do. Kept in the same change as any edit
> to a seam. See also README.md and CHANGELOG.md.

## What this module provides

- **Posts** (`Post`): in a `scope_key`, of a `kind`; optional `title` (≤ 200),
  `body` (≤ `MAX_BODY_LENGTH`), ordered `images` (opaque CDN refs, may be
  empty), optional `cover` (one of the images), status
  `published | blocked | deleted`.
- **Kinds** (`kinds.py`): what a post IS, as data — who writes it, title
  policy, who reads it, edit policy, discussion, lifecycle.
- **Lifecycles**: `state` moves only through `services.posts.transition`;
  every move writes an append-only `PostStateChange` and emits
  `posts.post.state_changed`. `overdue` is derived (`due_at` past, state not
  terminal), never a state.
- Reads and writes under `/posts/api/v1/`: `posts/` (list with `kind`,
  `state`, `mine`, `overdue` filters; create), `posts/<id>/` (read, edit,
  delete), `posts/<id>/transition/`, `posts/<id>/history/`,
  `posts/<id>/discussion/`.
- Facts `posts.*`, Functions `posts.subject_cards`, `posts.moderation_content`,
  the moderation takedown consumer (target type `posts_post`), GDPR owner
  `posts`.

## Extension points (fork-free)

### Settings — `STAPEL_POSTS` namespace (`conf.py`, registry in CONFIG.MD)

| Key | Default | What it customizes |
|---|---|---|
| `KINDS` | `{}` | MERGE over the built-in `post`; `None` removes; a policy is completed key by key from `post`. |
| `LIFECYCLES` | `{}` | REPLACE. `{name: {initial, states, transitions, transition_capability, due_hours?}}`. |
| `SCOPE_PROVIDER` | `stapel_posts.scope.DefaultScopeProvider` | REPLACE. Dotted path. |
| `WRITE_REQUIRES_ACCOUNT` | `True` | Axis. Guest writes → `error.403.posts_write_requires_account`. |
| `MAX_IMAGES` / `MAX_BODY_LENGTH` | `10` / `10000` | Bounds (E003). |
| `DISCUSSION_FUNCTION` / `DISCUSSION_SUBJECT_TYPE` | `chat.open_subject_room` / `post` | The room seam; `""` turns discussions off. |
| `CARDS_FUNCTION` / `MEDIA_FUNCTION` | `profiles.public_cards` / `cdn.describe_many` | `""` disables (degraded rendering). |
| `NOTIFY` / `POST_URL_TEMPLATE` | `True` / `""` | State-change notifications; `{post_id}` link. |

### A kind policy

| Key | Values | Meaning |
|---|---|---|
| `write_capability` | `""` or a capability | `""`: any scope reader writes; else the provider must grant it. |
| `moderate_capability` | `""` or a capability | Edits and deletes others' posts; sees blocked ones. `""`: nobody. |
| `title` | `required` / `optional` / `none` | Title rule (400 on violation). |
| `lifecycle` | `""` or a `LIFECYCLES` name | A post starts in `initial`, `due_at` from `due_hours`. |
| `read` | `scope` / `author` | `author`: the author plus holders of the transition or moderate capability. |
| `author_edits` | `always` / `initial` / `never` | `initial`: only while in the lifecycle's initial state. |
| `discussion` | bool | Whether `posts/<id>/discussion/` opens a room. |
| `notify_state_change` | notification type or `""` | Sent to the author when someone else moves the post. |

A lifecycle with an empty `transition_capability`, a terminal state with
outgoing transitions or an unknown state is system check **E002**. Changing
statuses is a settings edit; rows already in a removed state need a data
migration — checks cannot see rows.

### The scope seam (`scope.py`)

`resolve(request) -> scope_key`, `can_read(request, scope_key)`,
`has_capability(request, scope_key, capability)`. False is "no"; raise
`MandateUnavailable` (503) for "could not find out". Answers are remembered
per request (`services.access`). The shipped provider is single-scope
(`""`) and grants capabilities to whoever holds a mandate: E005 when
workspaces is installed, W002 when standalone.

### Discussion (`services/discussion.py`)

`POST posts/<id>/discussion/` checks the post is visible, published and its
kind allows discussion, then calls `DISCUSSION_FUNCTION`
`{scope_key, subject_type, subject_key: post id, title, creator_id}` →
`{conversation_id, created}`. One room per (scope, post) — nothing is stored
here. The host registers the subject type in its chat:
`STAPEL_CHAT["SUBJECT_TYPES"]["post"] = {"card_function": "posts.subject_cards"}`.
Unreachable or failing → 503 `posts_discussion_unavailable` (W001 at boot).

### Moderation

Target type **`posts_post`** (`post` is stapel-feed's), content function
`posts.moderation_content`; the host registers the target with
stapel-moderation. `moderation.completed`: `rejected` → `blocked`,
`approved` on a blocked row → `published`.

### Presenters (`presenters.py`)

`STAPEL_SWAP["STAPEL_POSTS_POST_PRESENTER"]`,
`["STAPEL_POSTS_STATE_CHANGE_PRESENTER"]`. A page is presented with one cards
call and one media call. A post carries `editable`, `deletable`,
`discussable` and `transitions` (the states THIS viewer may move it to).

## Comm surface

| Kind | Name | Payload | Schema |
|---|---|---|---|
| Action (emits) | `posts.post.created` | `{post_id, scope_key, kind, author_id, state}` | `schemas/emits/` |
| Action (emits) | `posts.post.deleted` | `{post_id, scope_key, kind, author_id, actor_id}` | `schemas/emits/` |
| Action (emits) | `posts.post.state_changed` | `{post_id, scope_key, kind, author_id, from_state, to_state, actor_id, change_id}` | `schemas/emits/` |
| Action (consumes) | `user.merged` | posts and history moves follow the account | `schemas/consumes/` |
| Action (consumes) | `moderation.completed` | target type `posts_post` | `schemas/consumes/` |
| Action (consumes) | `user.deleted`, `gdpr.erasure.requested` | via `register_gdpr_owner("posts", ["account"], …)` | core |
| Function (provides) | `posts.subject_cards` | `{keys}` → `{cards: {key: {id, gone, kind, title, body_preview, cover, author_id, state}}}` | `schemas/functions/` |
| Function (provides) | `posts.moderation_content` | `{post_id}` / `{target_key}` → `{author_id, title, text, media, kind, scope_key, created_at, url}` | `schemas/functions/` |
| Function (calls) | `chat.open_subject_room`, `profiles.public_cards`, `cdn.describe_many` | settings above | owners' schemas |
| Notification | `posts.state_changed` (per kind) | `post_id, title, from_state, to_state, to_label, note, post_url` | notifications registry |

## Contract emission

`make contract` emits `docs/{schema,schema.v2,flows,errors,capabilities}.json`,
`docs/llms.txt` and README.md (from `docs/readme.md`), on Python 3.12.
Enum names are pinned in `_codegen_settings.enum_name_overrides()`. Error
translations: `STAPEL_REGEN_ERROR_I18N=1 pytest tests/test_error_i18n.py::test_regen`.

## Anti-patterns

- **Never import a sibling module** (`stapel_chat`, `stapel_profiles`,
  `stapel_cdn`, `stapel_moderation`); `tests/test_architecture.py` greps the package.
- **Never store a conversation id on a post** — ask the room Function again.
- **Never set `state` directly**; go through `transition`, which writes the
  history row and the event in one transaction.
- **Never edit or delete a `PostStateChange`**; erasure blanks the actor only.
- **Never put a body on the bus**; events carry identity and state only.
