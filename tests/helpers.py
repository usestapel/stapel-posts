"""Shared helpers: URLs and the error envelope's key."""
V1 = "/posts/api/v1"


def key(response) -> str:
    return response.json().get("localizable_error", "")


def ids(response) -> list[int]:
    return [item["id"] for item in response.json()["items"]]


def emitted_event_names() -> list[str]:
    """Every fact this package emits: one schema per name in
    ``schemas/emits/``, so a new event is captured without editing a list."""
    from pathlib import Path

    names = sorted(p.stem for p in (Path(__file__).resolve().parent.parent / "schemas" / "emits").glob("*.json"))
    assert names, "no emit schemas found"
    return names
