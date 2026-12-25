"""Spec 007 — the local MCP gateway.

The platform's own MCP server, a thin typed façade over the already-gated Spec 006
services. It adds no dispatch logic and no second authorization path: every tool reached
over MCP runs the same gate as the web API (constitution Principle II), so the MCP access
token is an identity, never a bypass. HexStrike's own stock MCP bridge is deliberately not
wired in — it would reach the backend below our gate.
"""

from __future__ import annotations
