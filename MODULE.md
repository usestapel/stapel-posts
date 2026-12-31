# stapel-posts — MODULE.md

> Agent-facing map of this module: what it provides, where to extend it
> without forking, and what not to do. Kept in the same change as any edit
> to a seam. See also README.md and CHANGELOG.md.

## What this module provides

- **Posts** (`Post`): in a `scope_key`, of a `kind`; optional `title` (≤ 200),
  `body` (≤ `MAX_BODY_LENGTH`), ordered `images` (opaque CDN refs, may be
  empty), optional `cover` (one of the images), `category` (the kind's
  vocabulary), `audience` (opaque host keys, indexed in `PostAudience`;
  empty = whole scope), `expires_at`, `important`, `scope_seq` (per scope and
  kind, from `PostCounter`), `assignee_id`, `client_key`, `reach` (who reads
  it, for a `read: "post"` kind; see "Per-post reach").
- **Media claims** (since 0.3.0): `images` is a `CdnRefListField`, `cover` a
  `CdnRefField` (stapel-core). The post claims its refs by construction under
  the frozen key `posts/post/<id>` (`Post.cdn_claim`): every `save()`, delete
  (instance, queryset, cascade) and `bulk_create` publishes the diff. A post
  claims while its status is anything but `deleted` — draft, pending, blocked
  and unpublished posts keep their photos; deleting (and GDPR erasure) releases
  them. Without a CDN module installed the claim is a no-op. Never write
  `images` / `cover` / `status` with `QuerySet.update()` or `bulk_update()`
  (core raises `UntrackedCdnRefWrite`); use `stapel_core.django.cdn.claims.update`.
- **Publication status** `draft | pending_moderation | published |
  unpublished` (+ `blocked` by moderation, `deleted` soft), `published_at`
  = first publication. Moves only through `services.publication` (table
  `MOVES`), each a `PostStateChange` row with `axis="status"`.
- **Kinds** (`kinds.py`): what a post IS, as data — who writes and publishes
  it, drafts/premoderation, title and category policy, audience, who reads
  it, edit policy, discussion, lifecycle, notification types.
- **Lifecycles**: `state` moves only through `services.posts.transition`;
  every move writes an append-only `PostStateChange` (`axis="state"`) and
  emits `posts.post.state_changed`. Per-transition actor (`capability:<name>`
  or `author`) and note policy. `overdue` is derived (`due_at` past, state
  neither finished nor `stops_due`), never a state. Assignment with an
  append-only `PostAssignment` history; `assign_moves` moves a post when it
  is assigned.
- Reads and writes under `/posts/api/v1/`: `posts/` (list, create),
  `posts/kinds/`, `posts/audience/`, `posts/<id>/` (read, edit, delete),
  `posts/<id>/transition/`, `posts/<id>/publication/`, `posts/<id>/reach/`,
  `posts/<id>/assign/`, `posts/<id>/assignees/`, `posts/<id>/assignments/`,
  `posts/<id>/history/`,
  `posts/<id>/discussion/`.
- Facts `posts.*`, Functions `posts.subject_cards`, `posts.moderation_content`,
  the moderation target registration and takedown consumer (target type
  `posts_post`), GDPR owner `posts`.

## Extension points (fork-free)

### Settings — `STAPEL_POSTS` namespace (`conf.py`, registry in CONFIG.MD)

| Key | Default | What it customizes |
|---|---|---|
| `KINDS` | `{}` | MERGE over the built-in `post`; `None` removes; a policy is completed key by key from `post`. |
| `LIFECYCLES` | `{}` | REPLACE. `{name: {initial, states, transitions, transition_capability?, due_hours?, assign_capability?, assignee_capability?}}`. |
| `AUDIENCE_RESOLVER` | `""` | comm Function `{scope_key, user_id}` → `{keys}`; one call per request, lists filter in SQL. `""`: nobody belongs to a key. |
| `AUDIENCE_RECIPIENTS` | `""` | comm Function `{scope_key, keys, count_only}` → `{count, unknown_keys, user_ids?}`; validation, preview, important announcements. Required by `audience: True` kinds (E006). |
| `DUE_HOURS_FUNCTION` | `""` | comm Function `{scope_key, kind, lifecycle, due_hours}` → `{due_hours}`; per-scope due time, failure falls back to the lifecycle's. |
| `MODERATION_TARGET_TYPE` | `posts_post` | Registered with stapel-moderation when installed and undeclared; `""` registers nothing. |
| `SCOPE_PROVIDER` | `stapel_posts.scope.DefaultScopeProvider` | REPLACE. Dotted path. |
| `WRITE_REQUIRES_ACCOUNT` | `True` | Axis. Guest writes → `error.403.posts_write_requires_account`. |
| `MAX_IMAGES` / `MAX_BODY_LENGTH` | `10` / `10000` | Bounds (E003). |
| `EXTRA_MAX_BYTES` | `16384` | Ceiling of a create's `extra` (compact JSON). |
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
| `read` | `scope` / `author` / `post` | `author`: the author plus the processing side (holders of a transition, assign, assignee, publish or moderate capability of the kind). `post`: each post's own `reach` (see "Per-post reach"). |
| `reach_default` | `scope` / `author` (default `author`) | `read: "post"` only: the reach of a post whose create sends none. |
| `reach_change` | `never` (default) / `author` / `capability:<name>` / a list of the last two | `read: "post"` only: who changes a post's reach after creation (`POST posts/<id>/reach/`). A capability must be one of the kind's processing side (E001); narrowing to `author` is for the author and the processing side only. |
| `author_edits` | `always` / `initial` / `never` | `initial`: only while in the lifecycle's initial state. In a `premoderation` kind an author without the publish right never edits a live post. |
| `discussion` | bool | Whether `posts/<id>/discussion/` opens a room. |
| `notify_state_change` | notification type or `""` | Sent to the author when someone else moves the post (state or status). |
| `drafts` | bool | A writer may keep a draft (`status: draft` on create). |
| `publish_capability` | `""` or a capability | Publishes, approves, returns, unpublishes anyone's post. `""`: a writer publishes their own. |
| `premoderation` | bool | A writer without `publish_capability` submits to `pending_moderation` (needs a `publish_capability`, E001). |
| `categories` / `category_required` | `{key: {label}}` or `[key]` / bool | Vocabulary `Post.category` is validated against; filter `category=`. |
| `audience` | bool | Posts of this kind may carry audience keys. |
| `notify_important` | notification type or `""` | Sent to `AUDIENCE_RECIPIENTS` on the FIRST publication of an important post whose effective reach is `scope` (dedup key per post and user); an `author` post announces to nobody, then or when opened later. |
| `notify_assigned` | notification type or `""` | Sent to a new assignee. |
| `author_unpublish` / `author_delete` | `always` / `initial` / `never` | Whether an author who is not a publisher (moderator for delete) may unpublish / delete their own post; `initial`: only while in the lifecycle's initial state. Offered `statuses` / `deletable` follow. A lifecycle kind that leaves either at the default `always` is system check W005 (the default for lifecycle kinds becomes `initial` in 0.3.0). |
| `extra` | `none` / `optional` / `required` | The create request's opaque `extra` object; not `none` needs a `create_hook` (E001). |
| `create_hook` | dotted path or callable | `hook(*, post, kind, extra, request)` inside the create transaction after the row exists; `hooks.HookRefused(error_key, status=, params=)` (a `PostsError`: `key` = `error_key`, non-4xx status → 400) answers the host's key; any exception rolls the create back. Not run on a `client_key` replay. E007 when it does not import. |
| `extra_reader` | dotted path or callable | `reader(*, posts, request) -> {post_id: dict}`, one call per kind per page → `PostResponse.extra` (a failure degrades to null). Every viewer of the post receives it: the reader filters by `request` itself. |

### Publication moves (`services/publication.py`, `MOVES`)

| From → to | Who |
|---|---|
| draft → pending_moderation | author (kind has `premoderation`) |
| draft → published, published → unpublished, unpublished → published | `own`: the author if they may publish their own, or a publisher |
| pending_moderation → published / unpublished (reject) | publisher |
| pending_moderation → draft (return / withdraw) | author or publisher (needs `drafts`) |

Leaving draft checks completeness (title, category, non-empty) and
re-validates the audience. A move to the current status is a no-op.

### A lifecycle rule

`transitions: {from: [rule, ...]}`; a rule is `"to"` (actor
`capability:<transition_capability>`), `["to", "author"]`, or
`{"to", "actor", "note": "optional"|"required"}`. A state may be `terminal`
(no outgoing rules), `finished` (the work is over but it may be left again,
a reopen: never overdue, ranked "closed", `finished=true` in lists) or
`stops_due` (waiting on the author: never overdue, ranked "paused"). A
terminal state is finished too; `State.finished` says either.
`assign_moves: {"<from>": "<to>"}`: assigning someone (not unassigning) to a
post in `<from>` also moves it to `<to>` in the assignment's transaction and
lock — one `PostStateChange` by the assigner, no note, `posts.post.state_changed`
with `via: "assign"` and the assignment id, the `notify_state_change` notice
as for a transition; the assign capability is the whole mandate (no
transition rule is asked, and no note rule is applied: the move carries no
note). E002 rejects an entry whose states do not exist, whose `<from>` is
finished or terminal (an assignment never reopens work), that is not a
declared transition `<from> -> <to>`, whose every rule there requires a note,
or that chains (`{a: b, b: c}`: every reassignment in `b` would advance the
post again); `Lifecycle.assign_move` also refuses the first two at runtime.
`transition` takes an optional `from_state`: a mismatch is 409
`posts_state_conflict`; asking for the current state is a no-op.

### Lists

Default = the reader's feed: `status=published`, not expired. Filters
`kind`, `status`, `state`, `state__in`, `terminal`, `finished`, `category`, `mine`,
`overdue`, `assignee` (`me` | `none` | id), `expired` (`false` | `true` |
`any`), `q` (title/text, a number matches `scope_seq`). `ordering`:
`newest` (id anchors) | `published` | `updated` | `important` |
`attention` — 0 overdue, 1 waiting for pickup (initial state or nobody
assigned), 2 other open, 3 paused (`stops_due`), 4 finished; open rows by
`due_at` ascending, terminal ones by `state_changed_at` descending.
Non-`newest` orderings page by position (the anchor is a row count).
Visibility per status: published by the read policy (the post's reach for a
`read: "post"` kind) and the audience (author, publishers and moderators
bypass the audience); draft / pending /
unpublished by the author and publishers; blocked by the author and
moderators.

A lifecycle with an empty `transition_capability`, a terminal state with
outgoing transitions or an unknown state is system check **E002**. Changing
statuses is a settings edit; rows already in a removed state need a data
migration — checks cannot see rows.

### The scope seam (`scope.py`)

`resolve(request) -> scope_key`, `can_read(request, scope_key)`,
`has_capability(request, scope_key, capability)`, and optionally
`member_holds(scope_key, user_id, capability)` (is an assignee eligible?
without it assignment answers 503 and W003 warns) and
`members_holding(scope_key, capability, limit) -> [user_id]` (who may be
assigned, for `GET posts/<id>/assignees/`; every id must pass
`member_holds` and belong to that scope only; without it the picker answers
503 `posts_assignees_unavailable` and W004 warns). The shipped provider
lists active accounts its `member_holds` admits, by primary key. False is "no"; raise
`MandateUnavailable` (503) for "could not find out". Answers are remembered
per request (`services.access`). The shipped provider is single-scope
(`""`) and grants capabilities to whoever holds a mandate: E005 when
workspaces is installed, W002 when standalone.

### Assignment (`services/assignment.py`)

`POST posts/<id>/assign/` and `GET posts/<id>/assignees/?limit=` (default
50, max 200; `{items: [AuthorCard], has_more}`) share one guard: a lifecycle
(400 `posts_no_lifecycle`), the `assign_capability` (403), a visible post
(404) that is published (409 `posts_not_assignable`). Candidates are the
holders of `assignee_capability` in the post's scope.

### Discussion (`services/discussion.py`)

`POST posts/<id>/discussion/` checks the post is visible, published and its
kind allows discussion, then calls `DISCUSSION_FUNCTION`
`{scope_key, subject_type, subject_key: post id, title, creator_id}` →
`{conversation_id, created}`. One room per (scope, post) — nothing is stored
here. The host registers the subject type in its chat:
`STAPEL_CHAT["SUBJECT_TYPES"]["post"] = {"card_function": "posts.subject_cards"}`.
Unreachable or failing → 503 `posts_discussion_unavailable` (W001 at boot).

`posts.subject_cards` payload `{keys, scope_key?, viewer_id?}` (the two
fields optional, additive since 0.2.3). Each narrows the answer only when
SENT: with `scope_key` a post of another scope is `gone` (a multi-scope
caller calls once per scope); with `viewer_id` a post that user may not
read (`can_see`: scope membership, read policy, status, audience; an
unknown or inactive account reads nothing) is `gone`. Without `viewer_id`
there is no reader to ask, so the answer fails closed: only a post every
member of its scope may read keeps its card — effective reach `scope` AND
no audience. A post whose effective reach is `author` (a `read: "author"`
kind, or a private or unstamped post of a `read: "post"` kind) and an
addressed post (audience) are `gone`. Without `scope_key` any scope is
answered — send both fields. In stapel-chat (>= 0.15.2) that is
`card_scoped: True` on the subject type; a type without it gets private and
addressed posts as `gone` cards, also for their author, the audience and
the processing side. The viewer check uses one `request_for(user)` per call (the
provider is asked once per scope and capability); a check that cannot
find out (`MandateUnavailable`, audience resolver 503) raises, failing the
whole call (chat shows it as a failed card, never as `gone`).
Caller side: card providers of other subject types may refuse unknown
fields (`additionalProperties: false`), so the chat sends `scope_key` /
`viewer_id` only for subject types that opt in, and only once posts
>= 0.2.3 is deployed (older posts reject the fields at the bus).

### Per-post reach (`read: "post"`)

A kind with `read: "post"` lets each post be read either by the whole scope
(`reach: "scope"`, narrowed by the audience as for any post) or by its author
and the processing side only (`reach: "author"`). The author chooses on
create (`reach` in the body; absent → the kind's `reach_default`), and
whoever the kind's `reach_change` names changes it later with
`POST posts/<id>/reach/ {"reach": ...}` (`services.posts.set_reach`): one
`PostStateChange` on the `reach` axis (read by every reader of the post,
like lifecycle moves; `from_state` is the effective reach before) and one
`posts.post.reach_changed` per real change. Asking for the current
EFFECTIVE reach is a no-op: an unstamped row asked for `author` is stamped
with no history row and no event, since nobody's access changes. Errors:
400 `posts_reach_invalid` (not `scope`/`author`), 400
`posts_reach_not_allowed` (the kind is not `read: "post"`), 403 (no
`reach_change` rule admits the caller, or the change would lock the caller
out), 404 (not visible, deleted). The processing side is who moves,
assigns, may be assigned, moderates or publishes posts of the kind
(`access.is_processing_side`); it reads every reach.

**Nobody locks themselves out.** `access.may_change_reach(request, post,
kind, to)` admits a change to `author` only for the author or the
processing side, so a `reach_change` capability holder off the processing
side could open a post but never narrow it (the change would commit and
answer 404, with no way back). E001 refuses such a kind at boot: every
`capability:<name>` in a `read: "post"` kind's `reach_change` must be one
of its processing-side capabilities (moderate, publish, a lifecycle
transition, assign or assignee capability).

**Narrowing is the host's to enforce outside posts.** `reach_changed` to
`author` removes the scope's access to the post here at once, but rooms,
sockets and caches the host opened earlier keep theirs: on that event the
host evicts every non-reader from the post's discussion room and live
channels, computing who stays with `readers_among(post, members)`.

**Opening does not announce.** An important post published as `author` is
announced to nobody (its audience could not open it); opening it to `scope`
later sends no `notify_important` either — an announcement is a fact of the
first publication only, and a late one would arrive out of context. A host
that wants one reacts to `posts.post.reach_changed` (`to_reach: "scope"`)
and addresses `readers_among`.

**Fail-closed.** `access.effective_reach(post, kind)` is the one rule: the
kind's policy, or for a `read: "post"` kind the stored value; anything but
`scope` or `author` — an unstamped `""` included — reads as `author`. The
column is not read for `scope` / `author` kinds (a stamped value opens or
closes nothing there). A kind switched to `read: "post"` leaves its existing
rows private until the host stamps `reach` on them (a data migration of the
host's own: `Post.objects.filter(kind=..., reach="").update(reach="scope")`
writes no history and emits nothing).

On the wire: `PostResponse.reach` (always the effective `scope` | `author`)
and `reach_editable` (THIS caller may switch it to the other value now,
what `set_reach` admits); `KindResponse.read`, `reach_default` and
`author_changes_reach`. `posts.post.created`, `published`, `status_changed`
and `state_changed` carry the effective `reach` at the fact. A subscriber
that fans any `posts.*` fact out to people (notices, feeds, digests, search
indexes shared by the scope) filters the recipients through
`readers_among` at send time — `reach: "author"` on the fact means the
scope may not read the post, and the audience narrows a `scope` post too.

| Path | Guarded by |
|---|---|
| `GET posts/<id>/`, the answer of every write view, `history/`, `assignments/`, `assignees/`, `discussion/` | `services.posts.get_visible` → `access.can_see` |
| `PATCH` / `DELETE posts/<id>/`, `transition/`, `publication/`, `assign/`, `reach/` | `services.posts._locked` → `access.can_see` |
| `GET posts/` (every filter, ordering, `q` search, count) | `services.posts.listing` → `_visible_q` (the SQL twin of `can_see`; a test holds them equal row for row) |
| `posts.subject_cards` | `functions._card_visible` → `access.can_see` with `viewer_id`; without it effective reach `scope` and no audience (fail-closed) |
| `access.readers_among` (hosts' delayed notices) | `access.can_see` |
| `notify_important` on first publication | `events.announce_important`: reach `author` announces to nobody |
| `notify_state_change`, `notify_assigned` | sent to the author / the new assignee only, both readers |

`tests/test_reach.py::test_every_route_hides_a_private_post` walks every
mounted route and method as a plain scope member and fails on a route with
a parameter it cannot fill. Every `<post_id>` route must answer 404 (not
403) for the private post, byte for byte as for an id that does not exist,
so no answer is an existence oracle (`test_the_walk_sees_existence_oracles`
proves a 403 write and an `{"exists": true}` read turn it red); every other
route must not carry the post's text, and its reads must equal the answers
from before the post existed. It also calls every registered `posts.*` comm
Function (an unclassified one fails the walk) and checks that no bus fact
(every name in `schemas/emits/` is captured) and no other user's GDPR
export carries the post's text. Content by design:
`posts.moderation_content` — service-only, for the moderation module's
reviewers, it answers any post's content with no read check; a host never
proxies it to a user's request. Not covered: media URLs a client already
holds (the CDN's).

### Who may read a post now (`services/access.py`)

`readers_among(post, user_ids) -> [user_id]` keeps, in order, the ids that
may read `post` at call time by the same rule as `GET posts/<id>/` (reach
included) — for
event subscribers that turn `posts.*` facts into notices later than the
fact (filter at send time, not at enqueue time). Unknown, inactive or
malformed ids are dropped; a deleted post has no readers; "could not find
out" (`MandateUnavailable`, audience resolver down) raises so the event is
retried. It asks the scope provider with `request_for(user)`: a bare
`HttpRequest` carrying only `user`, so `can_read` / `has_capability` must
answer from `request.user` and the `scope_key` argument, not from headers.
Cost: per user, the provider's answers plus one `AUDIENCE_RESOLVER` call for
an addressed post.

### Moderation

Target type **`posts_post`** (`post` is stapel-feed's), content function
`posts.moderation_content` (carries `scope_key` for per-scope queues). It
is service-only: it reads any post with no read check, so a host never
exposes or proxies it to a user's request.
`moderation.py` registers it at `ready()` when stapel-moderation is
installed and the host has not declared it (the host's declaration wins;
`MODERATION_TARGET_TYPE=""` turns it off). `moderation.completed`:
`rejected` → `blocked`, `approved` on a blocked row → the status it had
when blocked (`published` for a live post), each a status history row. A kind's `premoderation` is the kind's publishers
deciding, not this queue.

### Presenters (`presenters.py`)

`STAPEL_SWAP["STAPEL_POSTS_POST_PRESENTER"]`,
`["STAPEL_POSTS_STATE_CHANGE_PRESENTER"]`, `["STAPEL_POSTS_ASSIGNMENT_PRESENTER"]`,
`["STAPEL_POSTS_KIND_PRESENTER"]`. A page is presented with one cards
call and one media call. A post carries `editable`, `deletable`,
`discussable`, `assignable`, `reach_editable`, `transitions` (the states THIS
viewer may move it to, each `{name, label, terminal, stops_due, finished,
note: optional|required}`)
and `statuses` (the publication statuses they may move it to; a publication
note is always optional), plus `attention` (`overdue | waiting | open |
paused | closed`, the `ordering=attention` rank by name; null without a
lifecycle). Every offered action is exactly what the server accepts from
that caller: the write wall (`WRITE_REQUIRES_ACCOUNT`), the caller's rule or
capability and the publication status (lifecycle moves and assignment only
on a published post) — `tests/test_offered_actions.py` walks every move
across actors and statuses. Create answers `PostCreateResponse` = the post +
`replayed` (true on a `client_key` replay, HTTP 200; a key the author first
used for the kind in another scope answers 409 `posts_client_key_reused`
with no data — the key is unique per author and kind across scopes until
0.3.0 makes it per scope). States everywhere
carry `stops_due` and `finished`. `status_reason` (`declined | returned | taken_down |
withdrawn | blocked`) and `status_note` explain the current publication
status from its latest move, to the author and publishers only; `extra` is
the kind's `extra_reader` answer.
`present(post, request, *, actions=True)` / `present_many(posts, request,
*, actions=True)`: with `actions=False` (per call) the presenter computes no
offered action — `transitions` and `statuses` empty, `editable`,
`deletable`, `assignable`, `reach_editable` false — and asks the scope
provider no capability for them; for a host that projects posts into a
shape without actions. The views always present with actions; a swapped
presenter keeps answering `present(post, request)`.
History rows on the `status` axis (publication moves and their notes) reach
only the author, the kind's publishers and moderators; `state` and `reach`
rows reach every reader of the post.

## Comm surface

| Kind | Name | Payload | Schema |
|---|---|---|---|
| Action (emits) | `posts.post.created` | `{post_id, scope_key, kind, author_id, state, status, category, scope_seq, reach}` | `schemas/emits/` |
| Action (emits) | `posts.post.deleted` | `{post_id, scope_key, kind, author_id, actor_id}` | `schemas/emits/` |
| Action (emits) | `posts.post.state_changed` | `{post_id, scope_key, kind, author_id, from_state, to_state, actor_id, change_id, assignee_id, via: transition\|assign, assignment_id\|null, reach}` | `schemas/emits/` |
| Action (emits) | `posts.post.reach_changed` | `{post_id, scope_key, kind, author_id, assignee_id, from_reach, to_reach, actor_id, change_id}` | `schemas/emits/` |
| Action (emits) | `posts.post.status_changed` | `{post_id, scope_key, kind, author_id, from_status, to_status, actor_id, change_id, reach}` | `schemas/emits/` |
| Action (emits) | `posts.post.published` | `{post_id, scope_key, kind, author_id, actor_id, category, important, audience, published_at, first, reach}` | `schemas/emits/` |
| Action (emits) | `posts.post.assigned` | `{post_id, scope_key, kind, author_id, assignee_id, previous_assignee_id, actor_id, assignment_id, state_change_id\|null}` | `schemas/emits/` |
| Action (consumes) | `user.merged` | posts and history moves follow the account | `schemas/consumes/` |
| Action (consumes) | `moderation.completed` | target type `posts_post` | `schemas/consumes/` |
| Action (consumes) | `user.deleted`, `gdpr.erasure.requested` | via `register_gdpr_owner("posts", ["account"], …)` | core |
| Function (provides) | `posts.subject_cards` | `{keys, scope_key?, viewer_id?}` → `{cards: {key: {id, gone, kind, title, body_preview, cover, author_id, state}}}` (see Discussion) | `schemas/functions/` |
| Function (provides) | `posts.moderation_content` | `{post_id}` / `{target_key}` → `{author_id, title, text, media, kind, scope_key, created_at, url}` | `schemas/functions/` |
| Function (calls) | `chat.open_subject_room`, `profiles.public_cards`, `cdn.describe_many` | settings above | owners' schemas |
| Function (calls) | `cdn.ownership` | see *Whose files a post stores* | stapel-cdn's |
| Function (calls) | `AUDIENCE_RESOLVER`, `AUDIENCE_RECIPIENTS`, `DUE_HOURS_FUNCTION` | host Functions named in settings | — |
| Notification | `notify_state_change` (per kind) | `post_id, title, from_state, to_state, to_label, note, post_url` | notifications registry |
| Notification | `notify_important` (per kind) | `post_id, title, category, post_url` | notifications registry |
| Notification | `notify_assigned` (per kind) | `post_id, title, scope_seq, note, post_url` | notifications registry |

## Upgrading to 0.4.0 (per-post reach)

Pre-1.0, a minor is breaking; consumers pin `>=0.3.0,<0.4` and move the
ceiling on purpose. Behaviour changes for kinds that set nothing new:
`posts.subject_cards` without `viewer_id` answers author-only and addressed
posts as `gone` (send `viewer_id` and `scope_key`: `card_scoped: True` in
stapel-chat >= 0.15.2); an important post of a `read: "author"` kind is
announced to nobody; `published`, `status_changed`, `state_changed` and
`assigned` payloads grow (`reach`, `via`, `assignment_id`,
`state_change_id`) — a consumer that validates them against a copied
schema takes the new one from `schemas/emits/`.

**Rolling deploy: upgrade first, switch kinds later.** Migration `0005`
is safe to run under the previous release (`reach` has a database default).
Do not switch an existing kind to `read: "post"` in the same deploy as the
upgrade: until the last old pod is gone, old pods serve that kind by its
old policy, and 0.3.0 reads an unknown `read: "post"` as `scope` — either
way they show its rows, private ones written by new pods included, to the
whole scope. Deploy 0.4.0 with the kinds
unchanged, then switch the kind (and stamp its existing rows, see
"Per-post reach") in a later deploy, or introduce the policy under a new
kind name that old pods do not serve.

Hosts whose KINDS come from shared runtime configuration (environment, config map, database) must not let any pre-0.4.0 process load a configuration containing `read: "post"`; either switch the kind only after every process runs 0.4.0 or later, or introduce it under a new kind name, which older processes do not know and therefore neither list nor read.

## Whose files a post stores

`services/media.py`, since 0.5.0. A write asks `cdn.ownership` (stapel-cdn >= 0.31.0); a read does not.

| Path | Who answers for the refs |
|---|---|
| `POST posts/`, `PATCH posts/<id>/` | the account of the request: a ref the post does not hold yet is stored when that account uploaded it, or when the CDN says it is `shared`. Else 403 `posts_image_not_owned`; no complete answer: 503 `posts_image_unavailable`. Nothing is stored either way |
| the same, a ref the post holds (`images` or `cover`) | nobody is asked |
| `create_post` / `update_post` with `images_vouched=True` | the calling code |
| the model: admin, scripts, a `create_hook` | the host |
| a host without a CDN (`services.media.cdn_configured()`) | nobody is asked |

- **Claims.** `Post.cdn_claim` is the only claim, as in 0.4.0. It holds every ref and
  names no uploader (no `owner_id`), whoever added the file. stapel-cdn 0.37 deletes an
  uploaded file by age only after a claim that names its uploader, so a file whose
  last claim was a post's is kept; 0.36.2 deletes it by age. A picture that a service imported and nobody
  uploaded is deleted by age after its last claim with either version.
- **Release.** A replaced ref, a deleted post and the erasure of the author's account
  release the claim. The author's own uploads go with their account in stapel-cdn. After
  the erasure of an editor's account stapel-cdn 0.37 keeps a file that editor added while
  the post holds it, without its uploader and its file name; it is deleted when the post
  lets go of it. stapel-cdn 0.36.2 does not complete that erasure while the post holds
  the file. The post shows a picture as before in both cases.
- **TTLs.** `RELEASED_TTL_HOURS` and `UNCLAIMED_TTL_HOURS` stay as the Upgrade of
  stapel-cdn 0.37.0 says; before they are restored, run `cdn_claims_sync`.
- **Locks.** `update_post` takes the row lock, sees which refs are new, lets the row go
  and asks; under the next lock it checks that the answers cover the refs that are new
  then. If not, it asks once more, about all refs of the request that are left.
- **Links.** A page is described as in 0.4.0: one `cdn.describe_many` with `{refs}`, which names
  no reader, so public files have their links whatever `cdn.ownership` says. stapel-cdn 0.37
  answers it without links for private files (`meta_reason: "not_authorized"`), for
  their uploader too, unless its `PRIVATE_URL_AUDIENCE` is `"any"`; 0.36.2 gives them to
  every reader. A file that several people uploaded is shown as the oldest copy, with the
  file name of that one in its address.
- **Service pool.** A picture that nobody uploaded may be added with stapel-cdn 0.37,
  which says `shared`. 0.36.2 does not, and the answer is 403.

## Upgrading to 0.3.0 (media claims)

0.2.x never claimed post photos, so the CDN reaped every one 48 h after
upload; existing rows hold refs the CDN does not know are in use. The
migration `0004` re-types the two columns and runs no DDL (`sqlmigrate` is
`-- (no-op)` on PostgreSQL). Backfill on a host that runs the CDN:

1. Pause the CDN sweep (`sweep_unclaimed` task / beat entry).
2. Deploy 0.3.0 (`stapel-core>=0.105.0`, `stapel-cdn>=0.33.0`) and migrate.
3. `python manage.py cdn_claims_sync` — it re-asserts every claim from the
   rows (additive, idempotent).
4. Run it a second time: it must report `added: 0`.
5. Restore the sweep.

A host that patched the defect with its own `Post` signal and backfill
(key `posts/post/<id>`) removes that signal in the commit that bumps the pin:
the claims already stored stay valid, the field now owns publication, and two
publishers of one key only race. The key `posts/post/<id>` is part of the
contract; a test pins it.

## Tests

`tests/test_cdn_claims.py` runs the real CDN sweep a TTL plus an hour ahead
(`stapel_cdn.testing.sweep_survival`) over news and appeal posts written
through HTTP: survives, replaced photo released, deleted post released (before cdn 0.37: reaped). The
suite installs `stapel_cdn[images]` (test extra; the libvips system library
too — CI installs `libvips-dev`, since cdn >= 0.34 re-encodes every upload in
a libvips child process; `test_the_image_stack_is_installed` names a missing
stack first) and `pyproject.toml` sets
`cdn_claim_proof = "require"`: a whole run with an unproven claim model is
red. The contract emission stays {posts + core}.

`tests/test_image_uploader.py` runs against the installed stapel-cdn; run it with
0.36.2, 0.37.0 and 0.37.1.

## Contract emission

`make contract` emits `docs/{schema,schema.v2,flows,errors,capabilities}.json`,
`docs/llms.txt` and README.md (from `docs/readme.md`), on Python 3.12.
Enum names are pinned in `_codegen_settings.enum_name_overrides()`. Error
translations: `STAPEL_REGEN_ERROR_I18N=1 pytest tests/test_error_i18n.py::test_regen`.

## Anti-patterns

- **Never import a sibling module** (`stapel_chat`, `stapel_profiles`,
  `stapel_cdn`, `stapel_moderation`); `tests/test_architecture.py` greps the
  package. The one exception is `moderation.py`'s function-level import of
  the moderation registry after `find_spec`.
- **Never set `status` directly**; go through `services.publication`.
- **Never write `images`, `cover` or `status` with `QuerySet.update()` /
  `bulk_update()`**; the claim sees only `save()`, delete and `bulk_create`
  (use `stapel_core.django.cdn.claims.update`).
- **Never call the audience resolver per row**; filter through
  `PostAudience` with the one per-request answer.
- **Never store a conversation id on a post** — ask the room Function again.
- **Never set `state` directly**; go through `transition` (or an
  `assign_moves` assignment), which writes the history row and the event in
  one transaction.
- **Never set `reach` on a live row directly** except to stamp unstamped
  rows once; go through `set_reach`. Never copy the read rule: ask
  `can_see` / `readers_among` / `listing`.
- **Never edit or delete a `PostStateChange` or `PostAssignment`**; erasure
  blanks the person's id only.
- **Never put a body on the bus**; events carry identity and state only.
