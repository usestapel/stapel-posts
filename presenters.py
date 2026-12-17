"""Presenters for stapel-posts — the DTO-building layer (§55).

Views never instantiate a ``dto.py`` dataclass (SWAP002) nor import a
concrete presenter (SWAP001); they resolve one through ``get_presenter`` so
a host can swap the presentation via ``STAPEL_SWAP`` without forking.

A page is presented in one go: one cards call and one media call for the
whole page, never one per row.
"""
from __future__ import annotations

from stapel_core.django.swappable import declare_swap, get_presenter

from .dto import (
    AssigneeCandidatesDTO,
    AssignmentDTO,
    AuthorCardDTO,
    CategoryDTO,
    KindDTO,
    LifecycleDTO,
    PostDTO,
    StateChangeDTO,
    StateDTO,
    TransitionDTO,
)

POST_PRESENTER_KEY = "STAPEL_POSTS_POST_PRESENTER"
STATE_CHANGE_PRESENTER_KEY = "STAPEL_POSTS_STATE_CHANGE_PRESENTER"
DEFAULT_POST_PRESENTER = "stapel_posts.presenters.PostPresenter"
DEFAULT_STATE_CHANGE_PRESENTER = "stapel_posts.presenters.StateChangePresenter"
ASSIGNMENT_PRESENTER_KEY = "STAPEL_POSTS_ASSIGNMENT_PRESENTER"
KIND_PRESENTER_KEY = "STAPEL_POSTS_KIND_PRESENTER"
DEFAULT_ASSIGNMENT_PRESENTER = "stapel_posts.presenters.AssignmentPresenter"
DEFAULT_KIND_PRESENTER = "stapel_posts.presenters.KindPresenter"

declare_swap(POST_PRESENTER_KEY, DEFAULT_POST_PRESENTER)
declare_swap(STATE_CHANGE_PRESENTER_KEY, DEFAULT_STATE_CHANGE_PRESENTER)
declare_swap(ASSIGNMENT_PRESENTER_KEY, DEFAULT_ASSIGNMENT_PRESENTER)
declare_swap(KIND_PRESENTER_KEY, DEFAULT_KIND_PRESENTER)


def _card(cards: dict, user_id: str) -> AuthorCardDTO | None:
    card = cards.get(str(user_id))
    if card is None:
        return None
    return AuthorCardDTO(user_id=card["user_id"], display_name=card["display_name"], avatar=card["avatar"])


def _state(lifecycle, name: str) -> StateDTO | None:
    if lifecycle is None or not name:
        return None
    return StateDTO(name=name, label=lifecycle.label(name), terminal=lifecycle.is_terminal(name),
                    stops_due=lifecycle.stops_due(name), finished=lifecycle.is_finished(name))


def _transition(lifecycle, name: str, note: str) -> TransitionDTO:
    return TransitionDTO(name=name, label=lifecycle.label(name), terminal=lifecycle.is_terminal(name),
                         stops_due=lifecycle.stops_due(name), finished=lifecycle.is_finished(name), note=note)


def _status(name: str) -> StateDTO | None:
    if not name:
        return None
    return StateDTO(name=name, label="", terminal=name == "deleted")


def _reach(name: str) -> StateDTO | None:
    if not name:
        return None
    return StateDTO(name=name, label="", terminal=False)


def _category(kind, key: str) -> CategoryDTO | None:
    if not key:
        return None
    return CategoryDTO(name=key, label=kind.category_label(key))


class PostPresenter:
    """Posts -> PostDTOs for one request's viewer.

    ``actions=False`` (keyword, per call) skips every offered action:
    ``transitions`` and ``statuses`` come back empty and ``editable``,
    ``deletable``, ``assignable`` and ``reach_editable`` false, and none of
    their capability checks runs. For a host that projects the post into a
    shape without them; the views always present with actions.
    """

    def present(self, post, request, *, actions: bool = True) -> PostDTO:
        return self.present_many([post], request, actions=actions)[0]

    def present_many(self, posts, request, *, actions: bool = True) -> list[PostDTO]:
        from django.utils import timezone

        from .kinds import UnknownKind, get_kind
        from .models import ContentStatus
        from .services.access import (
            effective_reach,
            is_publisher,
            may_act,
            may_change_reach,
            may_moderate,
            may_publish_own,
            viewer_id,
        )
        from .services.assignment import may_assign_post
        from .services.enrich import author_cards, image_objects
        from .services.posts import (
            EDITABLE_STATUSES,
            attention_bucket,
            author_may_edit,
            is_expired,
            is_overdue,
            offered_moves,
        )
        from .hooks import read_extra
        from .services.posts import may_delete
        from .services.publication import allowed_statuses, last_status_moves, status_reason

        posts = list(posts)
        viewer = viewer_id(request)
        acts = may_act(request)
        kinds = {}
        for name in {p.kind for p in posts}:
            try:
                kinds[name] = get_kind(name)
            except UnknownKind:
                pass
        extras = read_extra(posts, request, kinds)
        last_moves = last_status_moves([p for p in posts if p.kind in kinds])
        now = timezone.now()
        cards = author_cards([p.author_id for p in posts] + [p.assignee_id for p in posts if p.assignee_id])
        images = image_objects(ref for p in posts for ref in (p.images or []))
        out = []
        for post in posts:
            kind = kinds.get(post.kind)
            if kind is None:
                continue
            lc = kind.lifecycle
            last = last_moves.get(post.pk)
            is_author = viewer is not None and viewer == str(post.author_id)
            # The reason for a status reaches the author and the kind's
            # publishers only; asked only when there is a reason to show.
            reason = status_reason(post, last)
            if reason and not (is_author or is_publisher(request, post.scope_key, kind)):
                reason = None
            live = post.status == ContentStatus.PUBLISHED
            if actions:
                editor = may_moderate(request, post.scope_key, kind) or is_publisher(request, post.scope_key, kind)
                moves = offered_moves(request, post, kind)
                editable = acts and post.status in EDITABLE_STATUSES and (
                    (is_author and author_may_edit(
                        post, kind, publishes_own=may_publish_own(request, post.scope_key, kind)))
                    or editor)
                deletable = may_delete(request, post, kind)
                assignable = may_assign_post(request, post, kind)
                statuses = allowed_statuses(request, post, kind)
                reach_editable = may_change_reach(request, post, kind)
            else:
                moves, statuses = [], []
                editable = deletable = assignable = reach_editable = False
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
                editable=editable,
                deletable=deletable,
                discussable=live and kind.discussion,
                transitions=[_transition(lc, to, note) for to, note in moves],
                category=_category(kind, post.category),
                audience=list(post.audience or []),
                published_at=post.published_at,
                expires_at=post.expires_at,
                expired=is_expired(post, now),
                important=bool(post.important),
                scope_seq=post.scope_seq,
                assignee_id=post.assignee_id,
                assignee=_card(cards, post.assignee_id) if post.assignee_id else None,
                assignable=assignable,
                updated_at=post.updated_at,
                statuses=statuses,
                attention=attention_bucket(post, kind, now),
                status_reason=reason,
                status_note=(last.note if reason else ""),
                extra=extras.get(post.pk),
                reach=effective_reach(post, kind),
                reach_editable=reach_editable,
            ))
        return out


class StateChangePresenter:
    """History rows -> StateChangeDTOs."""

    def present_many(self, changes, lifecycle) -> list[StateChangeDTO]:
        from .services.enrich import author_cards

        changes = list(changes)
        cards = author_cards(c.actor_id for c in changes if c.actor_id)
        out = []
        for c in changes:
            if c.axis == "status":
                from_state, to_state = _status(c.from_state), _status(c.to_state)
            elif c.axis == "reach":
                from_state, to_state = _reach(c.from_state), _reach(c.to_state)
            else:
                from_state = _state(lifecycle, c.from_state)
                to_state = _state(lifecycle, c.to_state) or StateDTO(name=c.to_state, label="", terminal=False)
            out.append(StateChangeDTO(
                id=c.pk,
                from_state=from_state,
                to_state=to_state,
                actor_id=c.actor_id,
                actor=_card(cards, c.actor_id) if c.actor_id else None,
                note=c.note,
                created_at=c.created_at,
                axis=c.axis,
            ))
        return out


class AssignmentPresenter:
    """Assignment rows -> AssignmentDTOs."""

    def present_many(self, rows) -> list[AssignmentDTO]:
        from .services.enrich import author_cards

        rows = list(rows)
        cards = author_cards({u for r in rows for u in (r.assignee_id, r.actor_id) if u})
        return [
            AssignmentDTO(
                id=r.pk,
                assignee_id=r.assignee_id,
                assignee=_card(cards, r.assignee_id) if r.assignee_id else None,
                previous_assignee_id=r.previous_assignee_id,
                actor_id=r.actor_id,
                actor=_card(cards, r.actor_id) if r.actor_id else None,
                note=r.note,
                created_at=r.created_at,
            )
            for r in rows
        ]

    def present_candidates(self, user_ids, has_more: bool) -> AssigneeCandidatesDTO:
        """Assignable user ids -> cards (an id without a profile keeps an
        empty name), in the provider's order."""
        from .services.enrich import author_cards

        user_ids = [str(u) for u in user_ids]
        cards = author_cards(user_ids)
        return AssigneeCandidatesDTO(
            items=[_card(cards, u) or AuthorCardDTO(user_id=u, display_name="", avatar=None) for u in user_ids],
            has_more=bool(has_more),
        )


class KindPresenter:
    """Kinds -> KindDTOs for one request's viewer in its scope."""

    def present_many(self, kinds, request, scope_key: str) -> list[KindDTO]:
        from .kinds import ACTOR_AUTHOR
        from .services.access import is_publisher, may_assign, may_publish_own, may_write

        out = []
        for kind in kinds:
            lc = kind.lifecycle
            out.append(KindDTO(
                name=kind.name,
                title=kind.title,
                categories=[_category(kind, key) for key in kind.categories],
                category_required=kind.category_required,
                drafts=kind.drafts,
                premoderation=kind.premoderation,
                audience=kind.audience,
                discussion=kind.discussion,
                lifecycle=LifecycleDTO(
                    name=lc.name, initial=lc.initial, states=[_state(lc, s) for s in lc.states],
                ) if lc else None,
                can_write=may_write(request, scope_key, kind),
                can_publish=may_publish_own(request, scope_key, kind) or is_publisher(request, scope_key, kind),
                can_assign=may_assign(request, scope_key, kind),
                extra=kind.extra,
                read=kind.read,
                reach_default=(kind.reach_default if kind.read == "post"
                               else "author" if kind.read == "author" else "scope"),
                author_changes_reach=kind.read == "post" and ACTOR_AUTHOR in kind.reach_change,
            ))
        return out


def get_post_presenter() -> type:
    return get_presenter(POST_PRESENTER_KEY, default=DEFAULT_POST_PRESENTER)


def get_state_change_presenter() -> type:
    return get_presenter(STATE_CHANGE_PRESENTER_KEY, default=DEFAULT_STATE_CHANGE_PRESENTER)


def get_assignment_presenter() -> type:
    return get_presenter(ASSIGNMENT_PRESENTER_KEY, default=DEFAULT_ASSIGNMENT_PRESENTER)


def get_kind_presenter() -> type:
    return get_presenter(KIND_PRESENTER_KEY, default=DEFAULT_KIND_PRESENTER)


__all__ = [
    "ASSIGNMENT_PRESENTER_KEY", "KIND_PRESENTER_KEY", "POST_PRESENTER_KEY", "STATE_CHANGE_PRESENTER_KEY",
    "AssignmentPresenter", "KindPresenter", "PostPresenter", "StateChangePresenter",
    "get_assignment_presenter", "get_kind_presenter", "get_post_presenter", "get_state_change_presenter",
]
