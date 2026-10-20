"""T026 — the Celery app, and the one event loop each worker process runs on (research R2).

Every service this project has is async — the eligibility resolver is an async database
call — and Celery tasks are synchronous functions. Two ways to bridge that were measured
against each other in R2:

* `asyncio.run()` per task builds and disposes an event loop, and with it an engine and a
  connection pool, every time. asyncpg connections belong to the loop that created them,
  so nothing survives between tasks; on this project's Windows dev loop, a fresh
  connection has cost 21 seconds (PROJECT-LOG, 2026-10-17).
* **One loop per process, kept for the process's life**, and each task runs its coroutine
  on it. The pool survives across tasks. This is what `run()` does.

**The loop is created lazily and keyed on the process id.** Under the prefork pool, a
child inherits the parent's module state at fork; a loop or engine created in the parent
and used in a child shares sockets across processes. Recreating both whenever the pid
changes makes that impossible regardless of which pool, or which Celery signal, a
deployment uses — including `--pool=solo` on Windows, where no child exists.

**Delivery settings, and why the broker is not the recovery path.** `acks_late` and
`reject_on_worker_lost` mean a task whose process dies is not acknowledged, so the message
returns to the queue. On the Redis transport it returns only after `visibility_timeout`,
which is set **above** the scan deadline so a redelivery never races an attempt that is
still legitimately running. Recovering a scan whose worker died is the `scan.lease_check`
instruction's job (T041a), measured in seconds; broker redelivery is the backstop behind
it, measured in a deadline.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Coroutine
from typing import Any

from celery import Celery

from src.core.config import get_settings


def _configuration() -> dict[str, Any]:
    """Read lazily — Celery calls this the first time the app's configuration is used.

    Reading settings at import time would make `import src.workers.tasks` fail anywhere
    the environment is not configured yet, which includes pytest collection and any CI
    step that imports modules before exporting variables.
    """
    settings = get_settings()
    return {
        "broker_url": settings.effective_broker_url,
        "task_serializer": "json",
        "accept_content": ["json"],
        "task_ignore_result": True,
        "task_acks_late": True,
        "task_reject_on_worker_lost": True,
        # One message at a time per process: a prefetched scan is a scan another worker
        # could have started, and FR-019's organization limit is counted at take.
        "worker_prefetch_multiplier": 1,
        "broker_connection_retry_on_startup": True,
        "broker_transport_options": {
            "visibility_timeout": settings.scan_max_duration_seconds + 300,
        },
        # Celery's own logger would otherwise replace structlog's JSON with its text
        # format, and Principle VI rejects free-text logs.
        "worker_hijack_root_logger": False,
    }


app = Celery("recon", include=["src.workers.tasks"])
app.add_defaults(_configuration)

_loop: asyncio.AbstractEventLoop | None = None
_loop_pid: int | None = None


def _process_loop() -> asyncio.AbstractEventLoop:
    global _loop, _loop_pid
    if _loop is None or _loop_pid != os.getpid():
        # A new process: forget any engine a parent created, so this one builds its own
        # on its own loop. `src.core.db` creates engines lazily from these globals.
        from src.core.db import forget_engines

        forget_engines()
        _loop = asyncio.new_event_loop()
        _loop_pid = os.getpid()
    return _loop


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run one task's coroutine on this process's loop and return its result."""
    return _process_loop().run_until_complete(coro)
