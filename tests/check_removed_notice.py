"""«Бота вилучили з групи»: анонімний адмін — «Анонімний адмін групи», а не @GroupAnonymousBot (27.09.2026)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from clan_bot import connect_chats as c  # noqa: E402


class U:
    def __init__(self, uid, username=None, first="", last=""):
        self.id, self.username, self.first_name, self.last_name = uid, username, first, last


assert c._who(U(1087968824, "GroupAnonymousBot")) == "Анонімний адмін групи"
assert c._who(U(1087968824, "GroupAnonymousBot"), "en") == "An anonymous group admin"
assert c._who(U(5, "mc_ny")) == "@mc_ny"
assert c._who(U(6, None, "Андрій", "<b>")) == "Андрій &lt;b&gt;", "ім'я екранується"
print("вилучення бота: анонімний адмін підписаний по-людськи — ok")
