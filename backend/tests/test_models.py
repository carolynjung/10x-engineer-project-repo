"""Unit tests for the Pydantic models in app/models.py."""

from datetime import datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app import models
from app.models import (
    Collection,
    CollectionCreate,
    CollectionList,
    HealthResponse,
    Prompt,
    PromptCreate,
    PromptList,
    PromptPatch,
    PromptUpdate,
    generate_id,
    get_current_time,
)

VALID_PROMPT = {"title": "T", "content": "C"}


def errors_for(model, data):
    """Return (field, type) for each error raised when building the model from data."""
    with pytest.raises(ValidationError) as caught:
        model(**data)
    return [(error["loc"], error["type"]) for error in caught.value.errors()]


class TestHelpers:
    """Tests for generate_id() and get_current_time()."""

    def test_generate_id_returns_a_uuid4_string(self):
        new_id = generate_id()

        assert isinstance(new_id, str)
        assert str(UUID(new_id)) == new_id
        assert UUID(new_id).version == 4

    def test_generate_id_is_different_each_time(self):
        assert len({generate_id() for _ in range(100)}) == 100

    def test_get_current_time_reads_the_clock(self, clock):
        assert get_current_time() == datetime(2026, 1, 1, 12, 0, 0)

    def test_get_current_time_has_no_timezone(self):
        assert get_current_time().tzinfo is None


class TestPromptFields:
    """Limits shared by every model that accepts prompt fields."""

    @pytest.mark.parametrize("model", [PromptCreate, PromptUpdate, PromptPatch, Prompt])
    @pytest.mark.parametrize("field, length", [
        ("title", 1),
        ("title", 200),
        ("content", 1),
        ("content", 10_000),
        ("description", 0),
        ("description", 500),
    ])
    def test_accepts_lengths_at_the_limit(self, model, field, length):
        value = "x" * length

        assert getattr(model(**{**VALID_PROMPT, field: value}), field) == value

    @pytest.mark.parametrize("model", [PromptCreate, PromptUpdate, PromptPatch, Prompt])
    @pytest.mark.parametrize("field, length, error_type", [
        ("title", 0, "string_too_short"),
        ("title", 201, "string_too_long"),
        ("content", 0, "string_too_short"),
        ("description", 501, "string_too_long"),
    ])
    def test_rejects_lengths_just_past_the_limit(self, model, field, length, error_type):
        data = {**VALID_PROMPT, field: "x" * length}

        assert errors_for(model, data) == [((field,), error_type)]


class TestPromptCreateAndUpdate:
    """Tests for the POST and PUT bodies, which have the same rules."""

    @pytest.mark.parametrize("model", [PromptCreate, PromptUpdate])
    def test_optional_fields_default_to_none(self, model):
        assert model(**VALID_PROMPT).model_dump() == {
            "title": "T",
            "content": "C",
            "description": None,
            "collection_id": None,
        }

    @pytest.mark.parametrize("model", [PromptCreate, PromptUpdate])
    def test_title_and_content_are_required(self, model):
        assert errors_for(model, {}) == [(("title",), "missing"), (("content",), "missing")]

    @pytest.mark.parametrize("model", [PromptCreate, PromptUpdate])
    def test_title_and_content_cannot_be_none(self, model):
        assert errors_for(model, {"title": None, "content": None}) == [
            (("title",), "string_type"),
            (("content",), "string_type"),
        ]


class TestPromptPatch:
    """Tests for the PATCH body, where every field is optional."""

    def test_all_fields_default_to_none(self):
        assert PromptPatch().model_dump() == {
            "title": None,
            "content": None,
            "description": None,
            "collection_id": None,
        }

    def test_exclude_unset_keeps_only_the_fields_sent(self):
        """The endpoint relies on this to tell "sent as null" from "not sent"."""
        assert PromptPatch().model_dump(exclude_unset=True) == {}
        assert PromptPatch(description=None).model_dump(exclude_unset=True) == {
            "description": None
        }


class TestPrompt:
    """Tests for the stored prompt: server-set defaults and serialization."""

    def test_sets_id_and_both_timestamps(self, clock):
        prompt = Prompt(**VALID_PROMPT)

        assert UUID(prompt.id).version == 4
        assert prompt.created_at == datetime(2026, 1, 1, 12, 0, 0)
        assert prompt.updated_at == datetime(2026, 1, 1, 12, 0, 0)

    def test_each_prompt_gets_its_own_id_and_time(self, clock):
        """Defaults are worked out per prompt, not once when the app starts."""
        first = Prompt(**VALID_PROMPT)
        clock.advance(60)
        second = Prompt(**VALID_PROMPT)

        assert first.id != second.id
        assert second.created_at == datetime(2026, 1, 1, 12, 1, 0)

    def test_serializes_to_json_types(self, clock):
        prompt = Prompt(**VALID_PROMPT, description="D", collection_id="writing")

        assert prompt.model_dump(mode="json") == {
            "title": "T",
            "content": "C",
            "description": "D",
            "collection_id": "writing",
            "id": prompt.id,
            "created_at": "2026-01-01T12:00:00",
            "updated_at": "2026-01-01T12:00:00",
            "current_version": 1,
        }

    def test_survives_a_json_round_trip(self):
        prompt = Prompt(**VALID_PROMPT)

        assert Prompt.model_validate_json(prompt.model_dump_json()) == prompt


class TestCollections:
    """Tests for CollectionCreate (the POST body) and the stored Collection."""

    @pytest.mark.parametrize("model", [CollectionCreate, Collection])
    @pytest.mark.parametrize("field, length", [
        ("name", 1),
        ("name", 100),
        ("description", 0),
        ("description", 500),
    ])
    def test_accepts_lengths_at_the_limit(self, model, field, length):
        value = "x" * length

        assert getattr(model(**{"name": "N", field: value}), field) == value

    @pytest.mark.parametrize("model", [CollectionCreate, Collection])
    @pytest.mark.parametrize("field, length, error_type", [
        ("name", 0, "string_too_short"),
        ("name", 101, "string_too_long"),
        ("description", 501, "string_too_long"),
    ])
    def test_rejects_lengths_just_past_the_limit(self, model, field, length, error_type):
        data = {"name": "N", field: "x" * length}

        assert errors_for(model, data) == [((field,), error_type)]

    @pytest.mark.parametrize("model", [CollectionCreate, Collection])
    def test_name_is_required(self, model):
        assert errors_for(model, {}) == [(("name",), "missing")]

    def test_description_defaults_to_none(self):
        assert CollectionCreate(name="N").model_dump() == {"name": "N", "description": None}

    def test_collection_serializes_with_id_and_created_at(self, clock):
        collection = Collection(name="N")

        assert UUID(collection.id).version == 4
        assert collection.model_dump(mode="json") == {
            "name": "N",
            "description": None,
            "id": collection.id,
            "created_at": "2026-01-01T12:00:00",
        }


class TestResponseModels:
    """Tests for PromptList, CollectionList and HealthResponse."""

    def test_prompt_list_serializes_its_prompts(self):
        prompt = Prompt(**VALID_PROMPT)

        assert PromptList(prompts=[prompt], total=1).model_dump() == {
            "prompts": [prompt.model_dump()],
            "total": 1,
        }

    def test_collection_list_serializes_its_collections(self):
        collection = Collection(name="N")

        assert CollectionList(collections=[collection], total=1).model_dump() == {
            "collections": [collection.model_dump()],
            "total": 1,
        }

    def test_health_response_serializes(self):
        assert HealthResponse(status="healthy", version="1.2.3").model_dump() == {
            "status": "healthy",
            "version": "1.2.3",
        }

    @pytest.mark.parametrize("model, fields", [
        (PromptList, ["prompts", "total"]),
        (CollectionList, ["collections", "total"]),
        (HealthResponse, ["version", "status"]),
    ])
    def test_every_field_is_required(self, model, fields):
        assert errors_for(model, {}) == [((field,), "missing") for field in fields]


class TestPromptVersion:
    """Tests for PromptVersion, one saved snapshot of a prompt, and PromptVersionList."""

    def test_prompt_version_sets_id_time_and_defaults(self, clock):
        version = models.PromptVersion(prompt_id="p1", version_number=1, **VALID_PROMPT)

        assert UUID(version.id).version == 4
        assert version.created_at == datetime(2026, 1, 1, 12, 0, 0)
        assert version.description is None
        assert version.change_note is None

    @pytest.mark.parametrize("number", [0, -1])
    def test_prompt_version_number_below_1_is_rejected(self, number):
        data = {"prompt_id": "p1", "version_number": number, **VALID_PROMPT}

        assert errors_for(models.PromptVersion, data) == [(("version_number",), "greater_than_equal")]

    @pytest.mark.parametrize("note, error_type", [
        ("", "string_too_short"),
        ("x" * 201, "string_too_long"),
    ], ids=["empty", "201_chars"])
    def test_prompt_version_change_note_outside_1_to_200_is_rejected(self, note, error_type):
        data = {"prompt_id": "p1", "version_number": 1, "change_note": note, **VALID_PROMPT}

        assert errors_for(models.PromptVersion, data) == [(("change_note",), error_type)]

    def test_prompt_version_change_note_of_200_characters_is_accepted(self):
        version = models.PromptVersion(
            prompt_id="p1", version_number=1, change_note="x" * 200, **VALID_PROMPT
        )

        assert version.change_note == "x" * 200

    def test_prompt_version_list_holds_versions_and_total(self):
        version = models.PromptVersion(prompt_id="p1", version_number=1, **VALID_PROMPT)

        assert models.PromptVersionList(versions=[version], total=1).model_dump() == {
            "versions": [version.model_dump()],
            "total": 1,
        }
