"""T084a — the clarified 64-character project name limit (FR-017, clarified 2026-07-29).

Two properties, and the second is the one that gets broken by a refactor: the maximum is
64, and length is measured **after trimming**. A user who pastes a name with a trailing
space should not be told their 64-character name is 65 characters long — the whitespace
is not part of what they named the thing, and the uniqueness index already ignores it.

Kept in the unit tier so the boundary is asserted without a container. The HTTP-level
counterpart lives in `tests/contract/test_projects.py`.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config import get_settings
from src.schemas.project import ProjectCreateRequest, ProjectUpdateRequest


def _max() -> int:
    return get_settings().project_name_max_length


class TestConfiguredLimit:
    def test_the_limit_is_sixty_four(self) -> None:
        assert _max() == 64

    def test_the_limit_is_configuration(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PROJECT_NAME_MAX_LENGTH", "80")
        get_settings.cache_clear()
        try:
            assert get_settings().project_name_max_length == 80
        finally:
            get_settings.cache_clear()


class TestBoundary:
    def test_sixty_four_characters_is_accepted(self) -> None:
        assert ProjectCreateRequest(name="a" * 64).name == "a" * 64

    def test_sixty_five_characters_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ProjectCreateRequest(name="a" * 65)

    def test_one_character_is_accepted(self) -> None:
        assert ProjectCreateRequest(name="x").name == "x"

    def test_empty_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ProjectCreateRequest(name="")

    def test_whitespace_only_is_rejected(self) -> None:
        """Trims to empty, so it is a nameless project however it was typed."""
        with pytest.raises(ValidationError):
            ProjectCreateRequest(name="   ")


class TestLengthIsMeasuredAfterTrimming:
    def test_sixty_four_characters_plus_padding_is_valid(self) -> None:
        padded = "  " + "b" * 64 + "  "
        assert ProjectCreateRequest(name=padded).name == "b" * 64

    def test_sixty_five_characters_plus_padding_is_still_too_long(self) -> None:
        """Trimming must not become a way to smuggle an over-long name past the check."""
        with pytest.raises(ValidationError):
            ProjectCreateRequest(name="  " + "b" * 65 + "  ")

    def test_the_stored_value_is_trimmed(self) -> None:
        assert ProjectCreateRequest(name="  Acme Corp  ").name == "Acme Corp"

    def test_interior_whitespace_is_preserved(self) -> None:
        """Only the edges are noise; "Acme  Corp" is a different name from "Acme Corp"
        as far as the user is concerned, and collapsing it would surprise them."""
        assert ProjectCreateRequest(name="Acme  Corp").name == "Acme  Corp"


class TestControlCharacters:
    @pytest.mark.parametrize("bad", ["Acme\x00Corp", "Acme\nCorp", "Acme\tCorp", "Acme\rCorp"])
    def test_control_characters_are_rejected(self, bad: str) -> None:
        """A newline in a project name breaks every list, log line, and export that
        assumes one row per line (data-model.md validation rules)."""
        with pytest.raises(ValidationError):
            ProjectCreateRequest(name=bad)


class TestUpdateAppliesTheSameRules:
    def test_update_enforces_the_maximum(self) -> None:
        with pytest.raises(ValidationError):
            ProjectUpdateRequest(name="a" * 65)

    def test_update_trims(self) -> None:
        assert ProjectUpdateRequest(name="  Renamed  ").name == "Renamed"

    def test_update_requires_at_least_one_field(self) -> None:
        """A PATCH with no fields is a request to change nothing — the contract marks
        it `minProperties: 1` rather than silently succeeding."""
        with pytest.raises(ValidationError):
            ProjectUpdateRequest()


class TestDescription:
    def test_description_is_optional(self) -> None:
        assert ProjectCreateRequest(name="Acme").description is None

    def test_description_has_a_ceiling(self) -> None:
        with pytest.raises(ValidationError):
            ProjectCreateRequest(name="Acme", description="x" * 2001)

    def test_two_thousand_characters_is_accepted(self) -> None:
        assert ProjectCreateRequest(name="Acme", description="x" * 2000)
