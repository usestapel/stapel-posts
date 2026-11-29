## What this is

Short posts for a Stapel space: an announcement from the board, a request
from a resident, a helpdesk ticket, a note. A post has an optional title,
plain text and optional pictures with a chosen cover. What a post IS comes
from its **kind** — who may write it, whether it needs a title, who reads it
and whether it has a **lifecycle** (statuses a processor moves it through,
with a history and a due time). Discussion is a chat room about the post,
opened through stapel-chat by name; this module never imports a sibling.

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
    "KINDS": {
        "news": {"write_capability": "posts.news.write", "title": "required"},
        "appeal": {"lifecycle": "appeal", "title": "required", "author_edits": "initial"},
    },
    "LIFECYCLES": {
        "appeal": {
            "initial": "new",
            "states": {"new": {"label": "appeal.new"},
                       "in_progress": {"label": "appeal.in_progress"},
                       "resolved": {"label": "appeal.resolved", "terminal": True},
                       "rejected": {"label": "appeal.rejected", "terminal": True}},
            "transitions": {"new": ["in_progress", "rejected"],
                            "in_progress": ["resolved", "rejected"]},
            "transition_capability": "posts.appeal.process",
            "due_hours": 72,
        },
    },
}
# In the chat: STAPEL_CHAT["SUBJECT_TYPES"] = {"post": {"card_function": "posts.subject_cards"}}
```

## Concepts

- **Post** — `scope_key`, `kind`, optional `title` (≤ 200), `body`
  (≤ `MAX_BODY_LENGTH`), ordered `images` (opaque CDN refs, may be empty),
  optional `cover` (one of the images). Soft-deleted by its author or a
  holder of the kind's `moderate_capability`.
- **Kind** — `KINDS` merges over the built-in `post` (any member writes,
  title optional, no lifecycle). `read: author` keeps a kind's posts to their
  author and its processors.
- **Lifecycle** — data, not code: `initial`, `states`, `transitions`,
  `transition_capability`, `due_hours`. Every move writes a
  `PostStateChange` row (never edited) and emits `posts.post.state_changed`;
  `overdue` is derived (`due_at` past and not terminal), not a state.
- **Scope** — the host's `SCOPE_PROVIDER` answers which scope a request is
  in, whether the caller reads it and which capabilities they hold.
- **Discussion** — `POST posts/<id>/discussion/` asks
  `chat.open_subject_room` for THE room about the post; nothing is stored on
  the post.
