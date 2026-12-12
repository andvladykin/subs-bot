"""Тексты бота. Язык выбирается при развёртывании переменной BOT_LANG (en | ru)."""
from importlib import import_module


def load(lang: str) -> dict:
    lang = (lang or "en").lower()
    if lang not in ("en", "ru"):
        raise SystemExit(f"BOT_LANG={lang!r} не поддерживается: en | ru")
    return import_module(f"locales.{lang}").STRINGS
