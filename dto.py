"""Dataclass DTOs — the API models of stapel-posts (never ORM instances).

Built only by the presenters (``presenters.py``); views never instantiate
them. Image objects are plain dicts in stapel-cdn's vocabulary
(``services.enrich.IMAGE_KEYS``).
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class AuthorCardDTO:
    """The author as a stranger sees them (profiles' public card)."""

    user_id: str
    display_name: str
    avatar: Optional[dict]


@dataclass
class StateDTO:
    """A lifecycle state: machine name, its i18n label key, whether it is
    terminal, whether the work is over (``finished``: a terminal state or
    one that may still be left, a reopen) and whether it stops the due clock
    (``stops_due``: waiting on someone the due time does not measure; a
    finished state stops it too)."""

    name: str
    label: str
    terminal: bool
    stops_due: bool = False
    finished: bool = False


@dataclass
class TransitionDTO(StateDTO):
    """A lifecycle move THIS viewer may take now: the target state plus its
    note policy (``required`` or ``optional``)."""

    note: str = "optional"


@dataclass
class CategoryDTO:
    """A kind's category: machine key and its i18n label key."""

    name: str
    label: str


@dataclass
class PostDTO:
    """A post as its viewer sees it.

    ``state`` is null for a kind without a lifecycle. ``transitions`` lists
    the states THIS viewer may move the post to, each with its note policy
    (empty when they may not move it); ``statuses`` the publication
    statuses they may move it to. ``attention`` is the server's "needs
    attention" bucket (null without a lifecycle). ``cover`` is the chosen
    main image, or null. ``replayed`` is only rendered by create.
    ``status_reason``/``status_note`` explain the current publication
    status to its author and publishers only (null/"" for everyone else);
    ``extra`` is the kind's ``extra_reader`` answer, or null. ``reach`` is
    who reads it (``scope`` | ``author``, the effective value) and
    ``reach_editable`` whether THIS viewer may change it now.
    """

    id: int
    kind: str
    scope_key: str
    author_id: str
    author: Optional[AuthorCardDTO]
    title: str
    body: str
    images: list[dict]
    cover: Optional[dict]
    status: str
    state: Optional[StateDTO]
    state_changed_at: Optional[datetime.datetime]
    due_at: Optional[datetime.datetime]
    overdue: bool
    created_at: datetime.datetime
    edited_at: Optional[datetime.datetime]
    editable: bool
    deletable: bool
    discussable: bool
    transitions: list[TransitionDTO] = field(default_factory=list)
    category: Optional[CategoryDTO] = None
    audience: list[str] = field(default_factory=list)
    published_at: Optional[datetime.datetime] = None
    expires_at: Optional[datetime.datetime] = None
    expired: bool = False
    important: bool = False
    scope_seq: Optional[int] = None
    assignee_id: str = ""
    assignee: Optional[AuthorCardDTO] = None
    assignable: bool = False
    updated_at: Optional[datetime.datetime] = None
    statuses: list[str] = field(default_factory=list)
    attention: Optional[str] = None
    replayed: bool = False
    status_reason: Optional[str] = None
    status_note: str = ""
    extra: Optional[dict] = None
    reach: str = "scope"
    reach_editable: bool = False


@dataclass
class StateChangeDTO:
    """One move in a post's lifecycle history."""

    id: int
    from_state: Optional[StateDTO]
    to_state: StateDTO
    actor_id: str
    actor: Optional[AuthorCardDTO]
    note: str
    created_at: datetime.datetime
    axis: str = "state"


@dataclass
class AssignmentDTO:
    """One (re)assignment of a post."""

    id: int
    assignee_id: str
    assignee: Optional[AuthorCardDTO]
    previous_assignee_id: str
    actor_id: str
    actor: Optional[AuthorCardDTO]
    note: str
    created_at: datetime.datetime


@dataclass
class AssigneeCandidatesDTO:
    """Users THIS viewer may assign a post to, as cards."""

    items: list[AuthorCardDTO]
    has_more: bool


@dataclass
class LifecycleDTO:
    """A kind's lifecycle as a client renders filters and badges."""

    name: str
    initial: str
    states: list[StateDTO]


@dataclass
class KindDTO:
    """A kind as THIS viewer may use it."""

    name: str
    title: str
    categories: list[CategoryDTO]
    category_required: bool
    drafts: bool
    premoderation: bool
    audience: bool
    discussion: bool
    lifecycle: Optional[LifecycleDTO]
    can_write: bool
    can_publish: bool
    can_assign: bool
    extra: str = "none"
    read: str = "scope"
    reach_default: str = "scope"
    author_changes_reach: bool = False
