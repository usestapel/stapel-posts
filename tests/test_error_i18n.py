"""Localized error catalogs (``translations/errors.<lang>.json``) + reference.

The convention of stapel-profiles: the en canon is the registry
(``errors.py`` → ``docs/errors.json``); every target language ships a flat
``translations/errors.<lang>.json`` with the shared ``translations/.state.json``
provenance sidecar, and ``docs/errors.<lang>.md`` is the per-language error
reference. :func:`check_translation_catalogs` gates coverage, staleness,
placeholders and byte stability. Core-owned keys are core's to translate and
never copied here.

The strings are machine translations kept in :data:`_MACHINE` (``origin:
llm``), so the catalog regenerates deterministically without a live model.
Adding a language: append it to :data:`LANGUAGES`, add its table, regenerate.

Regenerate after adding/changing an error key or a translation:

    STAPEL_REGEN_ERROR_I18N=1 python -m pytest tests/test_error_i18n.py::test_regen

then commit ``translations/`` + ``docs/errors.<lang>.md``. Without the env
var the same module is the CI gate.
"""
import io
import os
import tomllib
from pathlib import Path

import pytest
from django.core.management import call_command
from stapel_core.i18n import (
    check_translation_catalogs,
    source_texts,
    summarize,
    translate_catalog,
)
from stapel_core.i18n.catalogs import load_catalog_file

REPO = Path(__file__).resolve().parent.parent
TRANSLATIONS = REPO / "translations"
DOCS = REPO / "docs"
THIS_PACKAGE = "stapel_posts"
LANGUAGES = ["en", "ru", "es"]
TARGET_LANGUAGES = [lang for lang in LANGUAGES if lang != "en"]

_MACHINE_RU = {
    "error.400.posts_image_ref_invalid": "Это изображение не является корректной ссылкой на загрузку",
    "error.400.posts_too_many_images": "К посту можно прикрепить не более {max} изображений",
    "error.400.posts_cover_not_an_image": "Обложка должна быть одним из изображений поста",
    "error.400.posts_body_too_long": "Текст длиннее {max} символов",
    "error.400.posts_title_required": "Для этого вида поста нужен заголовок",
    "error.400.posts_title_not_allowed": "У этого вида поста нет заголовка",
    "error.400.posts_empty_post": "Посту нужен заголовок, текст или хотя бы одно изображение",
    "error.400.posts_unknown_kind": "Неизвестный вид поста",
    "error.400.posts_no_lifecycle": "У этого вида поста нет статуса, который можно изменить",
    "error.403.posts_write_requires_account": "Войдите, чтобы публиковать",
    "error.403.posts_forbidden": "Здесь вам это недоступно",
    "error.404.posts_post_not_found": "Пост не найден",
    "error.409.posts_transition_not_allowed": "Статус нельзя изменить с {from_state} на {to_state}",
    "error.409.posts_not_editable": "Этот пост больше нельзя редактировать",
    "error.503.posts_discussion_unavailable": "Обсуждение временно недоступно, попробуйте чуть позже",
    "error.400.posts_category_required": "Выберите категорию",
    "error.400.posts_category_unknown": "Неизвестная категория {category}",
    "error.400.posts_audience_not_allowed": "Этот вид поста нельзя адресовать группе",
    "error.400.posts_audience_invalid": "Неизвестные получатели: {keys}",
    "error.400.posts_expires_in_past": "Дата актуальности должна быть в будущем",
    "error.400.posts_status_not_allowed": "Пост этого вида нельзя сохранить как {status}",
    "error.400.posts_note_required": "Укажите причину изменения",
    "error.400.posts_assignee_invalid": "Этого человека нельзя назначить здесь",
    "error.409.posts_status_move_not_allowed": "Публикацию нельзя перевести из {from_status} в {to_status}",
    "error.409.posts_state_conflict": "Статус уже изменился, сейчас он {state}",
    "error.403.posts_image_not_owned": "Прикрепите файлы, которые загрузили вы сами",
    "error.503.posts_image_unavailable": "Сейчас нельзя проверить файлы, попробуйте чуть позже",
    "error.503.posts_audience_unavailable": "Сейчас нельзя проверить получателей, попробуйте чуть позже",
    "error.503.posts_assignee_unverifiable": "Сейчас нельзя проверить исполнителя, попробуйте чуть позже",
    "error.409.posts_not_assignable": "Назначить исполнителя можно только опубликованному посту",
    "error.503.posts_assignees_unavailable": "Список тех, кого можно назначить, здесь недоступен",
    "error.400.posts_extra_not_allowed": "Для такого поста дополнительные данные не принимаются",
    "error.400.posts_extra_required": "Для такого поста нужны дополнительные данные",
    "error.400.posts_extra_too_large": "Дополнительные данные больше {max} байт",
    "error.409.posts_client_key_reused": "Этот ключ запроса уже использован в другом месте, отправьте новый",
    "error.400.posts_reach_invalid": "Выберите, кто читает пост: всё пространство или только те, кто его обрабатывает",
    "error.400.posts_reach_not_allowed": "Для этого вида поста круг читателей не выбирается отдельно",
}

_MACHINE_ES = {
    "error.400.posts_image_ref_invalid": "Esta imagen no es una referencia de subida válida",
    "error.400.posts_too_many_images": "Una publicación admite como máximo {max} imágenes",
    "error.400.posts_cover_not_an_image": "La portada debe ser una de las imágenes de la publicación",
    "error.400.posts_body_too_long": "El texto supera los {max} caracteres",
    "error.400.posts_title_required": "Este tipo de publicación necesita un título",
    "error.400.posts_title_not_allowed": "Este tipo de publicación no lleva título",
    "error.400.posts_empty_post": "Una publicación necesita un título, un texto o al menos una imagen",
    "error.400.posts_unknown_kind": "Tipo de publicación desconocido",
    "error.400.posts_no_lifecycle": "Este tipo de publicación no tiene un estado que cambiar",
    "error.403.posts_write_requires_account": "Inicia sesión para publicar",
    "error.403.posts_forbidden": "No puedes hacer esto aquí",
    "error.404.posts_post_not_found": "Publicación no encontrada",
    "error.409.posts_transition_not_allowed": "El estado no puede pasar de {from_state} a {to_state}",
    "error.409.posts_not_editable": "Esta publicación ya no se puede editar",
    "error.503.posts_discussion_unavailable": "El debate no está disponible por el momento; inténtalo de nuevo en breve",
    "error.400.posts_category_required": "Elige una categoría",
    "error.400.posts_category_unknown": "Categoría desconocida {category}",
    "error.400.posts_audience_not_allowed": "Este tipo de publicación no se puede dirigir a un grupo",
    "error.400.posts_audience_invalid": "Destinatarios desconocidos: {keys}",
    "error.400.posts_expires_in_past": "La fecha de vigencia debe estar en el futuro",
    "error.400.posts_status_not_allowed": "Una publicación de este tipo no se puede guardar como {status}",
    "error.400.posts_note_required": "Indica el motivo del cambio",
    "error.400.posts_assignee_invalid": "Esta persona no se puede asignar aquí",
    "error.409.posts_status_move_not_allowed": "La publicación no puede pasar de {from_status} a {to_status}",
    "error.409.posts_state_conflict": "El estado ha cambiado entretanto; ahora es {state}",
    "error.403.posts_image_not_owned": "Adjunta archivos que hayas subido tú",
    "error.503.posts_image_unavailable": "Ahora no se pueden comprobar los archivos; inténtalo en breve",
    "error.503.posts_audience_unavailable": "Ahora no se pueden comprobar los destinatarios; inténtalo en breve",
    "error.503.posts_assignee_unverifiable": "Ahora no se puede comprobar el responsable; inténtalo en breve",
    "error.409.posts_not_assignable": "Solo se puede asignar una publicación ya publicada",
    "error.503.posts_assignees_unavailable": "La lista de personas asignables no está disponible aquí",
    "error.400.posts_extra_not_allowed": "Este tipo de publicación no admite datos adicionales",
    "error.400.posts_extra_required": "Este tipo de publicación necesita datos adicionales",
    "error.400.posts_extra_too_large": "Los datos adicionales superan los {max} bytes",
    "error.409.posts_client_key_reused": "Esta clave de solicitud ya se usó en otro lugar; envía una nueva",
    "error.400.posts_reach_invalid": "Elige quién lee la publicación: todo el espacio o solo quienes la gestionan",
    "error.400.posts_reach_not_allowed": "En este tipo de publicación no se elige quién la lee",
}

_MACHINE = {"ru": _MACHINE_RU, "es": _MACHINE_ES}


class _DictTranslator:
    """Offline translator seam — returns fixed machine translations by key."""

    def __init__(self, table):
        self._table = table

    def translate(self, entries, source_language, target_language):
        return {k: self._table[k] for k in entries if k in self._table}


def _regen(lang: str):
    return translate_catalog(
        "errors", lang, TRANSLATIONS,
        source_texts=source_texts("errors"),
        llm=True,
        translator=_DictTranslator(_MACHINE[lang]),
    )


def _owned() -> dict[str, str]:
    from stapel_core.i18n import owned_keys, source_owners

    return owned_keys(source_texts("errors"), source_owners("errors"), THIS_PACKAGE)


def test_regen(without_test_only_apps):
    """Regenerate (env-gated) or assert every catalog is a no-op regen (drift)."""
    if os.environ.get("STAPEL_REGEN_ERROR_I18N"):
        for lang in TARGET_LANGUAGES:
            result = _regen(lang)
            assert not result.missing, f"{lang}: still missing: {result.missing}"
        for lang in LANGUAGES:
            call_command("generate_error_docs", "--lang", lang,
                         "--out", str(DOCS), "--translations", str(TRANSLATIONS),
                         stdout=io.StringIO())
        return

    for lang in TARGET_LANGUAGES:
        path = TRANSLATIONS / f"errors.{lang}.json"
        before = path.read_bytes()
        _regen(lang)
        assert path.read_bytes() == before, (
            f"errors.{lang}.json drifted — run "
            f"STAPEL_REGEN_ERROR_I18N=1 pytest tests/test_error_i18n.py::test_regen"
        )


def test_catalog_gate_green():
    """Missing / stale / params / byte-stability / foreign: all zero."""
    issues = check_translation_catalogs(
        "errors", TRANSLATIONS,
        source_texts=source_texts("errors"),
        languages=LANGUAGES,
        owner=THIS_PACKAGE,
    )
    errors, _warnings = summarize(issues)
    blocking = [i for i in issues if i.level == "error"]
    assert not blocking, "\n".join(f"[{i.code}/{i.language}] {i.message}" for i in blocking)
    assert errors == 0


def test_every_language_covers_every_code_in_errors_py():
    from stapel_posts.errors import STAPEL_POSTS_ERRORS

    owned = _owned()
    assert set(owned) == set(STAPEL_POSTS_ERRORS), (
        "the loader does not attribute this module's registry to it"
    )
    for lang in TARGET_LANGUAGES:
        catalog = load_catalog_file(TRANSLATIONS / f"errors.{lang}.json")
        missing = sorted(set(STAPEL_POSTS_ERRORS) - set(catalog))
        assert not missing, f"{lang} catalog misses {missing}"
        empty = sorted(k for k, v in catalog.items() if not str(v).strip())
        assert not empty, f"{lang}: empty translation(s): {empty}"


@pytest.mark.parametrize("lang", TARGET_LANGUAGES)
def test_the_catalog_carries_nothing_but_owned_keys(lang):
    stray = sorted(set(load_catalog_file(TRANSLATIONS / f"errors.{lang}.json")) - set(_owned()))
    assert not stray, f"{lang}: not this module's keys: {stray}"


@pytest.mark.parametrize("lang", TARGET_LANGUAGES)
def test_translations_preserve_placeholders(lang):
    from stapel_core.i18n.domains import params_of

    canon = _owned()
    for key, text in load_catalog_file(TRANSLATIONS / f"errors.{lang}.json").items():
        assert set(params_of(text)) == set(params_of(canon[key])), f"{lang}: {key}"


def test_the_shipped_language_set_is_exactly_the_gated_one():
    shipped = {p.name for p in TRANSLATIONS.glob("errors.*.json")}
    assert shipped == {f"errors.{lang}.json" for lang in TARGET_LANGUAGES}


@pytest.fixture
def without_test_only_apps(monkeypatch):
    """The reference describes {posts + core}; the suite also installs stapel_cdn
    (the media-claim proofs run against the real CDN), whose codes are not ours."""
    from stapel_core.django.api import errors

    real = errors.build_error_registry
    monkeypatch.setattr(
        errors, "build_error_registry",
        lambda: [e for e in real() if e.get("owner") != "stapel_cdn"],
    )


def test_error_reference_matches_a_fresh_regeneration(tmp_path, without_test_only_apps):
    for lang in LANGUAGES:
        call_command("generate_error_docs", "--lang", lang, "--out", str(tmp_path),
                     "--translations", str(TRANSLATIONS), stdout=io.StringIO())
        assert (tmp_path / f"errors.{lang}.md").read_bytes() == \
            (DOCS / f"errors.{lang}.md").read_bytes(), (
                f"docs/errors.{lang}.md is stale — run "
                f"STAPEL_REGEN_ERROR_I18N=1 pytest tests/test_error_i18n.py::test_regen"
            )


def test_error_reference_has_no_en_fallback_rows():
    for lang in TARGET_LANGUAGES:
        assert "_(en)_" not in (DOCS / f"errors.{lang}.md").read_text(), (
            f"{lang} error reference has en-fallback rows — the catalog is incomplete"
        )


def test_the_wheel_ships_the_catalogue():
    """package-data must carry ``translations/*.json``, or no host reads it."""
    with open(REPO / "pyproject.toml", "rb") as handle:
        patterns = tomllib.load(handle)["tool"]["setuptools"]["package-data"]
    assert "translations/*.json" in patterns[THIS_PACKAGE]
