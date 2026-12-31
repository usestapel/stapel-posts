"""Whose files a write adds to a post, asked of stapel-cdn over comm (``cdn.ownership``).

A ref is stored when the acting account uploaded it, or when the CDN provides it
for everybody (``shared``). Refs the post holds already pass without a question.
No answer is never a yes. A deployment without a CDN (:func:`cdn_configured`) has
nobody to ask: its writes are not checked.
"""
from __future__ import annotations

import logging
from typing import Iterable, Optional

from ..errors import ERR_403_IMAGE_NOT_OWNED, ERR_503_IMAGE_UNAVAILABLE
from . import PostsError

logger = logging.getLogger(__name__)

OWNERSHIP_FUNCTION = "cdn.ownership"

_CDN_FUNCTIONS = (OWNERSHIP_FUNCTION, "cdn.describe_many", "cdn.describe")
#: Transports whose wiring is on record here: the registry and FUNCTION_ROUTES.
_KNOWN_TRANSPORTS = frozenset({"inprocess", "http"})


def cdn_configured() -> bool:
    """Whether this deployment has a CDN, as far as its settings tell.

    Over ``inprocess`` and ``http``: one of the CDN's Functions is registered
    here or matched by ``FUNCTION_ROUTES``. A bus or a custom transport does its
    own addressing, so there it is ``True`` unless ``MEDIA_FUNCTION`` is ``""``.
    Nothing is called.
    """
    from stapel_core.comm import comm_setting, function_registry

    from ..conf import posts_settings

    if str(comm_setting("FUNCTION_TRANSPORT", "inprocess") or "") not in _KNOWN_TRANSPORTS:
        return bool(posts_settings.MEDIA_FUNCTION)
    routes = tuple(comm_setting("FUNCTION_ROUTES", {}) or {})
    registered = function_registry.names()
    return any(name in registered or name.startswith(routes) for name in _CDN_FUNCTIONS)


def _may_add(item) -> Optional[bool]:
    """What one item of the answer says; ``None`` when it does not say enough."""
    if not isinstance(item, dict) or not isinstance(item.get("exists"), bool):
        return None
    if not item["exists"]:
        return False
    if not isinstance(item.get("owned"), bool):
        return None
    return item["owned"] or item.get("shared") is True


def answers_for(refs: Iterable[str], actor: str) -> dict[str, Optional[bool]]:
    """Whether ``actor`` may add each of ``refs``; ``None``: no usable answer.

    One call: ``MAX_IMAGES`` is at most 100 (E003), the CDN's limit per call."""
    from stapel_core.comm import call

    refs = list(refs)
    try:
        answer = call(OWNERSHIP_FUNCTION, {"refs": refs, "owner_id": actor})
        items = {i.get("ref"): i for i in answer["items"] if isinstance(i, dict)}
    except Exception as exc:  # noqa: BLE001 — whatever failed, there is no answer
        logger.warning("posts: %s did not answer for %d ref(s) (%s)",
                       OWNERSHIP_FUNCTION, len(refs), type(exc).__name__)
        items = {}
    return {ref: _may_add(items.get(ref)) for ref in refs}


class NotAsked(Exception):
    """Refs a write adds and nobody has asked the CDN about yet."""

    def __init__(self, refs: list[str]):
        super().__init__(f"{len(refs)} ref(s) not asked about")
        self.refs = refs


def check_refs(refs: Iterable[str], *, actor: str, stored: Iterable[str] = (),
               answers: dict[str, Optional[bool]] | None = None) -> None:
    """Check the refs a write by ``actor`` adds.

    ``stored`` are the refs the post holds already. Raises 403
    ``posts_image_not_owned`` for a file of somebody else's or one the CDN does
    not have, 503 ``posts_image_unavailable`` without a complete answer.

    A caller that holds a row lock passes ``answers`` (:func:`answers_for`):
    then nothing is called here, and :class:`NotAsked` names what they lack.
    """
    refs = list(dict.fromkeys(refs))
    held = set(stored)
    new = [ref for ref in refs if ref not in held]
    if not new or not cdn_configured():
        return
    if answers is None:
        answers = answers_for(new, actor)
    elif any(ref not in answers for ref in new):
        # Asked before and still short: the post changed in between. Then about
        # every ref of the request, so that no later change needs another round.
        raise NotAsked([ref for ref in refs if ref not in answers] if answers else new)
    if any(answers[ref] is None for ref in new):
        raise PostsError(503, ERR_503_IMAGE_UNAVAILABLE)
    for ref in new:
        if not answers[ref]:
            raise PostsError(403, ERR_403_IMAGE_NOT_OWNED, {"ref": ref[:64]})


__all__ = ["NotAsked", "answers_for", "cdn_configured", "check_refs"]
