"""Spec 004 — the scan engine.

`dispatch` runs in the API, `execution` and `preflight` run in the worker, and
`lifecycle` is the only module that changes a scan's state, wherever that happens
(plan.md, Structure Decision).
"""
