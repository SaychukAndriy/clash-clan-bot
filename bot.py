"""Запуск: py bot.py  або  run.bat  (з папки mybot1)"""
from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))


def _configure_console_utf8() -> None:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


_configure_console_utf8()


def _venv_python() -> str | None:
    if sys.platform == "win32":
        path = os.path.join(_ROOT, ".venv", "Scripts", "python.exe")
    else:
        path = os.path.join(_ROOT, ".venv", "bin", "python")
    return path if os.path.isfile(path) else None


def _reexec_in_project_venv() -> None:
    """Один процес бота: на Windows батьківський py.exe не лишається після Ctrl+C."""
    if os.environ.get("MYBOT1_VENV") == "1":
        return

    venv_python = _venv_python()
    if not venv_python:
        return

    here = os.path.normcase(os.path.abspath(sys.executable))
    there = os.path.normcase(os.path.abspath(venv_python))
    if here == there:
        os.environ["MYBOT1_VENV"] = "1"
        return

    script = os.path.abspath(__file__)
    argv = [venv_python, script, *sys.argv[1:]]
    env = os.environ.copy()
    env["MYBOT1_VENV"] = "1"

    if sys.platform == "win32":
        import subprocess

        try:
            rc = subprocess.call(argv, env=env)
        except KeyboardInterrupt:
            rc = 0
        os._exit(rc if rc is not None else 0)

    os.environ["MYBOT1_VENV"] = "1"
    os.execv(venv_python, argv)


_reexec_in_project_venv()

from clan_bot.__main__ import run

if __name__ == "__main__":
    run()
