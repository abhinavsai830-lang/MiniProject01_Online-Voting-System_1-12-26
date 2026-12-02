import pytest
from pydantic import ValidationError

from app.schemas.elections import CandidateUpdate, ElectionUpdate


def test_election_update_strips_title() -> None:
    payload = ElectionUpdate(title="  General election  ")

    assert payload.title == "General election"


@pytest.mark.parametrize("title", ["   ", "\t \n"])
def test_election_update_rejects_blank_title(title: str) -> None:
    with pytest.raises(ValidationError):
        ElectionUpdate(title=title)


@pytest.mark.parametrize("title", ["abc", "x" * 160])
def test_election_update_accepts_title_length_boundaries(title: str) -> None:
    assert ElectionUpdate(title=title).title == title


@pytest.mark.parametrize("title", ["ab", "x" * 161])
def test_election_update_rejects_out_of_range_title_lengths(title: str) -> None:
    with pytest.raises(ValidationError):
        ElectionUpdate(title=title)


def test_election_update_allows_surrounding_whitespace_at_max_length() -> None:
    title = " " + ("x" * 160) + " "

    assert ElectionUpdate(title=title).title == "x" * 160


def test_candidate_update_preserves_omitted_active_state() -> None:
    payload = CandidateUpdate()

    assert "is_active" not in payload.model_fields_set
    assert payload.model_dump(exclude_unset=True) == {}


@pytest.mark.parametrize("is_active", [True, False])
def test_candidate_update_accepts_boolean_active_state(is_active: bool) -> None:
    assert CandidateUpdate(is_active=is_active).is_active is is_active


def test_candidate_update_rejects_explicit_null_active_state() -> None:
    with pytest.raises(ValidationError):
        CandidateUpdate(is_active=None)
