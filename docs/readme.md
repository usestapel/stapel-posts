## What this is

Short posts for a Stapel space: an announcement from the board, a request
from a member, a helpdesk ticket, a note. A post has an optional title,
plain text, optional pictures with a chosen cover, an optional category, an
optional audience and a relevance date. What a post IS comes from its
**kind** — who may write and publish it (drafts, premoderation), whether it
needs a title or a category, who reads it and whether it has a
**lifecycle** (statuses moved by a capability or by the author, with a
history, a due time and an assignee). Discussion is a chat room about the
post, opened through stapel-chat by name; this module never imports a
sibling.

## Quick start

```python
INSTALLED_APPS = [
    # ...
    "stapel_chat",    # optional: discussions (chat >= 0.13.0)
    "stapel_posts",
]

# urls.py
path("posts/api/", include("stapel_posts.urls"))   # -> /posts/api/v1/...

STAPEL_POSTS = {
    "SCOPE_PROVIDER": "myapp.posts_scope.WorkspaceScope",
    "AUDIENCE_RESOLVER": "myapp.audience_keys",          # {scope_key, user_id} -> {keys}
    "AUDIENCE_RECIPIENTS": "myapp.audience_recipients",  # {scope_key, keys, count_only} -> {count, unknown_keys, user_ids?}
    "KINDS": {
        # An announcement: editors draft and submit, publishers approve.
        "news": {
            "write_capability": "news.write",
            "publish_capability": "news.publish",
            "moderate_capability": "news.publish",
            "drafts": True, "premoderation": True,
            "title": "required",
            "categories": {"announcement": {"label": "news.cat.announcement"},
                           "rules": {"label": "news.cat.rules"}},
            "category_required": True,
            "audience": True,
            "notify_important": "news.important",
            "discussion": False,
        },
        # A tracked request: any member files it, the desk processes it.
        "ticket": {"lifecycle": "ticket", "read": "author", "author_edits": "initial",
                   "categories": ["lights", "roads", "other"], "category_required": True,
                   "notify_assigned": "ticket.assigned"},
    },
    "LIFECYCLES": {
        "ticket": {
            "initial": "new",
            "states": {"new": {"label": "t.new"}, "accepted": {"label": "t.accepted"},
                       "in_progress": {"label": "t.in_progress"},
                       "escalated": {"label": "t.escalated"},
                       "done": {"label": "t.done", "stops_due": True},
                       "closed": {"label": "t.closed", "terminal": True},
                       "rejected": {"label": "t.rejected", "terminal": True}},
            "transitions": {
                "new": ["accepted", "in_progress", "escalated", {"to": "rejected", "note": "required"}],
                "accepted": ["in_progress", "escalated"],
                "in_progress": ["escalated", "done"],
                "escalated": ["in_progress"],
                "done": [["closed", "author"],
                         {"to": "in_progress", "actor": "author", "note": "required"}],
            },
            "transition_capability": "ticket.process",   # actor of the bare entries
            "due_hours": 72,
        },
    },
}
# In the chat: STAPEL_CHAT["SUBJECT_TYPES"] = {"post": {"card_function": "posts.subject_cards"}}
```

## Concepts

- **Post** — `scope_key`, `kind`, optional `title` (≤ 200), `body`
  (≤ `MAX_BODY_LENGTH`), ordered `images` (opaque CDN refs), optional
  `cover`, `category`, `audience` (opaque keys; empty = the whole scope),
  `expires_at`, `important`, `scope_seq` (number within scope and kind),
  `assignee_id`. A replayed `client_key` returns the post it created
  (HTTP 200, `replayed: true`).
- **Publication** — `draft | pending_moderation | published | unpublished`,
  plus `blocked` (moderation) and `deleted`. `POST posts/<id>/publication/`
  moves it; `published_at` is the first publication and survives
  unpublish/republish. An important post is announced to its audience once.
- **Kind** — `KINDS` merges over the built-in `post` (any member writes and
  publishes, title optional, no lifecycle). `read: author` keeps a kind's
  posts to their author, its processors and publishers.
- **Lifecycle** — data, not code. Each transition names its actor
  (`capability:<name>` or `author`) and whether a note is required. Every
  move writes a `PostStateChange` row and emits `posts.post.state_changed`;
  `overdue` is derived (due passed, state neither terminal nor
  `stops_due`). Repeating a move is a no-op; a stale `from_state` is 409.
  A post offers the moves THIS caller may take with their note policy
  (`transitions[].note`), its publication moves (`statuses`) and its
  `attention` bucket — exactly what the server accepts.
- **Assignment** — `GET posts/<id>/assignees/` lists who the caller may
  assign; `POST posts/<id>/assign/` (published posts); every change is an
  append-only `PostAssignment` row and a `posts.post.assigned` event.
- **Lists** — the reader's feed by default (published, not expired);
  filters `status`, `state`/`state__in`, `terminal`, `category`, `overdue`,
  `assignee`, `expired`, `q`; `ordering=attention` puts overdue, then
  waiting-for-pickup, then open, paused and closed posts.
- **Scope** — the host's `SCOPE_PROVIDER` answers which scope a request is
  in, whether the caller reads it, which capabilities they hold, whether
  an assignee holds one and who does.
- **Discussion** — `POST posts/<id>/discussion/` asks
  `chat.open_subject_room` for THE room about the post; nothing is stored on
  the post.
