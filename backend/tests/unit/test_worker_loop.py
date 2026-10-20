"""T026 — one event loop per worker process, rebuilt when the process changes.

A prefork child inherits its parent's module state. If it kept the parent's loop and
engines it would share the parent's sockets, so a pid change must yield a new loop and
must forget the engines rather than close them. The pid is simulated; no process forks.
"""

from __future__ import annotations

import pytest

from src.workers import app as worker_app


async def _answer() -> int:
    return 42


def test_tasks_in_one_process_share_a_loop() -> None:
    assert worker_app.run(_answer()) == 42
    first = worker_app._loop
    assert worker_app.run(_answer()) == 42
    assert worker_app._loop is first


def test_a_new_process_gets_a_new_loop_and_forgets_engines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker_app.run(_answer())
    parent_loop = worker_app._loop
    forgotten: list[bool] = []
    monkeypatch.setattr("src.core.db.forget_engines", lambda: forgotten.append(True))
    monkeypatch.setattr(worker_app.os, "getpid", lambda: -1)

    assert worker_app.run(_answer()) == 42
    assert worker_app._loop is not parent_loop
    assert forgotten == [True]
