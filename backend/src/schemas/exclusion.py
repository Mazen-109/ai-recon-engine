"""T100 — exclusion request and list models, shared by both levels.

One set of models for six endpoints, because the contract defines one `Exclusion` schema:
a target exclusion and a grant exclusion differ in what they are attached to and in
nothing a client renders. The owner is already in the URL, so putting it in the body as
well would create a second, disagreeable answer to a question the path has settled.

``value`` carries no ``kind``. It is inferred from the shape — see
`services/targets/validation.infer_kind` — which is what makes a program's published
out-of-scope list pasteable a line at a time.

:class:`ExclusionResponse` itself lives in `schemas/target.py` and is re-exported here,
because `TargetDetail` embeds it and importing the other way round would be a cycle.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from src.schemas.target import ExclusionResponse

__all__ = ["ExclusionCreateRequest", "ExclusionListResponse", "ExclusionResponse"]


class ExclusionCreateRequest(BaseModel):
    """Bounded at 255 like a target's value, and unconstrained beyond that.

    Every other rule — the form of the name, the denylist, the range cap, and whether it
    falls inside what it narrows — is the service's, so that the refusal can name its
    category (FR-007, FR-014). A Pydantic pattern here would answer `validation_error`
    with no `rule` for values the service has a specific sentence about.
    """

    value: Annotated[str, Field(max_length=255)]


class ExclusionListResponse(BaseModel):
    """A bare `items` envelope rather than a `Page`.

    Exclusions are not paginated: they are bounded by what one target or one program
    declares, and every caller wants the whole set — the detail screen shows them all and
    the list row shows the count. A cursor and a null `total_count` would be two fields
    that never carry information.
    """

    items: list[ExclusionResponse] = Field(default_factory=list)
