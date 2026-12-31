# Changelog

All notable changes to stapel-posts are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Pre-1.0 semver: **minor = breaking**, patch = compatible.

## [0.5.0] - 2026-12-31

**An account adds its own files to a post.** Reading a post is as in 0.4.0. No
migration, no new setting. A minor, because a client has to handle two new
answers and hosts pinned `<0.5` move the ceiling.

### Upgrade

1. **With a stapel-cdn, posts has to reach its `cdn.ownership`** (stapel-cdn
   0.31.0 or later; tested with 0.36.2, 0.37.0 and 0.37.1). In one process it is
   there; over http it needs a route like the one of `cdn.describe_many`. While it
   is missing or does not answer, adding an image is refused with 503. So raise a
   stapel-cdn before 0.31.0 first. `manage.py check` says when it is neither
   registered nor routed (`stapel_posts.W006`). It does not see the version of a
   stapel-cdn behind an http route, or whether it answers, nor anything over a bus.
   - **A host without a stapel-cdn changes nothing.** Posts takes a host for one
     when `cdn.ownership`, `cdn.describe` and `cdn.describe_many` are neither
     registered in the process nor matched by `STAPEL_COMM["FUNCTION_ROUTES"]`.
   - **Over a bus (`nats`) or a custom transport** posts cannot see whether there
     is a stapel-cdn and takes it that there is one. Such a host without a
     stapel-cdn sets `MEDIA_FUNCTION = ""`.
2. **A client has to handle two answers to `POST posts/` and `PATCH posts/<id>/`**
   with images the post does not hold yet:
   - `403 error.403.posts_image_not_owned`: the file has to be uploaded by the
     account that makes the request, also when an editor adds it to somebody
     else's post. Upload it again from that account and send the ref of the answer.
     After an account merge the files of the merged account are accepted once
     stapel-cdn has handled `user.merged`. With
     `DEDUP_SCOPE = "global"` in stapel-cdn before 0.37 (the default is `"owner"`)
     equal files have one uploader, the first one, and uploading again does not
     change that: set `"owner"` first. A picture that a service imported and
     nobody uploaded gets this answer with stapel-cdn 0.36.2 and may be added with 0.37.
   - `503 error.503.posts_image_unavailable`: the CDN does not answer. Nothing was
     stored; the same request, `client_key` included, can be repeated.
3. **Server-side code that calls `services.posts.create_post` or `update_post`**
   is asked about like a request, for the account of the request it passes. An
   import that answers for its refs itself passes `images_vouched=True`; nothing is
   asked then. Rows written through the model (admin, scripts, `create_hook`) are
   not asked about: there the host answers for the refs.
4. Clients generated from the schema: the `bytes` of an image is `int64`.
5. **With stapel-cdn 0.37 the two TTLs stay as the Upgrade of stapel-cdn 0.37.0 says**
   (`RELEASED_TTL_HOURS`, `UNCLAIMED_TTL_HOURS`). When its conditions for restoring them
   are met, run `manage.py cdn_claims_sync` before you restore them: it sends the claims
   of all stored rows again.

### Added

- `create_post(..., images_vouched=False)`, `update_post(..., images_vouched=False)`.
- `checks.W006`.

### Changed

- An edit asks only about refs the post does not hold. Keeping, reordering and
  dropping the others works for everybody who may edit, also while the CDN is
  silent. A ref that was dropped is a new one when it comes back. The question is
  asked while the post is not locked; when the post changed meanwhile, the edit
  asks at most once more, about the other refs of the request.
- A file without an uploader may be added when the CDN says that it is
  shared (`shared` in `cdn.ownership`, stapel-cdn 0.37).

### Known limits

- **With stapel-cdn 0.37 a private file (a document, a voice recording) has no link in
  a post**, for its uploader neither: `url` `null`, `variants` empty,
  `meta_reason: "not_authorized"`. The exception is a host whose
  `STAPEL_CDN["PRIVATE_URL_AUDIENCE"]` is `"any"`. With 0.36.2 every reader of the post
  gets the link. 0.4.0 does the same with either version.
- A file that several people uploaded is shown as the oldest copy, so the file name in
  its address may be the one another uploader gave.
- The images of a page are described in one call, and stapel-cdn refuses a call with more
  than 50 refs: a page with more different images shows all of them without links, as before.
- The claims of a post are those of 0.4.0 and name no uploader. stapel-cdn 0.37 therefore
  keeps an uploaded file whose last claim was a post's and does not delete it by age, also
  after the TTLs are restored; `cdn_audit_claims` counts such files. 0.36.2 deletes it by
  age, as before. A picture that a service imported and nobody uploaded is deleted by age after
  its last claim with either version.
- The erasure of an account that added a file to somebody else's post: with stapel-cdn
  0.37 the file stays while the post holds it, without its uploader and its file name.
  With 0.36.2 that erasure is not completed while the post holds the file, as before.
- What a host stores from `extra` in its `create_hook` is the host's to check.

## [0.4.0] - 2026-12-17

Per-post reach, finished states, assign moves. Ships as **0.4.0** (pre-1.0
minor = breaking): consumers pinned `>=0.3.0,<0.4` move the ceiling on
purpose, after reading the list below.

### Breaking / behaviour changes

- **`posts.subject_cards` without `viewer_id` fails closed.** With no
  reader to ask, only a post every member of its scope may read keeps its
  card: effective reach `scope` AND no audience. Every post of a
  `read: "author"` kind, a private or unstamped post of a `read: "post"`
  kind and every addressed post are answered `gone`; before, any published
  post got its card, so a caller that left out `viewer_id` revealed private
  and addressed posts. A chat that asks only `{keys}` now shows such posts
  as gone to everyone, their author and audience included: set
  `card_scoped: True` (stapel-chat >= 0.15.2) on subject types served by
  `posts.subject_cards`, so it sends `viewer_id` and `scope_key`.
- **An important post nobody else may read is announced to nobody.**
  `announce_important` sent `notify_important` to the whole audience even
  for a `read: "author"` kind, whose recipients could not open the post. A
  post whose effective reach is `author` now announces to nobody, and
  opening it to `scope` later does not announce it either (an announcement
  belongs to the first publication; a host that wants a late one reacts to
  `posts.post.reach_changed`).
- **Event payloads grow.** `posts.post.published`, `status_changed` and
  `state_changed` gain `reach` (the effective value at the fact; a
  subscriber that fans a fact out to people filters through
  `readers_among`); `state_changed` gains `via` (`transition` | `assign`)
  and `assignment_id`; `posts.post.assigned` gains `state_change_id`;
  `posts.post.created` gains `reach`. Every new field is required in
  `schemas/emits/`: a consumer that validates against a copied schema takes
  the new one.
- **E001 / E002 refuse more settings** (see Checks): a deployment whose
  `KINDS` / `LIFECYCLES` passed 0.3.0 still passes unless it uses the new
  keys.
- **Upgrade note (shared configuration).** Hosts whose KINDS come from shared runtime configuration (environment, config map, database) must not let any pre-0.4.0 process load a configuration containing `read: "post"`; either switch the kind only after every process runs 0.4.0 or later, or introduce it under a new kind name, which older processes do not know and therefore neither list nor read.

### Added

- **Per-post reach.** A kind may say `read: "post"`: each post is read by
  the whole scope (`reach: "scope"`) or by its author and the processing
  side only (`reach: "author"`). New kind keys `reach_default`
  (`scope` | `author`, default `author`) and `reach_change` (`never`
  default | `author` | `capability:<name>` | a list of the last two). The
  author chooses on create (`reach` in `POST posts/`); `POST
  posts/<id>/reach/ {"reach"}` changes it (`services.posts.set_reach`):
  one history row on the new `reach` axis and one `posts.post.reach_changed`
  per real change of the EFFECTIVE reach (an unstamped row asked for
  `author` is stamped silently). A change never locks its maker out:
  narrowing to `author` is for the author and the processing side only
  (`access.may_change_reach(..., to)`), so a capability holder off the
  processing side cannot narrow a post and lose it. New error keys
  `error.400.posts_reach_invalid` and `error.400.posts_reach_not_allowed`
  (ru, es).
- **One rule, fail-closed.** `services.access.effective_reach(post, kind)`;
  an unstamped or unknown stored value reads as `author`. `can_see` and the
  list's `_visible_q` apply it, so the single read, lists, search, counts,
  history, assignments, assignees, the discussion door, `posts.subject_cards`
  with a viewer and `readers_among` all follow it.
  `access.is_processing_side` is the processing-side test split out of
  `sees_all_of_kind`, which keeps its 0.3.0 answers for `scope` and
  `author` kinds.
- **Wire, additive.** `PostResponse.reach` (effective, always `scope` |
  `author`) and `reach_editable`; `KindResponse.read`, `reach_default`,
  `author_changes_reach`; history `axis` gains `reach` (enum
  `HistoryAxisEnum`); new components `ReachRequest`, `ReachEnum`,
  `ReadPolicyEnum`.
- **Finished states.** A lifecycle state may carry `finished: true`: the work
  is over but the state may be left again (a reopen), unlike `terminal`,
  which keeps its meaning and its E002 rule. `Lifecycle.is_finished` (true
  for terminal states too); a finished state stops the due clock and ranks
  `closed` in `ordering=attention`. List filter `finished=true|false`;
  `State` / `Transition` objects gain `finished`.
- **Assign moves.** Lifecycle key `assign_moves: {"<from>": "<to>"}`:
  assigning someone to a post in `<from>` moves it to `<to>` in the same
  transaction and lock (one state history row by the assigner, the
  author's `notify_state_change`), on the assign capability alone; no note
  rule is applied and the move carries no note. Unassigning moves nothing;
  `Lifecycle.assign_move` never moves out of a finished state or along an
  undeclared transition, whatever the setting says.
- **Presenter without actions.** `PostPresenter.present(...,
  actions=False)` / `present_many(..., actions=False)` computes no offered
  action (`transitions`, `statuses` empty; `editable`, `deletable`,
  `assignable`, `reach_editable` false) and asks the scope provider no
  capability for them: for a host that projects posts into a shape without
  actions. The views are unchanged. `status_reason` now asks whether the
  viewer publishes the kind only when there is a reason to show.
- **Checks.** E001 knows `read: "post"`, validates `reach_default` /
  `reach_change` (a `read: "post"` kind needs a processing side, as
  `author` does) and refuses a `reach_change` capability that is not one
  of the kind's processing-side capabilities. E002 refuses an unsafe
  `assign_moves` entry: an unknown state, a finished or terminal `<from>`,
  a move that is not a declared transition, one whose every rule requires
  a note, and chains (`{a: b, b: c}`, where every reassignment in `b` would
  advance the post again).
- **Admin.** `Post.reach` is shown in the list and filter and is
  read-only (an edit there would skip the history row and the event); the
  history inline shows the axis.
- **Migration `0005_post_reach`**: `AddField Post.reach` (`varchar(16)`,
  `db_default ''`, so rows written by the previous release during a rolling
  deploy are valid) and an `AlterField` of `PostStateChange.axis` that only
  adds the `reach` choice (no DDL). No backfill.
- **Tests.** The route walk requires every `<post_id>` route to answer a
  non-reader 404 byte for byte as for an absent id (a 403 or an
  `{"exists": true}` answer is an existence oracle; a test proves both turn
  it red), compares the other routes' reads with the answers from before
  the post existed, calls every `posts.*` Function and captures every event
  name in `schemas/emits/`. The test extra is `stapel-cdn[images]>=0.34.0`
  and CI installs `libvips-dev` (cdn 0.34 re-encodes every upload with
  libvips in a child process); `test_the_image_stack_is_installed` names
  that cause before the claim proofs run.

### Upgrade

- **Upgrade first, switch kinds later.** Deploy 0.4.0 with `KINDS`
  unchanged and migrate. Do NOT switch an existing kind to `read: "post"`
  in the same deploy: until the last old pod is gone, old pods serve the
  kind by its old policy, and 0.3.0 reads an unknown `read: "post"` as
  `scope` — either way they show its rows, private ones written by new pods
  included, to the whole scope. Switch the kind in a later deploy, or
  introduce the policy under a new kind name that old pods do not serve.
- Rows of a kind switched to `read: "post"` are private until the host
  stamps `reach` (`Post.objects.filter(kind=..., reach="").update(reach="scope")`
  in the host's own data migration or command; no history, no event).
- On `posts.post.reach_changed` to `author`, evict non-readers from the
  post's discussion room, sockets and caches (`readers_among`); posts
  narrows only its own reads.
- `posts.moderation_content` is service-only (no read check): never proxy
  it to a user's request.
- Chats: `card_scoped: True` on the `post` subject type (stapel-chat >=
  0.15.2).

## [0.3.0] - 2026-12-16

Post photos are claimed. **Breaking for deployments** (floors, backfill); the
API is unchanged.

- **Fix: every post photo was destroyed 48 h after upload.** `Post.images` and
  `Post.cover` never registered a claim with the CDN, so its collector reaped
  them. They are now `CdnRefListField` / `CdnRefField` (stapel-core 0.105), and
  `Post.cdn_claim` claims them by construction under the frozen key
  `posts/post/<id>` (the key hosts that patched the defect already use). Live
  means not `deleted`: draft, pending, blocked and unpublished posts keep their
  photos; deleting a post, replacing a photo, GDPR erasure and the cascade all
  release them. Every write path (`create_post`, `update_post`, `delete_post`,
  `set_status`, the user merge, GDPR erasure) goes through `save()` or a
  queryset `delete()`; none used `QuerySet.update` on a ref or watch field.
- **Migration `0004_cdn_ref_fields`**: two `AlterField`, no DDL
  (`sqlmigrate` prints `-- (no-op)` on PostgreSQL).
- **Floors**: `stapel-core>=0.105.0,<1.0`; test extra `stapel-cdn>=0.33.0,<1.0`;
  `cdn_claim_proof = "require"` in the pytest config.
- **Tests**: `tests/test_cdn_claims.py` proves survival at TTL + 1 h for news and
  appeal posts, reaping of a deleted post, release of a replaced photo, the
  GDPR and merge paths, and pins the claim key; red against 0.2.3.
- **Upgrade (hosts running the CDN)**: pause the CDN sweep, deploy, run
  `manage.py cdn_claims_sync` (re-asserts every claim from the rows), run it
  again and check `added: 0`, restore the sweep. A host with its own `Post`
  signal patch removes it in the pin-bump commit. Details in MODULE.md.

## [0.2.3] - 2026-12-09

Scope and read rules hold outside a request. Compatible patch: callers
that send nothing new get the 0.2.2 answers, except a cross-scope
`client_key` replay (a security fix).

- **`client_key` replay is scoped.** A create whose `client_key` the author
  already used for the kind in ANOTHER scope answered with that post (a
  multi-scope host returned another tenant's post). It now answers 409
  `error.409.posts_client_key_reused` with no data; a same-scope replay is
  unchanged (200, `replayed: true`). New error key, translated (ru, es).
- **`posts.subject_cards` can respect scope and read rules.** The payload
  gained two optional fields (the schema admits them). Sent, they narrow
  the answer: with `scope_key` a post of another scope is `gone`; with
  `viewer_id` a post that user may not read (scope membership, read
  policy, status, audience; unknown or inactive account) is `gone`. Absent,
  the answer is exactly 0.2.2's (any published post) — a caller sending
  only `{keys}` is still unprotected until it sends both. The viewer check
  builds one request per call; a check that cannot find out
  (`MandateUnavailable`, audience 503) fails the call instead of answering
  `gone`. The chat side sends `{keys, scope_key, viewer_id}` (one call per
  scope) for subject types that opt in, after posts 0.2.3 is deployed.
- **`services.access.readers_among(post, user_ids)`**: the ids that may read
  the post now, by the same rule as a read — for event subscribers that
  send notices later than the fact. Also `request_for(user)` and
  `active_users(ids)`. Documented in MODULE.md.
- **`hooks.HookRefused` is a `PostsError`** (`key` = `error_key`, a non-4xx
  status becomes 400), so a host door calling `create_post` renders it like
  any other refusal. `error_key` stays.
- **System check W005**: a kind with a lifecycle that leaves
  `author_unpublish` / `author_delete` absent, None or blank (all read as
  `always`) — its author can
  withdraw a tracked post from the queue at any stage.

### Planned for 0.3.0 (minor, breaking; not in this release)

- The `client_key` uniqueness moves from `(author_id, kind, client_key)` to
  `(scope_key, author_id, kind, client_key)` (migration replacing
  `posts_client_key_uniq`): a key becomes reusable per scope, `_replay`
  looks up within the scope only and `posts_client_key_reused` is no longer
  answered.
- `posts.subject_cards` without `scope_key` / `viewer_id` narrows too
  (only published, unaddressed posts of `read: "scope"` kinds in the
  default scope), once the chat sends both fields.
- Lifecycle kinds default `author_unpublish` / `author_delete` to `initial`
  (W005 goes away for kinds that rely on the default).
- Image refs are ownership-checked on create and edit.

## [0.2.2] - 2026-12-02

- Contract artifacts regenerated under stapel-core 0.100.0; floor raised.

## [0.2.1] - 2026-12-02

Contract completeness for UI clients: everything a client needs to render
the right controls is on the wire, and what a response offers is what the
server accepts. Additive and backward compatible (pre-1.0 patch).

- `PostResponse.transitions[]` items are now `Transition`: the `State`
  fields plus `note` (`optional | required`, enum `NotePolicyEnum`) — the
  policy the move enforces for this caller. Publication notes stay
  optional (documented on `statuses`).
- Offered actions are gated exactly like the writes: `transitions`,
  `statuses`, `assignable`, `editable` and `deletable` are empty/false for
  a caller the write wall refuses (`WRITE_REQUIRES_ACCOUNT`).
  `tests/test_offered_actions.py` walks every lifecycle move, publication
  move and assignment across actors and statuses.
- `State` gained `stops_due` (everywhere: post state, transitions, history,
  kinds' lifecycle states).
- `PostResponse.attention`: `overdue | waiting | open | paused | closed`
  (`AttentionBucketEnum`, null without a lifecycle) — the
  `ordering=attention` rank by name, held equal to the SQL by a test.
- `GET posts/<id>/assignees/?limit=` → `AssigneeCandidatesResponse
  {items: [AuthorCard], has_more}`: who the caller may assign the post to.
  New optional `ScopeProvider.members_holding(scope_key, capability, limit)`;
  without it 503 `posts_assignees_unavailable` and system check W004. The
  shipped provider implements it.
- Assignment needs a published post: `POST posts/<id>/assign/` on any other
  status answers 409 `posts_not_assignable` (it was accepted although
  `assignable` said false and the assignee could not open the post).
- Create answers `PostCreateResponse` = `PostResponse` + `replayed`
  (true with HTTP 200 on a `client_key` replay).
- `KindResponse.title` is typed `PresencePolicyEnum` (`required | optional |
  none`; the same enum types the new `KindResponse.extra`).
- **Host data on create.** Kind keys `extra` (`none | optional | required`),
  `create_hook` and `extra_reader` (dotted path or callable). The create
  request's opaque `extra` object (≤ `EXTRA_MAX_BYTES`, never stored here)
  goes to `create_hook(*, post, kind, extra, request)` INSIDE the create
  transaction after the post row exists; `stapel_posts.hooks.HookRefused(
  error_key, status=, params=)` answers with the host's key and rolls the
  whole create back. A `client_key` replay runs no hook. `extra_reader(*,
  posts, request) -> {post_id: dict}` (one call per kind per page) fills
  the read-only `PostResponse.extra`. Errors `posts_extra_not_allowed`,
  `posts_extra_required`, `posts_extra_too_large`; checks E001 (policy
  values, `extra` without a hook) and E007 (hook does not import).
- **Author-side publication policy.** Kind keys `author_unpublish` and
  `author_delete` (`always` (default, the 0.2.0 behaviour) | `initial` (only
  while in the lifecycle's initial state) | `never`) for an author who is
  not a publisher/moderator; `statuses` and `deletable` follow them.
- **Why a post is in its status.** `PostResponse.status_reason`
  (`declined | returned | taken_down | withdrawn | blocked`, null) and
  `status_note`, derived from the latest publication move, shown to the
  author and publishers only. No new status and no migration: the history
  already records who moved the post from where.
- A host post presenter swapped in against 0.2.0 (`present(post, request)`)
  keeps working: the view sets `replayed` on the DTO it returns.

## [0.2.0] - 2026-12-02

Publication workflow, addressing and request tracking. Breaking (pre-1.0
minor): `posts.post.created` and `posts.post.state_changed` payloads gained
required keys; the history endpoint returns publication moves too (filter
`axis=state` for the 0.1.0 view); `transitions` rules and
`transition_capability` are now optional per rule.

- **Publication statuses** `draft | pending_moderation | published |
  unpublished` (+ `blocked`, `deleted`) and `published_at`. Kind keys
  `drafts`, `publish_capability`, `premoderation`; `POST
  posts/<id>/publication/` with a declared move table; completeness checked
  when a post leaves draft.
- **Categories** per kind (`categories`, `category_required`), validated,
  filter `category=`.
- **Audience**: `Post.audience` opaque keys, SQL index `PostAudience`;
  host Functions `AUDIENCE_RESOLVER` (one call per request, filtered in
  SQL) and `AUDIENCE_RECIPIENTS` (validation, `GET posts/audience/`
  preview, recipients). E006.
- **`expires_at`** (hidden from the default list, `expired=true|any`) and
  **`important`**, announced once through `notify_important` on first
  publication.
- **Idempotent create** by `client_key` per (author, kind): a replay
  answers 200 with the first post.
- **`scope_seq`** per (scope, kind) from a locked counter: never reused,
  race-safe (threaded test on PostgreSQL); search `q=#27`.
- **Lifecycle**: per-transition actor (`capability:<name>` | `author`) and
  note policy, `stops_due` states, `from_state` conflict detection and
  no-op replays, `due_hours` per scope through `DUE_HOURS_FUNCTION`,
  assignment (`POST posts/<id>/assign/`, `GET posts/<id>/assignments/`,
  append-only `PostAssignment`, `notify_assigned`), `ScopeProvider.member_holds`
  (W003 without it).
- **Lists**: `status`, `state__in`, `terminal`, `assignee`, `q`, `ordering`
  (`newest | published | updated | important | attention`).
- **`GET posts/kinds/`**: kinds, categories, lifecycle states and the
  viewer's rights.
- **Events** `posts.post.status_changed`, `posts.post.published`
  (`important`, `audience`, `first`), `posts.post.assigned`.
- **Moderation target** `posts_post` registered with stapel-moderation when
  installed (host declaration wins); verdicts write status history.
- Migrations 0002/0003: 0.1.0 rows keep their status, published and blocked
  rows get `published_at = created_at`, every row a `scope_seq`.
- **Guards**: in a `premoderation` kind an author without the publish
  right cannot edit a live post (409 `not_editable`; the review would be
  skipped); publication moves and their notes in `posts/<id>/history/` reach
  only the author, publishers and moderators; lifting a moderation block
  returns the post to the status it had when blocked (a draft or a pending
  post never goes live through a verdict); `GET posts/audience/` answers
  400 `audience_not_allowed` for a kind without `audience`; `user.merged`
  survives a client key used under both ids (the merged copy drops it);
  a `read: author` kind is read by holders of the lifecycle's
  `assign_capability` and `assignee_capability` too, so a separate
  assigner can assign and the assignee can open what they were given.

## [0.1.0] - 2026-11-29

First release: short posts with kinds and optional lifecycles.

- **Posts** in an opaque `scope_key`: optional title, text, ordered images
  (opaque CDN refs, may be empty) and an optional cover; soft delete by the
  author or a moderator.
- **Kinds** (`KINDS`, merged over the built-in `post`): write and moderate
  capabilities, title policy, `read: scope | author`, author edit policy,
  discussion switch, state-change notification type.
- **Lifecycles** (`LIFECYCLES`): states, transitions, transition capability,
  `due_hours`; append-only `PostStateChange` history, derived `overdue`,
  `posts.post.state_changed` per move. System checks E001–E003 refuse broken
  registries and bounds.
- **Scope seam** `SCOPE_PROVIDER` (`resolve`, `can_read`, `has_capability`);
  the shipped single-scope provider is E005 where workspaces is installed.
- **Discussion** through `chat.open_subject_room` (stapel-chat >= 0.13.0) by
  name; `posts.subject_cards` renders the room header.
- **Moderation** target type `posts_post` (`posts.moderation_content`,
  `moderation.completed`); `user.merged`; GDPR owner `posts` (authored posts
  deleted, actor blanked on others' history).
- Contract: `docs/schema.json` + profile 2 `docs/schema.v2.json`, flows
  `posts.publish` and `posts.track`, error catalog in en/ru/es.
