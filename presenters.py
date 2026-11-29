"""Presenters for stapel-posts — the DTO-building layer (§55).

Views never instantiate a ``dto.py`` dataclass (SWAP002) nor import a
concrete presenter (SWAP001); they resolve one through ``get_presenter`` so
a host can swap the presentation via ``STAPEL_SWAP`` without forking.

A page is presented in one go: one cards call and one media call for the
whole page, never one per row.
"""
from __future__ import annotations

from stapel_core.django.swappable import declare_swap, get_presenter

from .dto import AuthorCardDTO, PostDTO, StateChangeDTO, StateDTO

POST_PRESENTER_KEY = "STAPEL_POSTS_POST_PRESENTER"
STATE_CHANGE_PRESENTER_KEY = "STAPEL_POSTS_STATE_CHANGE_PRESENTER"
DEFAULT_POST_PRESENTER = "stapel_posts.presenters.PostPresenter"
DEFAULT_STATE_CHANGE_PRESENTER = "stapel_posts.presenters.StateChangePresenter"

declare_swap(POST_PRESENTER_KEY, DEFAULT_POST_PRESENTER)
declare_swap(STATE_CHANGE_PRESENTER_KEY, DEFAULT_STATE_CHANGE_PRESENTER)


def _card(cards: dict, user_id: str) -> AuthorCardDTO | None:
    card = cards.get(str(user_id))
    if card is None:
        return None
    return AuthorCardDTO(user_id=card["user_id"], display_name=card["display_name"], avatar=card["avatar"])


def _state(lifecycle, name: str) -> StateDTO | None:
    if lifecycle is None or not name:
        return None
    return StateDTO(name=name, label=lifecycle.label(name), terminal=lifecycle.is_terminal(name))


class PostPresenter:
    """Posts -> PostDTOs for one request's viewer."""

    def present(self, post, request) -> PostDTO:
        return self.present_many([post], request)[0]

    def present_many(self, posts, request) -> list[PostDTO]:
        from django.utils import timezone

        from .kinds import UnknownKind, get_kind
        from .models import ContentStatus
        from .services.access import may_moderate, may_transition, viewer_id
        from .services.enrich import author_cards, image_objects
        from .services.posts import author_may_edit, is_overdue

        posts = list(posts)
        viewer = viewer_id(request)
        now = timezone.now()
        cards = author_cards(p.author_id for p in posts)
        images = image_objects(ref for p in posts for ref in (p.images or []))
        out = []
        for post in posts:
            try:
                kind = get_kind(post.kind)
            except UnknownKind:
                continue
            lc = kind.lifecycle
            is_author = viewer is not None and viewer == str(post.author_id)
            moderator = may_moderate(request, post.scope_key, kind)
            live = post.status == ContentStatus.PUBLISHED
            moves = lc.allowed(post.state) if lc and live and may_transition(request, post.scope_key, kind) else []
            out.append(PostDTO(
                id=post.pk,
                kind=post.kind,
                scope_key=post.scope_key,
                author_id=str(post.author_id),
                author=_card(cards, post.author_id),
                title=post.title,
                body=post.body,
                images=[images[ref] for ref in (post.images or []) if ref in images],
                cover=images.get(post.cover) if post.cover else None,
                status=post.status,
                state=_state(lc, post.state),
                state_changed_at=post.state_changed_at,
                due_at=post.due_at,
                overdue=is_overdue(post, kind, now),
                created_at=post.created_at,
                edited_at=post.edited_at,
                editable=live and ((is_author and author_may_edit(post, kind)) or moderator),
                deletable=post.status != ContentStatus.DELETED and (is_author or moderator),
                discussable=live and kind.discussion,
                transitions=[_state(lc, s) for s in moves],
            ))
        return out


class StateChangePresenter:
    """History rows -> StateChangeDTOs."""

    def present_many(self, changes, lifecycle) -> list[StateChangeDTO]:
        from .services.enrich import author_cards

        changes = list(changes)
        cards = author_cards(c.actor_id for c in changes if c.actor_id)
        return [
            StateChangeDTO(
                id=c.pk,
                from_state=_state(lifecycle, c.from_state),
                to_state=_state(lifecycle, c.to_state) or StateDTO(name=c.to_state, label="", terminal=False),
                actor_id=c.actor_id,
                actor=_card(cards, c.actor_id) if c.actor_id else None,
                note=c.note,
                created_at=c.created_at,
            )
            for c in changes
        ]


def get_post_presenter() -> type:
    return get_presenter(POST_PRESENTER_KEY, default=DEFAULT_POST_PRESENTER)


def get_state_change_presenter() -> type:
    return get_presenter(STATE_CHANGE_PRESENTER_KEY, default=DEFAULT_STATE_CHANGE_PRESENTER)


__all__ = [
    "POST_PRESENTER_KEY", "STATE_CHANGE_PRESENTER_KEY", "PostPresenter", "StateChangePresenter",
    "get_post_presenter", "get_state_change_presenter",
]
