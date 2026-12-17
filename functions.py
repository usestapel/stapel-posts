"""comm Functions provided by stapel-posts (schemas in ``schemas/functions/``).

- ``posts.subject_cards`` — ``{keys, scope_key?, viewer_id?}`` ->
  ``{cards: {key: card}}``: what a chat header shows for a room about a post
  (the ``card_function`` of the host's ``post`` subject type in
  stapel-chat). Every key asked is answered; a deleted, unpublished or
  unknown post is ``gone``. ``scope_key`` makes a post of another scope
  ``gone``; ``viewer_id`` one that user may not read (the read rule of
  ``posts/<id>/``). Without ``viewer_id`` there is no reader to ask, so
  only a post the whole scope reads gets its card: effective reach
  ``scope`` and no audience. A private post (effective reach ``author``) or
  an addressed one is ``gone``. A read check that cannot find out fails the
  call.
- ``posts.moderation_content`` — what a moderator reads about a post
  (``{post_id}`` or a bare ``target_key``). Raises ``LookupError`` for an
  absent post, the contract of the ``*.moderation_content`` family.
  Service-only: it answers any post's content with no read check, for the
  moderation module's reviewers; a host never proxies it to a user.
"""
import json
from pathlib import Path

from stapel_core.comm import function

_SCHEMAS = Path(__file__).resolve().parent / "schemas" / "functions"
PREVIEW_CHARS = 140


def _schema(name: str) -> dict:
    return json.loads((_SCHEMAS / f"{name}.json").read_text(encoding="utf-8"))


#: ``viewer_id`` named a user who is not an active account.
_NOBODY = object()


def _card_visible(post, scope_key, viewer_request) -> bool:
    """Whether a card for ``post`` may be shown. ``scope_key`` is ``None``
    when the call did not send it: then any scope. Without a viewer
    (``None``) only a post the whole scope may read is shown — effective
    reach ``scope`` and no audience — so a caller that forgets ``viewer_id``
    reveals neither a private nor an addressed post. A
    read check that could not find out raises: the call fails, it does not
    guess."""
    from .kinds import UnknownKind, get_kind
    from .models import ContentStatus
    from .services.access import REACH_SCOPE, can_see, effective_reach

    if post is None or post.status != ContentStatus.PUBLISHED:
        return False
    if scope_key is not None and post.scope_key != scope_key:
        return False
    if viewer_request is _NOBODY:
        return False
    try:
        kind = get_kind(post.kind)
    except UnknownKind:
        return False
    if viewer_request is None:
        return effective_reach(post, kind) == REACH_SCOPE and not post.audience
    return can_see(viewer_request, post, kind)


@function("posts.subject_cards", schema=_schema("posts.subject_cards"))
def subject_cards(payload):
    from .models import Post
    from .services.access import active_users, request_for

    keys = [str(k) for k in payload.get("keys") or []]
    scope_key = str(payload["scope_key"]) if payload.get("scope_key") is not None else None
    viewer_request = None
    if payload.get("viewer_id") is not None:
        raw = str(payload["viewer_id"])
        user = active_users([raw]).get(raw) if raw else None
        # One request for the whole call: the provider's answers are
        # remembered on it per (scope, capability).
        viewer_request = request_for(user) if user is not None else _NOBODY
    ids = [int(k) for k in keys if k.isdigit()]
    rows = {str(p.pk): p for p in Post.objects.filter(pk__in=ids)}
    cards = {}
    for key in keys:
        post = rows.get(key)
        if not _card_visible(post, scope_key, viewer_request):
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
