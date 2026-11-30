"""
Локалізація інтерфейсу бота (uk / en) за полем language у конфігу клану (/setup).
"""


def tr(lang, uk: str, en: str) -> str:
    return uk if (lang or "uk") == "uk" else en
