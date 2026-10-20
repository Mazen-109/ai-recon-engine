"""Spec 004 — the processes that are not the API: the outbox relay and the Celery worker.

Both run from the API's image with a different command (plan.md, Technical Context).
Neither imports the FastAPI application.
"""
