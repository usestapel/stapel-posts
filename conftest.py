def pytest_configure(config):
    from django.conf import settings

    if not settings.configured:
        from stapel_posts._codegen_settings import settings_kwargs

        settings.configure(**settings_kwargs(with_cdn=True))
        import django

        django.setup()

        from stapel_core.comm.schemas import autoload_schemas

        autoload_schemas()


import pytest  # noqa: E402
from stapel_core.testing import emit_outside_atomic_gate  # noqa: E402,F401


@pytest.fixture
def api_client():
    from rest_framework.test import APIClient

    return APIClient()


def _make_user(username, **extra):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(
        username=username, email=f"{username}@example.com", password="x", **extra
    )


@pytest.fixture
def user(db):
    return _make_user("alice")


@pytest.fixture
def other_user(db):
    return _make_user("bob")


@pytest.fixture
def guest(db):
    return _make_user("guest-1", is_anonymous=True)


@pytest.fixture
def staff(db):
    return _make_user("staff", is_staff=True)


@pytest.fixture
def client_for(api_client):
    def _client(u):
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(user=u)
        return c

    return _client


@pytest.fixture
def auth_client(client_for, user):
    return client_for(user)


@pytest.fixture
def space(settings):
    """One workspace ("ws-1") behind the tests' scope provider."""
    from stapel_posts.tests.fakes import Space

    settings.STAPEL_POSTS = {
        **getattr(settings, "STAPEL_POSTS", {}),
        "SCOPE_PROVIDER": "stapel_posts.tests.fakes.SpaceScope",
    }
    Space.reset()
    yield Space
    Space.reset()


@pytest.fixture
def chat():
    """The fake chat behind ``chat.open_subject_room``."""
    from stapel_posts.tests.fakes import FakeChat

    fake = FakeChat()
    fake.install()
    try:
        yield fake
    finally:
        fake.uninstall()


@pytest.fixture
def cards():
    """The fake profiles behind ``profiles.public_cards``."""
    from stapel_posts.tests.fakes import FakeCards

    fake = FakeCards()
    fake.install()
    try:
        yield fake
    finally:
        fake.uninstall()


@pytest.fixture(autouse=True)
def _clear_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def captured_events():
    """Collect every posts emit (each name in ``schemas/emits/``) delivered
    in-process."""
    from stapel_core.comm import action_registry, subscribe_action

    collected = []

    def _handler(event):
        collected.append(event)

    from stapel_posts.tests.helpers import emitted_event_names

    names = emitted_event_names()
    for name in names:
        subscribe_action(name, _handler)
    try:
        yield collected
    finally:
        for name in names:
            handlers = action_registry._subscribers.get(name, [])
            if _handler in handlers:
                handlers.remove(_handler)


@pytest.fixture
def audience_fns(settings):
    """Fake host audience Functions, wired into STAPEL_POSTS."""
    from stapel_posts.tests.fakes import FakeAudienceRecipients, FakeAudienceResolver

    resolver = FakeAudienceResolver()
    recipients = FakeAudienceRecipients(resolver)
    resolver.install()
    recipients.install()
    settings.STAPEL_POSTS = {
        **getattr(settings, "STAPEL_POSTS", {}),
        "AUDIENCE_RESOLVER": resolver.name,
        "AUDIENCE_RECIPIENTS": recipients.name,
    }
    try:
        yield resolver, recipients
    finally:
        resolver.uninstall()
        recipients.uninstall()


@pytest.fixture
def without_cdn(monkeypatch):
    """A deployment without a CDN: none of its Functions is registered."""
    from stapel_core.comm import function_registry

    for table in (function_registry._providers, function_registry._schemas):
        for name in [n for n in table if n.startswith("cdn.")]:
            monkeypatch.delitem(table, name)
