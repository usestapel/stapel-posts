"""Post services: reads, create, edit, delete, lifecycle moves.

Every entry point takes the request: the scope provider answers per
request, and its answers are remembered on it (``services.access``).
Publication moves live in ``services.publication``, assignment in
``services.assignment``.
"""
from __future__ import annotations

import datetime
import logging
import re

from django.db import IntegrityError, transaction
from django.db.models import Case, F, IntegerField, Q, QuerySet, Value, When
from django.utils import timezone
from stapel_core.comm import mutate_and_emit

from ..errors import (
    ERR_400_BODY_TOO_LONG,
    ERR_400_CATEGORY_REQUIRED,
    ERR_400_CATEGORY_UNKNOWN,
    ERR_400_COVER_NOT_AN_IMAGE,
    ERR_400_EMPTY_POST,
    ERR_400_EXPIRES_IN_PAST,
    ERR_400_EXTRA_NOT_ALLOWED,
    ERR_400_EXTRA_REQUIRED,
    ERR_400_EXTRA_TOO_LARGE,
    ERR_400_IMAGE_REF_INVALID,
    ERR_400_NO_LIFECYCLE,
    ERR_400_NOTE_REQUIRED,
    ERR_400_REACH_INVALID,
    ERR_400_REACH_NOT_ALLOWED,
    ERR_400_STATUS_NOT_ALLOWED,
    ERR_400_TITLE_NOT_ALLOWED,
    ERR_400_TITLE_REQUIRED,
    ERR_400_TOO_MANY_IMAGES,
    ERR_400_UNKNOWN_KIND,
    ERR_409_CLIENT_KEY_REUSED,
    ERR_409_NOT_EDITABLE,
    ERR_409_STATE_CONFLICT,
    ERR_409_TRANSITION_NOT_ALLOWED,
)
from .. import hooks
from ..kinds import REACHES, Kind, UnknownKind, get_kind, kind_names
from ..models import IMAGE_REF_MAX_LENGTH, ContentStatus, HistoryAxis, Post, PostCounter, PostStateChange
from . import PostsError, audience, events, media
from .access import (
    READ_POST,
    REACH_SCOPE,
    STAGED_STATUSES,
    bypasses_audience,
    can_read_scope,
    can_see,
    forbidden,
    is_publisher,
    may_act,
    may_follow,
    may_moderate,
    may_publish_own,
    may_write,
    not_found,
    require_writer,
    effective_reach,
    may_change_reach,
    sees_all_of_kind,
    viewer_id,
)

logger = logging.getLogger(__name__)

#: An opaque CDN ref: ``<kind>/<hash>``.
IMAGE_REF = re.compile(r"^[a-z][a-z0-9_-]{0,31}/[A-Za-z0-9][A-Za-z0-9_.-]{0,200}$")
#: List orderings. ``newest`` pages by id anchor; the others by position.
ORDERINGS = ("newest", "published", "updated", "important", "attention")
EXPIRED_FILTERS = ("false", "true", "any")
#: Statuses a post may be created in.
CREATE_STATUSES = (ContentStatus.DRAFT, ContentStatus.PENDING_MODERATION, ContentStatus.PUBLISHED)
#: Statuses whose content may still be edited.
EDITABLE_STATUSES = (ContentStatus.DRAFT, ContentStatus.PENDING_MODERATION, ContentStatus.PUBLISHED,
                     ContentStatus.UNPUBLISHED)


def kind_or_400(name: str) -> Kind:
    try:
        return get_kind(name)
    except UnknownKind as exc:
        raise PostsError(400, ERR_400_UNKNOWN_KIND) from exc


# ── Reads ─────────────────────────────────────────────────────────────────


def _visible_q(request, scope_key: str, kind: Kind, viewer: str | None) -> Q:
    """Rows of ``kind`` the caller may see, every status but deleted: the
    SQL twin of :func:`~stapel_posts.services.access.can_see`."""
    own = Q(author_id=viewer) if viewer is not None else Q(pk__in=[])
    published = Q(status=ContentStatus.PUBLISHED)
    sees_all = sees_all_of_kind(request, scope_key, kind)
    if not sees_all and kind.read != READ_POST:
        published &= own
    else:
        if not sees_all:
            # A post kind: a row whose reach is not exactly "scope"
            # (unstamped included) is its author's and the processing side's.
            published &= own | Q(reach=REACH_SCOPE)
        if not bypasses_audience(request, scope_key, kind):
            keys = audience.member_keys(request, scope_key) if kind.audience else []
            published &= own | audience.visible_q(keys)
    staged = Q(status__in=STAGED_STATUSES)
    if not is_publisher(request, scope_key, kind):
        staged &= own
    blocked = Q(status=ContentStatus.BLOCKED)
    if not may_moderate(request, scope_key, kind):
        blocked &= own
    return Q(kind=kind.name) & (published | staged | blocked)


def listing(request, *, kinds=None, state: str = "", states=None, mine: bool = False,
            overdue: bool | None = None, statuses=None, categories=None,
            terminal: bool | None = None, expired: str = "false", assignee: str = "",
            q: str = "", ordering: str = "newest", finished: bool | None = None) -> QuerySet:
    """Posts of the caller's scope they may see, in ``ordering``.

    Defaults are the reader's feed: published, not expired. A ``read:
    author`` kind contributes only the caller's own posts unless they
    process, publish or moderate that kind, a ``read: post`` kind also its
    posts whose reach is ``scope``; an addressed post only reaches
    the audience it names (one resolver call per request, filtered in SQL).
    Rows of a kind no longer registered are not listed.
    """
    scope_key = _resolve_scope(request)
    if not can_read_scope(request, scope_key):
        raise forbidden()
    viewer = viewer_id(request)
    names = [k for k in (kinds or kind_names()) if k in kind_names()]
    visible = Q(pk__in=[])
    for name in names:
        visible |= _visible_q(request, scope_key, get_kind(name), viewer)
    statuses = [s for s in (statuses or [ContentStatus.PUBLISHED]) if s != ContentStatus.DELETED]
    qs = Post.objects.filter(scope_key=scope_key, status__in=statuses).filter(visible)
    wanted_states = [s for s in ([state] if state else []) + list(states or []) if s]
    if wanted_states:
        qs = qs.filter(state__in=wanted_states)
    if categories:
        qs = qs.filter(category__in=list(categories))
    if mine:
        qs = qs.filter(author_id=viewer or "")
    if overdue is not None:
        qs = _filter_overdue(qs, overdue)
    if terminal is not None:
        qs = qs.filter(_pairs_q(_terminal_pairs())) if terminal else qs.exclude(_pairs_q(_terminal_pairs()))
    if finished is not None:
        qs = qs.filter(_pairs_q(_finished_pairs())) if finished else qs.exclude(_pairs_q(_finished_pairs()))
    now = timezone.now()
    lapsed = Q(expires_at__isnull=False, expires_at__lte=now)
    if expired == "true":
        qs = qs.filter(lapsed)
    elif expired != "any":
        qs = qs.exclude(lapsed)
    if assignee:
        qs = qs.filter(assignee_id={"me": viewer or "-", "none": ""}.get(assignee, assignee))
    if q:
        qs = qs.filter(_search_q(q))
    return _order(qs, ordering, now)


def _search_q(text: str) -> Q:
    text = text.strip()
    number = text.lstrip("#№").strip()
    found = Q(title__icontains=text) | Q(body__icontains=text)
    if number.isdigit():
        found |= Q(scope_seq=int(number))
    return found


def _pairs_q(pairs) -> Q:
    out = Q(pk__in=[])
    for kind, state in pairs:
        out |= Q(kind=kind, state=state)
    return out


def _lifecycle_pairs(predicate) -> list[tuple[str, str]]:
    pairs = []
    for name in kind_names():
        lc = get_kind(name).lifecycle
        if lc:
            pairs += [(name, s) for s in lc.states if predicate(lc, s)]
    return pairs


def _terminal_pairs() -> list[tuple[str, str]]:
    return _lifecycle_pairs(lambda lc, s: lc.is_terminal(s))


def _finished_pairs() -> list[tuple[str, str]]:
    return _lifecycle_pairs(lambda lc, s: lc.is_finished(s))


def _stopped_pairs() -> list[tuple[str, str]]:
    return _lifecycle_pairs(lambda lc, s: lc.stops_due(s))


def _initial_pairs() -> list[tuple[str, str]]:
    return _lifecycle_pairs(lambda lc, s: s == lc.initial)


def _filter_overdue(qs: QuerySet, overdue: bool) -> QuerySet:
    late = Q(due_at__lt=timezone.now()) & ~_pairs_q(_stopped_pairs())
    return qs.filter(late) if overdue else qs.exclude(late)


#: "Needs attention first" ranks (see ``attention_rank``).
RANK_OVERDUE, RANK_WAITING, RANK_OPEN, RANK_PAUSED, RANK_CLOSED = range(5)


#: The rank's name on the wire (``PostResponse.attention``), by rank.
ATTENTION_BUCKETS = ("overdue", "waiting", "open", "paused", "closed")


def attention_bucket(post, kind: Kind, now: datetime.datetime | None = None) -> str | None:
    """The :func:`attention_rank` of one post, by name; ``None`` for a kind
    without a lifecycle. The SQL ``Case`` and this function are one rule —
    a test holds them equal over every state."""
    lc = kind.lifecycle
    if lc is None:
        return None
    if lc.is_finished(post.state):
        rank = RANK_CLOSED
    elif lc.stops_due(post.state):
        rank = RANK_PAUSED
    elif post.due_at is not None and post.due_at < (now or timezone.now()):
        rank = RANK_OVERDUE
    elif post.state == lc.initial or not post.assignee_id:
        rank = RANK_WAITING
    else:
        rank = RANK_OPEN
    return ATTENTION_BUCKETS[rank]


def attention_rank(now: datetime.datetime) -> Case:
    """0 overdue (due passed, clock running) · 1 waiting for pickup (initial
    state or nobody assigned) · 2 other open · 3 paused (a ``stops_due``
    state: waiting on the author) · 4 finished (terminal or ``finished``)."""
    finished = _pairs_q(_finished_pairs())
    paused = _pairs_q(_stopped_pairs()) & ~finished
    return Case(
        When(finished, then=Value(RANK_CLOSED)),
        When(paused, then=Value(RANK_PAUSED)),
        When(Q(due_at__lt=now), then=Value(RANK_OVERDUE)),
        When(_pairs_q(_initial_pairs()) | Q(assignee_id=""), then=Value(RANK_WAITING)),
        default=Value(RANK_OPEN),
        output_field=IntegerField(),
    )


def _order(qs: QuerySet, ordering: str, now) -> QuerySet:
    if ordering == "published":
        return qs.order_by(F("published_at").desc(nulls_last=True), "-id")
    if ordering == "updated":
        return qs.order_by("-updated_at", "-id")
    if ordering == "important":
        return qs.order_by("-important", F("published_at").desc(nulls_last=True), "-id")
    if ordering == "attention":
        closed = Q(attention_rank=RANK_CLOSED)
        return qs.annotate(attention_rank=attention_rank(now)).annotate(
            _open_due=Case(When(closed, then=None), default=F("due_at")),
            _closed_at=Case(When(closed, then=F("state_changed_at")), default=None),
        ).order_by(
            "attention_rank", F("_open_due").asc(nulls_last=True),
            F("_closed_at").desc(nulls_last=True), "id",
        )
    return qs


def is_overdue(post, kind: Kind, now: datetime.datetime | None = None) -> bool:
    if post.due_at is None or kind.lifecycle is None or kind.lifecycle.stops_due(post.state):
        return False
    return post.due_at < (now or timezone.now())


def is_expired(post, now: datetime.datetime | None = None) -> bool:
    return post.expires_at is not None and post.expires_at <= (now or timezone.now())


def get_visible(request, post_id) -> tuple[Post, Kind]:
    post = Post.objects.filter(pk=post_id).first()
    if post is None:
        raise not_found()
    try:
        kind = get_kind(post.kind)
    except UnknownKind as exc:
        raise not_found() from exc
    if not can_see(request, post, kind):
        raise not_found()
    return post, kind


def history(request, post_id, *, axis: str = "") -> QuerySet:
    """Moves of a visible post. Publication moves (``axis="status"``) and
    their notes are editorial: only the author and the kind's publishers
    and moderators read them; everyone else gets the lifecycle moves."""
    post, kind = get_visible(request, post_id)
    rows = PostStateChange.objects.filter(post=post)
    if viewer_id(request) != str(post.author_id) and not is_publisher(request, post.scope_key, kind):
        rows = rows.exclude(axis=HistoryAxis.STATUS)
    if axis:
        rows = rows.filter(axis=axis)
    return rows.order_by("id")


def _resolve_scope(request) -> str:
    from ..scope import get_scope_provider

    return str(get_scope_provider().resolve(request) or "")


# ── Validation ────────────────────────────────────────────────────────────


def clean_images(refs) -> list[str]:
    from ..conf import posts_settings

    refs = list(refs or [])
    limit = int(posts_settings.MAX_IMAGES)
    if len(refs) > limit:
        raise PostsError(400, ERR_400_TOO_MANY_IMAGES, {"max": limit})
    for ref in refs:
        if not isinstance(ref, str) or len(ref) > IMAGE_REF_MAX_LENGTH or not IMAGE_REF.match(ref):
            raise PostsError(400, ERR_400_IMAGE_REF_INVALID, {"ref": str(ref)[:64]})
    return list(dict.fromkeys(refs))


def check_content(kind: Kind, title: str, body: str, images: list[str], cover: str,
                  category: str, *, complete: bool) -> None:
    """Shape rules always; completeness (title, category, non-empty) only
    for a post that leaves draft."""
    from ..conf import posts_settings

    limit = int(posts_settings.MAX_BODY_LENGTH)
    if len(body) > limit:
        raise PostsError(400, ERR_400_BODY_TOO_LONG, {"max": limit})
    if kind.title == "none" and title:
        raise PostsError(400, ERR_400_TITLE_NOT_ALLOWED)
    if cover and cover not in images:
        raise PostsError(400, ERR_400_COVER_NOT_AN_IMAGE)
    if category and category not in kind.categories:
        raise PostsError(400, ERR_400_CATEGORY_UNKNOWN, {"category": category[:64]})
    if not complete:
        return
    if kind.title == "required" and not title:
        raise PostsError(400, ERR_400_TITLE_REQUIRED)
    if kind.category_required and kind.categories and not category:
        raise PostsError(400, ERR_400_CATEGORY_REQUIRED)
    if not (title or body or images):
        raise PostsError(400, ERR_400_EMPTY_POST)


def check_post_complete(post, kind: Kind) -> None:
    check_content(kind, post.title, post.body, list(post.images or []), post.cover, post.category,
                  complete=True)


def _check_expiry(expires_at) -> None:
    if expires_at is not None and expires_at <= timezone.now():
        raise PostsError(400, ERR_400_EXPIRES_IN_PAST)


# ── Numbering ─────────────────────────────────────────────────────────────


def next_scope_seq(scope_key: str, kind: str) -> int:
    """The next number in (scope, kind). Call inside the creating transaction.

    The counter row is incremented in place: the UPDATE holds the row lock
    until the transaction ends, so concurrent creators queue on it and never
    read the same value. A rolled-back create rolls the counter back too; a
    deleted post leaves its number unused for good (gaps, never reuse). The
    first post of a pair races on the counter's unique key and the loser
    increments the winner's row.
    """
    rows = PostCounter.objects.filter(scope_key=scope_key, kind=kind)
    if not rows.update(value=F("value") + 1):
        try:
            with transaction.atomic():
                PostCounter.objects.create(scope_key=scope_key, kind=kind, value=1)
            return 1
        except IntegrityError:
            rows.update(value=F("value") + 1)
    return rows.values_list("value", flat=True).get()


def due_hours_for(scope_key: str, kind: Kind) -> float | None:
    """The lifecycle's ``due_hours``, overridden per scope by ``DUE_HOURS_FUNCTION``.

    An unreachable or failing override falls back to the lifecycle default
    (logged): a due time is a reminder, not a reason to refuse the post.
    """
    from stapel_core.comm import call, function_unreachable_reason

    from ..conf import posts_settings

    lc = kind.lifecycle
    default = lc.due_hours if lc else None
    name = str(posts_settings.DUE_HOURS_FUNCTION or "")
    if not lc or not name:
        return default
    if function_unreachable_reason(name):
        logger.warning("posts: %s unreachable; due_hours falls back to %s", name, default)
        return default
    try:
        reply = call(name, {"scope_key": scope_key, "kind": kind.name, "lifecycle": lc.name,
                            "due_hours": default})
    except Exception:  # noqa: BLE001
        logger.warning("posts: %s failed; due_hours falls back to %s", name, default, exc_info=True)
        return default
    value = reply.get("due_hours") if isinstance(reply, dict) else None
    if value is None:
        return None if isinstance(reply, dict) and "due_hours" in reply else default
    try:
        value = float(value)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else None


# ── Writes ────────────────────────────────────────────────────────────────


def _replay(author: str, kind: str, client_key: str, scope_key: str) -> Post | None:
    """The post an earlier create with ``client_key`` made in ``scope_key``.

    The key is unique per (author, kind) across scopes: a key first used in
    another scope answers 409 ``posts_client_key_reused`` and reveals
    nothing about that post."""
    if not client_key:
        return None
    post = Post.objects.filter(author_id=author, kind=kind, client_key=client_key).first()
    if post is None:
        return None
    if post.scope_key != scope_key:
        raise PostsError(409, ERR_409_CLIENT_KEY_REUSED)
    if post.status == ContentStatus.DELETED:
        raise not_found()
    return post


def _clean_extra(kind: Kind, extra) -> dict:
    from .. import hooks

    try:
        extra = hooks.check_extra(extra)
    except hooks.ExtraTooLarge as exc:
        from ..conf import posts_settings

        raise PostsError(400, ERR_400_EXTRA_TOO_LARGE, {"max": int(posts_settings.EXTRA_MAX_BYTES)}) from exc
    except TypeError as exc:
        raise PostsError(400, ERR_400_EXTRA_NOT_ALLOWED) from exc
    if extra and kind.extra == "none":
        raise PostsError(400, ERR_400_EXTRA_NOT_ALLOWED)
    if not extra and kind.extra == "required":
        raise PostsError(400, ERR_400_EXTRA_REQUIRED)
    return extra


def create_post(request, *, kind: str, title: str = "", body: str = "", images=None,
                cover: str = "", category: str = "", audience_keys=None, expires_at=None,
                important: bool = False, client_key: str = "",
                status: str = ContentStatus.PUBLISHED, extra=None, reach=None,
                images_vouched: bool = False) -> tuple[Post, bool]:
    """Create a post; ``(post, created)``. A replayed ``client_key`` returns
    the post it created first, unchanged, emits nothing and runs no hook; a
    key first used in another scope is 409 ``posts_client_key_reused``.
    ``reach`` (``scope`` | ``author``) is for a ``read: post`` kind only;
    absent, the kind's ``reach_default``.
    The images have to be the acting account's own uploads
    (``services.media.check_refs``). ``images_vouched`` is for server-side
    callers such as an import: the caller answers for the refs and
    nothing is asked. No request can set it.
    ``extra`` goes to the kind's ``create_hook`` inside the transaction and
    is not stored here (``hooks``)."""
    author = require_writer(request)
    policy = kind_or_400(kind)
    scope_key = _resolve_scope(request)
    if not may_write(request, scope_key, policy):
        raise forbidden()
    client_key = (client_key or "").strip()
    existing = _replay(author, policy.name, client_key, scope_key)
    if existing is not None:
        return existing, False
    reach = _create_reach(policy, reach)
    status = str(status or ContentStatus.PUBLISHED)
    if status not in CREATE_STATUSES:
        raise PostsError(400, ERR_400_STATUS_NOT_ALLOWED, {"status": status[:32]})
    if status == ContentStatus.DRAFT and not policy.drafts:
        raise PostsError(400, ERR_400_STATUS_NOT_ALLOWED, {"status": status})
    if status == ContentStatus.PENDING_MODERATION and not policy.premoderation:
        raise PostsError(400, ERR_400_STATUS_NOT_ALLOWED, {"status": status})
    if status == ContentStatus.PUBLISHED and not may_publish_own(request, scope_key, policy):
        raise forbidden()
    title, body = (title or "").strip(), body or ""
    refs = clean_images(images)
    cover, category = (cover or "").strip(), (category or "").strip()
    check_content(policy, title, body, refs, cover, category, complete=status != ContentStatus.DRAFT)
    _check_expiry(expires_at)
    keys = audience.validate(policy, scope_key, audience_keys)
    extra = _clean_extra(policy, extra)
    lc = policy.lifecycle
    due_hours = due_hours_for(scope_key, policy) if lc else None
    if not images_vouched:
        media.check_refs(refs, actor=author)
    try:
        with mutate_and_emit() as emit:
            post = Post.objects.create(
                scope_key=scope_key, kind=policy.name, author_id=author, title=title, body=body,
                images=refs, cover=cover, state=lc.initial if lc else "", status=status,
                category=category, audience=keys, expires_at=expires_at, important=bool(important),
                client_key=client_key, scope_seq=next_scope_seq(scope_key, policy.name), reach=reach,
            )
            audience.write_index(post, keys)
            PostStateChange.objects.create(post=post, axis=HistoryAxis.STATUS, from_state="",
                                           to_state=status, actor_id=author)
            if lc:
                PostStateChange.objects.create(post=post, from_state="", to_state=lc.initial, actor_id=author)
                post.state_changed_at = post.created_at
                if due_hours:
                    post.due_at = post.created_at + datetime.timedelta(hours=due_hours)
            if status == ContentStatus.PUBLISHED:
                post.published_at = post.created_at
            post.save(update_fields=["state_changed_at", "due_at", "published_at"])
            hooks.run_create_hook(post=post, kind=policy, extra=extra, request=request)
            emit(events.EVENT_POST_CREATED, events.post_created_payload(post, effective_reach(post, policy)), key=str(post.pk))
            if status == ContentStatus.PUBLISHED:
                emit(events.EVENT_POST_PUBLISHED, events.published_payload(post, author, first=True),
                     key=str(post.pk))
    except IntegrityError:
        existing = _replay(author, policy.name, client_key, scope_key)
        if existing is None:
            raise
        return existing, False
    if status == ContentStatus.PUBLISHED:
        events.announce_important(post, policy, author)
    return post, True


def _create_reach(kind: Kind, reach) -> str:
    """The reach stored on create: a ``read: post`` kind's chosen or default
    value; ``""`` for every other kind, which refuses one."""
    reach = str(reach or "").strip()
    if kind.read != READ_POST:
        if reach:
            raise PostsError(400, ERR_400_REACH_NOT_ALLOWED)
        return ""
    if not reach:
        return kind.reach_default
    if reach not in REACHES:
        raise PostsError(400, ERR_400_REACH_INVALID, {"reach": reach[:16]})
    return reach


def author_may_edit(post, kind: Kind, *, publishes_own: bool = True) -> bool:
    """Whether the author may edit ``post``. ``publishes_own`` is whether
    they may publish their own posts of the kind: in a premoderated kind an
    author who may not cannot change what is live, or the edit would skip
    the review."""
    if post.status not in EDITABLE_STATUSES or kind.author_edits == "never":
        return False
    if post.status != ContentStatus.PUBLISHED:
        return True
    if kind.premoderation and not publishes_own:
        return False
    if kind.author_edits == "initial":
        return kind.lifecycle is None or post.state == kind.lifecycle.initial
    return True


def _locked(request, post_id) -> tuple[Post, Kind]:
    post = Post.objects.select_for_update().filter(pk=post_id).first()
    if post is None:
        raise not_found()
    try:
        kind = get_kind(post.kind)
    except UnknownKind as exc:
        raise not_found() from exc
    if not can_see(request, post, kind):
        raise not_found()
    return post, kind


_UNSET = object()


def update_post(request, post_id, *, images_vouched: bool = False, **changes) -> Post:
    """Edit content and addressing. Published edits keep ``published_at``
    and announce nothing (no second notification). ``changes``: the keywords
    of :func:`_write_edit`. Images the post does not hold yet have to be the
    editor's own uploads; ``images_vouched`` as in :func:`create_post`."""
    actor = require_writer(request)
    answers: dict | None = None if images_vouched else {}
    while True:  # at most three passes: the second question covers every ref of the request
        try:
            return _write_edit(request, post_id, actor, answers, **changes)
        except media.NotAsked as missing:
            # The pass wrote nothing and its rollback let the row go: no
            # question to the CDN is asked while the post is locked.
            answers.update(media.answers_for(missing.refs, actor))


def _write_edit(request, post_id, actor, answers, *, title=None, body=None, images=None, cover=None,
                category=None, audience_keys=None, expires_at=_UNSET, important=None) -> Post:
    """One pass of :func:`update_post` under the row lock. Raises
    ``media.NotAsked``, before anything is written, when it adds refs that
    ``answers`` says nothing about; ``answers=None`` checks none."""
    with transaction.atomic():
        post, kind = _locked(request, post_id)
        is_author = actor == str(post.author_id)
        editor = may_moderate(request, post.scope_key, kind) or is_publisher(request, post.scope_key, kind)
        if not (is_author or editor):
            raise forbidden()
        if post.status not in EDITABLE_STATUSES:
            raise PostsError(409, ERR_409_NOT_EDITABLE)
        publishes_own = may_publish_own(request, post.scope_key, kind)
        if is_author and not editor and not author_may_edit(post, kind, publishes_own=publishes_own):
            raise PostsError(409, ERR_409_NOT_EDITABLE)
        new_title = post.title if title is None else (title or "").strip()
        new_body = post.body if body is None else (body or "")
        new_images = list(post.images or []) if images is None else clean_images(images)
        new_cover = post.cover if cover is None else (cover or "").strip()
        new_category = post.category if category is None else (category or "").strip()
        if images is not None and cover is None and new_cover not in new_images:
            new_cover = ""
        check_content(kind, new_title, new_body, new_images, new_cover, new_category,
                      complete=post.status != ContentStatus.DRAFT)
        if images is not None and answers is not None:
            media.check_refs(new_images, actor=actor, stored=[*(post.images or []), post.cover], answers=answers)
        fields = ["title", "body", "images", "cover", "category", "edited_at", "updated_at"]
        if expires_at is not _UNSET:
            _check_expiry(expires_at)
            post.expires_at = expires_at
            fields.append("expires_at")
        if important is not None:
            post.important = bool(important)
            fields.append("important")
        if audience_keys is not None:
            keys = audience.validate(kind, post.scope_key, audience_keys)
            post.audience = keys
            audience.write_index(post, keys)
            fields.append("audience")
        post.title, post.body, post.images, post.cover = new_title, new_body, new_images, new_cover
        post.category = new_category
        post.edited_at = timezone.now()
        post.save(update_fields=fields)
    return post


def may_delete(request, post, kind: Kind) -> bool:
    """A moderator, or the author while the kind's ``author_delete`` allows."""
    if post.status == ContentStatus.DELETED or not may_act(request):
        return False
    if may_moderate(request, post.scope_key, kind):
        return True
    return viewer_id(request) == str(post.author_id) and kind.author_may(kind.author_delete, post)


def delete_post(request, post_id) -> None:
    """Soft delete by the author or a holder of the kind's moderate capability."""
    actor = require_writer(request)
    with mutate_and_emit() as emit:
        post, kind = _locked(request, post_id)
        if not may_delete(request, post, kind):
            raise forbidden()
        post.status = ContentStatus.DELETED
        post.save(update_fields=["status", "updated_at"])
        emit(events.EVENT_POST_DELETED, events.post_deleted_payload(post, actor), key=str(post.pk))


def transition(request, post_id, *, to_state: str, note: str = "",
               from_state: str = "") -> PostStateChange | None:
    """Move a post along its lifecycle; one history row per move.

    ``from_state`` (optional) is the state the caller saw: a mismatch is a
    409 ``state_conflict`` carrying the current state. Asking for the state
    the post is already in is a no-op (``None``): a replayed request writes
    no second history row and emits nothing.
    """
    actor = require_writer(request)
    note = (note or "").strip()
    with mutate_and_emit() as emit:
        post, kind = _locked(request, post_id)
        lc = kind.lifecycle
        if lc is None:
            raise PostsError(400, ERR_400_NO_LIFECYCLE)
        if from_state and from_state != post.state:
            if post.state == to_state:
                return None
            raise PostsError(409, ERR_409_STATE_CONFLICT, {"state": post.state})
        rules = lc.rules_to(post.state, to_state)
        mine = [r for r in rules if may_follow(request, post, kind, r)]
        if post.state == to_state and post.status == ContentStatus.PUBLISHED:
            return None
        if rules and not mine:
            raise forbidden()
        if not rules or post.status != ContentStatus.PUBLISHED:
            if not any(may_follow(request, post, kind, r) for s in lc.transitions for r in lc.rules(s)):
                raise forbidden()
            raise PostsError(409, ERR_409_TRANSITION_NOT_ALLOWED,
                             {"from_state": post.state, "to_state": to_state})
        if not note and all(r.note == "required" for r in mine):
            raise PostsError(400, ERR_400_NOTE_REQUIRED)
        change = PostStateChange.objects.create(
            post=post, from_state=post.state, to_state=to_state, actor_id=actor, note=note,
        )
        post.state = to_state
        post.state_changed_at = change.created_at
        post.save(update_fields=["state", "state_changed_at", "updated_at"])
        emit(events.EVENT_STATE_CHANGED, events.state_changed_payload(post, change, via=events.VIA_TRANSITION),
             key=str(post.pk))
    notify_state_change(post, kind, change)
    return change


def notify_state_change(post, kind: Kind, change) -> None:
    """After commit: the kind's ``notify_state_change`` to the author, unless
    they moved the post themselves."""
    if change.actor_id == str(post.author_id):
        return
    events.notify_after_commit(kind.notify_state_change, post.author_id, {
        "post_id": str(post.pk),
        "title": post.title,
        "from_state": change.from_state,
        "to_state": change.to_state,
        "to_label": kind.lifecycle.label(change.to_state),
        "note": change.note,
        "post_url": events.post_url(post.pk),
    })


def set_reach(request, post_id, *, reach: str) -> PostStateChange | None:
    """Change who reads a post of a ``read: post`` kind: ``scope`` or
    ``author``. Who may is the kind's ``reach_change``. One history row
    (axis ``reach``) and one ``posts.post.reach_changed`` per real change;
    asking for the current effective reach is a no-op (``None``; an
    unstamped row is stamped silently)."""
    actor = require_writer(request)
    reach = str(reach or "").strip()
    with mutate_and_emit() as emit:
        post, kind = _locked(request, post_id)
        if kind.read != READ_POST:
            raise PostsError(400, ERR_400_REACH_NOT_ALLOWED)
        if reach not in REACHES:
            raise PostsError(400, ERR_400_REACH_INVALID, {"reach": reach[:16]})
        if not may_change_reach(request, post, kind, reach):
            raise forbidden()
        if effective_reach(post, kind) == reach:
            if post.reach != reach:
                # An unstamped row already reads as this value: stamp it,
                # nobody's access changes, so no history and no event.
                post.reach = reach
                post.save(update_fields=["reach"])
            return None
        change = PostStateChange.objects.create(
            post=post, axis=HistoryAxis.REACH, from_state=effective_reach(post, kind), to_state=reach,
            actor_id=actor,
        )
        post.reach = reach
        post.save(update_fields=["reach", "updated_at"])
        emit(events.EVENT_REACH_CHANGED, events.reach_changed_payload(post, change), key=str(post.pk))
    return change


def offered_moves(request, post, kind: Kind) -> list[tuple[str, str]]:
    """``[(to_state, note_policy)]`` THIS caller may take on ``post`` now —
    exactly what :func:`transition` accepts: a published post, past the
    write wall, by a rule the caller may follow. The note is ``required``
    only when every rule the caller could take to that state requires one
    (the check :func:`transition` makes)."""
    lc = kind.lifecycle
    if lc is None or post.status != ContentStatus.PUBLISHED or not may_act(request):
        return []
    mine: dict[str, list] = {}
    for rule in lc.rules(post.state):
        if rule.to != post.state and may_follow(request, post, kind, rule):
            mine.setdefault(rule.to, []).append(rule)
    return [(to, "required" if all(r.note == "required" for r in rules) else "optional")
            for to, rules in mine.items()]


def allowed_moves(request, post, kind: Kind) -> list[str]:
    """Lifecycle targets THIS caller may move ``post`` to."""
    return [to for to, _ in offered_moves(request, post, kind)]


__all__ = [
    "ATTENTION_BUCKETS", "CREATE_STATUSES", "EDITABLE_STATUSES", "EXPIRED_FILTERS", "IMAGE_REF",
    "ORDERINGS", "allowed_moves", "attention_bucket", "attention_rank", "author_may_edit",
    "check_content", "check_post_complete", "clean_images", "create_post", "delete_post",
    "due_hours_for", "get_visible", "history", "is_expired", "is_overdue", "kind_or_400", "listing", "may_delete",
    "next_scope_seq", "notify_state_change", "offered_moves", "set_reach", "transition", "update_post",
]
