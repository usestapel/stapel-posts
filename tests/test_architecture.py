"""Posts never imports a sibling module — scope, cards, media and chat are asked by name."""
import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent
FORBIDDEN = ("stapel_profiles", "stapel_cdn", "stapel_moderation", "stapel_notifications",
             "stapel_social", "stapel_chat", "stapel_reviews", "stapel_realtime")


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module


def _sources():
    for path in PACKAGE.rglob("*.py"):
        rel = path.relative_to(PACKAGE).parts
        if rel[0] in ("tests", "build", "dist") or ".egg-info" in str(path):
            continue
        yield path


#: The one sanctioned exception: the optional moderation target registration
#: imports stapel-moderation's registry inside a function, after find_spec.
OPTIONAL = {"moderation.py": {"stapel_moderation"}}


def test_no_sibling_import_anywhere():
    offenders = [
        (str(path.relative_to(PACKAGE)), name)
        for path in _sources()
        for name in _imports(path)
        if name.split(".")[0] in FORBIDDEN
        and name.split(".")[0] not in OPTIONAL.get(str(path.relative_to(PACKAGE)), set())
    ]
    assert offenders == []


def test_the_optional_import_is_never_at_module_scope():
    tree = ast.parse((PACKAGE / "moderation.py").read_text(encoding="utf-8"))
    top = [n.module for n in tree.body if isinstance(n, ast.ImportFrom) and n.module]
    assert not [m for m in top if m.split(".")[0] in FORBIDDEN]


def test_the_scan_sees_the_package():
    """Inversion: the walk reaches the modules it claims to check."""
    names = {p.name for p in _sources()}
    assert {"models.py", "discussion.py", "views.py", "kinds.py"} <= names


def test_the_rule_fires_on_a_sibling_import(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from stapel_profiles.models import UserRelationship\n")
    assert list(_imports(bad)) == ["stapel_profiles.models"]
