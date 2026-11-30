"""
Пауза клану власником бота (погоджено 27.09.2026).

Навіщо: спам, зловживання, клан розпався, бот заважає в чаті — власник має швидко зупинити бота
в одному клані, не видаляючи ні клану, ні його налаштувань. «▶️ Відновити» повертає все як було.

Що зупиняє пауза: команди в чатах клану (у відповідь — одне коротке пояснення), автоперевірки,
захист, пост мети тижня, нагадування в приват, синхронізацію складу. Дані й налаштування лишаються.

ВАЖЛИВО: пауза — не інструмент стягнення плати. Бот безкоштовний (clan_bot/support.py), і зупиняти
клан за те, що він не підтримав автора, не можна: це перетворило б донат на плату за роботу бота,
яку забороняє Fan Content Policy Supercell. Причина паузи бачать соруки клану.

Стан — у конфігу клану: `conf["paused"] = {"ts", "by", "reason"}`.
"""
import time

from .templates_db import db

# Причини, з яких власник обирає кнопкою. Ключ → (uk, en).
REASONS = {
    "abuse": ("спам або зловживання ботом", "spam or abuse of the bot"),
    "inactive": ("клан неактивний або розпався", "the clan is inactive or disbanded"),
    "request": ("на прохання керівництва клану", "at the clan staff's request"),
    "other": ("технічні причини", "technical reasons"),
}


def _conf(conf_or_tag):
    if isinstance(conf_or_tag, dict):
        return conf_or_tag
    tag = str(conf_or_tag or "").strip().lstrip("#").upper()
    return (db.get("clans") or {}).get(tag) or {}


def is_paused(conf_or_tag):
    return bool(_conf(conf_or_tag).get("paused"))


def reason_text(conf_or_tag, lang):
    rec = _conf(conf_or_tag).get("paused") or {}
    pair = REASONS.get(rec.get("reason")) or REASONS["other"]
    return pair[1] if lang == "en" else pair[0]


def pause(tag, by, reason, now=None):
    """Призупинити. False — такого клану немає."""
    conf = _conf(tag)
    if not conf:
        return False
    conf["paused"] = {"ts": int(now or time.time()), "by": int(by),
                      "reason": reason if reason in REASONS else "other"}
    return True


def resume(tag):
    conf = _conf(tag)
    if not conf or not conf.get("paused"):
        return False
    conf.pop("paused", None)
    return True


def chat_notice(conf_or_tag, lang, contact):
    """Що бачать у чаті клану на паузі."""
    why = reason_text(conf_or_tag, lang)
    if lang == "en":
        return f"⏸ The bot is paused in this clan by its author ({why}). Questions — {contact}."
    return f"⏸ Бот у цьому клані призупинено автором ({why}). Питання — {contact}."
