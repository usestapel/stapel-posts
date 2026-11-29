# Changelog

All notable changes to stapel-posts are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Pre-1.0 semver: **minor = breaking**, patch = compatible.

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
