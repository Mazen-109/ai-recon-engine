"""Spec 007 T007 — the MCP surface exposes no free-form command path, and the stock bridge
is not wired in.

The constitutional point of Spec 007 (Principle II) is that the MCP gateway adds no path to
the backend except a gated scan. Two ways that could be undone, both asserted here:

* an MCP **tool** that runs a free-form command (the thing HexStrike's `/api/command`
  endpoint is, and the thing our client already refuses to construct);
* mounting HexStrike's own stock MCP bridge (`hexstrike_mcp.py`), a stdio translator that
  turns MCP calls straight into HTTP against the backend, below our gate.

So the whole MCP tool surface is the three named tools, none of which is a command, and no
module under `src/` references the stock bridge. A regression that adds either fails here.
"""

from __future__ import annotations

import pytest

from src.services.mcp import tools
from tests.conftest import BACKEND_ROOT

pytestmark = pytest.mark.contract

_ALLOWED_TOOLS = {"start_recon_scan", "get_scan", "list_observations"}


class TestTheToolSurface:
    def test_the_catalogue_is_exactly_the_named_tools(self) -> None:
        assert {fn.__name__ for fn in tools.CATALOGUE} == _ALLOWED_TOOLS

    def test_no_tool_is_a_free_form_command(self) -> None:
        """No tool is named for, or aliased to, running an arbitrary command."""
        for fn in tools.CATALOGUE:
            name = fn.__name__.lower()
            assert "command" not in name
            assert name not in {"run", "exec", "shell"}

    def test_tools_do_not_touch_the_backend_client_directly(self) -> None:
        """The only backend-touching tool goes through the gated dispatcher. The tools module
        must not import the HexStrike client, which would be a path around the gate."""
        source = (BACKEND_ROOT / "src" / "services" / "mcp" / "tools.py").read_text("utf-8")
        assert "HexStrikeClient" not in source
        assert "backends.hexstrike.client" not in source


class TestTheStockBridgeIsNotMounted:
    def test_no_source_module_references_the_stock_bridge(self) -> None:
        """`hexstrike_mcp` is upstream's ungated stdio bridge. Nothing we ship may import or
        mount it — the gateway is our own server over the gated services instead."""
        offenders = [
            str(path.relative_to(BACKEND_ROOT))
            for path in (BACKEND_ROOT / "src").rglob("*.py")
            if "hexstrike_mcp" in path.read_text("utf-8")
        ]
        assert not offenders, f"the stock HexStrike MCP bridge is referenced in: {offenders}"
