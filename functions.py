"""comm Functions provided by stapel-posts (schemas in ``schemas/functions/``).

- ``posts.subject_cards`` — ``{keys}`` -> ``{cards: {key: card}}``: what a
  chat header shows for a room about a post (the ``card_function`` of the
  host's ``post`` subject type in stapel-chat). Every key asked is answered;
  a deleted or unknown post comes back ``gone``.
- ``posts.moderation_content`` — what a moderator reads about a post
  (``{post_id}`` or a bare ``target_key``). Raises ``LookupError`` for an
  absent post, the contract of the ``*.moderation_content`` family.
"""
import json
from pathlib import Path

from stapel_core.comm import function

_SCHEMAS = Path(__file__).resolve().parent / "schemas" / "functions"
PREVIEW_CHARS = 140


def _schema(name: str) -> dict:
    return json.loads((_SCHEMAS / f"{name}.json").read_text(encoding="utf-8"))


@function("posts.subject_cards", schema=_schema("posts.subject_cards"))
def subject_cards(payload):
    from .models import ContentStatus, Post

    keys = [str(k) for k in payload.get("keys") or []]
    ids = [int(k) for k in keys if k.isdigit()]
    rows = {str(p.pk): p for p in Post.objects.filter(pk__in=ids)}
    cards = {}
    for key in keys:
        post = rows.get(key)
        if post is None or post.status != ContentStatus.PUBLISHED:
            cards[key] = {"id": key, "gone": True}
            continue
        cards[key] = {
            "id": key,
            "gone": False,
            "kind": post.kind,
            "title": post.title,
            "body_preview": post.body[:PREVIEW_CHARS],
            "cover": post.cover or (post.images[0] if post.images else ""),
            "author_id": str(post.author_id),
            "state": post.state,
        }
    return {"cards": cards}


@function("posts.moderation_content", schema=_schema("posts.moderation_content"))
def moderation_content(payload):
    from .models import Post
    from .services.events import post_url

    raw = payload.get("post_id", payload.get("target_key"))
    text = str(raw) if raw is not None else ""
    post = Post.objects.filter(pk=int(text)).first() if text.isdigit() else None
    if post is None:
        raise LookupError(f"post {raw!r} not found")
    refs = list(post.images or [])
    return {
        "author_id": str(post.author_id),
        "title": post.title,
        "text": "\n\n".join(part for part in (post.title, post.body) if part),
        "media": refs,
        "kind": post.kind,
        "scope_key": post.scope_key,
        "created_at": post.created_at.isoformat(),
        "url": post_url(post.pk),
    }
