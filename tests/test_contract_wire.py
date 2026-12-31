"""Every response body the committed schema declares is the body the views send.

The operation list is DERIVED from ``docs/schema.json``: an operation with a
declared JSON 2xx body and no recipe here fails loudly. Every body is
validated against its declared schema (OAS ``nullable`` honoured), in a
populated and an empty state where the read has one.
"""
import copy
import json
from pathlib import Path

import jsonschema
import pytest

from .factories import make_post

REPO = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((REPO / "docs" / "schema.json").read_text())
V1 = "/posts/api/v1"

#: These refs name no upload: a host without a CDN stores them unasked.
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("without_cdn")]


def _json_schema(node):
    if isinstance(node, list):
        return [_json_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    rebuilt = {k: _json_schema(v) for k, v in node.items() if k != "nullable"}
    if node.get("nullable"):
        return {"anyOf": [rebuilt, {"type": "null"}]}
    return rebuilt


def _validator(body_schema):
    root = copy.deepcopy(body_schema)
    root["components"] = copy.deepcopy(SCHEMA["components"])
    return jsonschema.Draft202012Validator(_json_schema(root))


def _operations():
    ops = []
    for path, methods in SCHEMA["paths"].items():
        for method, op in methods.items():
            for code, response in op.get("responses", {}).items():
                body = response.get("content", {}).get("application/json", {}).get("schema")
                if body is not None and code.startswith("2"):
                    ops.append((method.upper(), path, int(code), body))
    return sorted(ops, key=lambda o: (o[1], o[0], o[2]))


OPERATIONS = _operations()


KINDS = {"appeal": {"lifecycle": "appeal", "title": "required", "categories": ["a", "b"]},
         "bulletin": {"drafts": True, "premoderation": True, "publish_capability": "posts.process",
                      "audience": True, "title": "required"},
         "note": {"lifecycle": "appeal", "read": "post", "reach_default": "author", "reach_change": "author"}}
LIFECYCLES = {"appeal": {
    "initial": "new",
    "states": {"new": {"label": "s.new"}, "done": {"label": "s.done", "terminal": True}},
    "transitions": {"new": ["done"]},
    "transition_capability": "posts.process",
    "due_hours": 24,
}}


class Env:
    def __init__(self, client_for, user, other_user, space, cards, chat, settings):
        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "KINDS": KINDS, "LIFECYCLES": LIFECYCLES,
                                 "SCOPE_PROVIDER": "stapel_posts.tests.test_tracking.AssigningScope"}
        space.add(user, "posts.process")
        space.add(other_user)
        self.client_for, self.user, self.other = client_for, user, other_user
        self.client = client_for(user)
        cards.names[str(user.pk)] = "Alice"


def _populated(env):
    make_post(env.other)
    return make_post(env.user, title="t", images=["image/abc"], cover="image/abc")


def _appeal(env):
    r = env.client_for(env.other).post(f"{V1}/posts/", {"kind": "appeal", "title": "Яма"}, format="json")
    return r.json()["id"]


def r_list(env):
    empty = env.client.get(f"{V1}/posts/")
    _populated(env)
    _appeal(env)
    return [env.client.get(f"{V1}/posts/"), empty]


def r_create(env):
    return [env.client.post(f"{V1}/posts/", {"kind": "post", "body": "x", "images": ["image/a"]},
                            format="json")]


def r_detail(env):
    return [env.client.get(f"{V1}/posts/{_populated(env).pk}/"),
            env.client.get(f"{V1}/posts/{_appeal(env)}/")]


def r_patch(env):
    return [env.client.patch(f"{V1}/posts/{_populated(env).pk}/", {"body": "y"}, format="json")]


def r_transition(env):
    return [env.client.post(f"{V1}/posts/{_appeal(env)}/transition/", {"to_state": "done", "note": "ok"},
                            format="json")]


def r_history(env):
    post_id = _appeal(env)
    env.client.post(f"{V1}/posts/{post_id}/transition/", {"to_state": "done"}, format="json")
    return [env.client.get(f"{V1}/posts/{post_id}/history/"),
            env.client.get(f"{V1}/posts/{_populated(env).pk}/history/"),
            env.client.get(f"{V1}/posts/{_reached(env)[0]}/history/")]


def _reached(env):
    post_id = env.client.post(f"{V1}/posts/", {"kind": "note", "body": "n"}, format="json").json()["id"]
    return post_id, env.client.post(f"{V1}/posts/{post_id}/reach/", {"reach": "scope"}, format="json")


def r_reach(env):
    post_id, changed = _reached(env)
    return [changed, env.client.post(f"{V1}/posts/{post_id}/reach/", {"reach": "scope"}, format="json")]


def r_replay(env):
    payload = {"kind": "post", "body": "x", "client_key": "k-1"}
    env.client.post(f"{V1}/posts/", payload, format="json")
    return [env.client.post(f"{V1}/posts/", payload, format="json")]


def r_publication(env):
    draft = env.client.post(f"{V1}/posts/", {"kind": "bulletin", "status": "draft"}, format="json").json()
    env.client.patch(f"{V1}/posts/{draft['id']}/", {"title": "Notice"}, format="json")
    return [env.client.post(f"{V1}/posts/{draft['id']}/publication/", {"to_status": "published"},
                            format="json")]


def r_assign(env):
    return [env.client.post(f"{V1}/posts/{_appeal(env)}/assign/", {"assignee_id": str(env.user.pk)},
                            format="json")]


def r_assignments(env):
    post_id = _appeal(env)
    empty = env.client.get(f"{V1}/posts/{post_id}/assignments/")
    env.client.post(f"{V1}/posts/{post_id}/assign/", {"assignee_id": str(env.user.pk)}, format="json")
    return [env.client.get(f"{V1}/posts/{post_id}/assignments/"), empty]


def r_assignees(env):
    post_id = _appeal(env)
    return [env.client.get(f"{V1}/posts/{post_id}/assignees/"),
            env.client.get(f"{V1}/posts/{post_id}/assignees/?limit=1")]


def r_kinds(env):
    return [env.client.get(f"{V1}/posts/kinds/")]


def r_audience(env):
    from .fakes import FakeAudienceRecipients, FakeAudienceResolver

    resolver = FakeAudienceResolver()
    recipients = FakeAudienceRecipients(resolver)
    recipients.keys, recipients.everyone = {"g:1"}, {str(env.user.pk)}
    resolver.install()
    recipients.install()
    try:
        from django.conf import settings

        settings.STAPEL_POSTS = {**settings.STAPEL_POSTS, "AUDIENCE_RECIPIENTS": recipients.name}
        return [env.client.get(f"{V1}/posts/audience/?kind=bulletin&keys=g:1,g:2"),
                env.client.get(f"{V1}/posts/audience/?kind=bulletin")]
    finally:
        resolver.uninstall()
        recipients.uninstall()


def r_discussion(env):
    return [env.client.post(f"{V1}/posts/{_populated(env).pk}/discussion/")]


RECIPES = {
    ("GET", "/posts/api/v1/posts/", 200): r_list,
    ("POST", "/posts/api/v1/posts/", 201): r_create,
    ("GET", "/posts/api/v1/posts/{post_id}/", 200): r_detail,
    ("PATCH", "/posts/api/v1/posts/{post_id}/", 200): r_patch,
    ("POST", "/posts/api/v1/posts/{post_id}/transition/", 200): r_transition,
    ("GET", "/posts/api/v1/posts/{post_id}/history/", 200): r_history,
    ("POST", "/posts/api/v1/posts/{post_id}/discussion/", 200): r_discussion,
    ("POST", "/posts/api/v1/posts/", 200): r_replay,
    ("POST", "/posts/api/v1/posts/{post_id}/publication/", 200): r_publication,
    ("POST", "/posts/api/v1/posts/{post_id}/reach/", 200): r_reach,
    ("POST", "/posts/api/v1/posts/{post_id}/assign/", 200): r_assign,
    ("GET", "/posts/api/v1/posts/{post_id}/assignments/", 200): r_assignments,
    ("GET", "/posts/api/v1/posts/{post_id}/assignees/", 200): r_assignees,
    ("GET", "/posts/api/v1/posts/kinds/", 200): r_kinds,
    ("GET", "/posts/api/v1/posts/audience/", 200): r_audience,
}


def test_every_declared_body_has_a_recipe():
    declared = {(m, p, c) for m, p, c, _ in OPERATIONS}
    assert declared == set(RECIPES), declared ^ set(RECIPES)


@pytest.mark.parametrize("method,path,code,body", OPERATIONS, ids=[f"{m} {p} {c}" for m, p, c, _ in OPERATIONS])
def test_body_matches_schema(method, path, code, body, client_for, user, other_user, space, cards, chat,
                             settings):
    env = Env(client_for, user, other_user, space, cards, chat, settings)
    responses = RECIPES[(method, path, code)](env)
    validator = _validator(body)
    for response in responses:
        assert response.status_code == code, response.content
        errors = sorted(validator.iter_errors(response.json()), key=str)
        assert not errors, [e.message for e in errors]
