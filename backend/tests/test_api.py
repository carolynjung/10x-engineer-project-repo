"""API tests for PromptLab: every endpoint's success path and documented errors."""

from uuid import UUID

import pytest

from app import __version__


def create_prompt(client, **fields):
    """Create a prompt through the API, with default title and content, and return its JSON."""
    body = {"title": "Title", "content": "Content", **fields}
    response = client.post("/prompts", json=body)
    assert response.status_code == 201
    return response.json()


def validation_errors(response):
    """Return (field, type) for each 422 error, ignoring text that varies by Pydantic version."""
    return [(error["loc"], error["type"]) for error in response.json()["detail"]]


# Bodies that break one rule, shared by POST, PUT and PATCH: (field, value, error type)
INVALID_PROMPT_FIELDS = [
    ("title", "", "string_too_short"),
    ("title", "x" * 201, "string_too_long"),
    ("title", 123, "string_type"),
    ("content", "", "string_too_short"),
    ("description", "x" * 501, "string_too_long"),
]


class TestHealth:
    """Tests for GET /health."""

    def test_health_check(self, client):
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json() == {"status": "healthy", "version": __version__}


class TestPrompts:
    """Tests for the /prompts endpoints."""

    # ----- POST /prompts -----

    def test_create_prompt(self, clock, client, sample_prompt_data):
        response = client.post("/prompts", json=sample_prompt_data)

        assert response.status_code == 201
        data = response.json()
        assert UUID(data["id"]).version == 4
        assert data == {
            **sample_prompt_data,
            "collection_id": None,
            "id": data["id"],
            "created_at": "2026-01-01T12:00:00",
            "updated_at": "2026-01-01T12:00:00",
            "current_version": 1,
        }

    def test_create_prompt_without_optional_fields(self, client):
        response = client.post("/prompts", json={"title": "T", "content": "C"})

        assert response.status_code == 201
        assert response.json()["description"] is None
        assert response.json()["collection_id"] is None

    def test_create_prompt_in_collection(self, client, created_collection, sample_prompt_data):
        body = {**sample_prompt_data, "collection_id": created_collection["id"]}

        response = client.post("/prompts", json=body)

        assert response.status_code == 201
        assert response.json()["collection_id"] == created_collection["id"]

    def test_create_prompt_at_maximum_lengths(self, client):
        body = {"title": "x" * 200, "content": "C", "description": "x" * 500}

        response = client.post("/prompts", json=body)

        assert response.status_code == 201
        assert response.json()["title"] == body["title"]
        assert response.json()["description"] == body["description"]

    def test_create_prompt_with_empty_collection_id_is_accepted(self, client, sample_prompt_data):
        """Record current behaviour: "" skips the collection check. A refactor must keep this."""
        body = {**sample_prompt_data, "collection_id": ""}

        response = client.post("/prompts", json=body)

        assert response.status_code == 201
        assert response.json()["collection_id"] == ""

    def test_create_prompt_unknown_collection_returns_400(self, client, sample_prompt_data):
        body = {**sample_prompt_data, "collection_id": "does-not-exist"}

        response = client.post("/prompts", json=body)

        assert response.status_code == 400
        assert response.json() == {"detail": "Collection not found"}
        assert client.get("/prompts").json()["total"] == 0

    def test_create_prompt_missing_fields_returns_422(self, client):
        response = client.post("/prompts", json={})

        assert response.status_code == 422
        assert validation_errors(response) == [
            (["body", "title"], "missing"),
            (["body", "content"], "missing"),
        ]

    @pytest.mark.parametrize("field, value, error_type", INVALID_PROMPT_FIELDS)
    def test_create_prompt_invalid_field_returns_422(
        self, client, sample_prompt_data, field, value, error_type
    ):
        response = client.post("/prompts", json={**sample_prompt_data, field: value})

        assert response.status_code == 422
        assert validation_errors(response) == [(["body", field], error_type)]

    # ----- GET /prompts -----

    def test_list_prompts_empty(self, client):
        response = client.get("/prompts")

        assert response.status_code == 200
        assert response.json() == {"prompts": [], "total": 0}

    def test_list_prompts_with_data(self, client, created_prompt):
        response = client.get("/prompts")

        assert response.status_code == 200
        assert response.json() == {"prompts": [created_prompt], "total": 1}

    def test_list_prompts_sorted_newest_first(self, clock, client):
        for title in ("First", "Second", "Third"):
            create_prompt(client, title=title)
            clock.advance(60)

        prompts = client.get("/prompts").json()["prompts"]

        assert [p["title"] for p in prompts] == ["Third", "Second", "First"]

    def test_list_prompts_filtered_by_collection(self, client, created_collection):
        inside = create_prompt(client, collection_id=created_collection["id"])
        create_prompt(client)

        response = client.get("/prompts", params={"collection_id": created_collection["id"]})

        assert response.status_code == 200
        assert response.json() == {"prompts": [inside], "total": 1}

    def test_list_prompts_unknown_collection_returns_empty_list(self, client, created_prompt):
        response = client.get("/prompts", params={"collection_id": "does-not-exist"})

        assert response.status_code == 200
        assert response.json() == {"prompts": [], "total": 0}

    @pytest.mark.parametrize("query", ["email", "EMAIL", "mai"])
    def test_list_prompts_search_matches_title_or_description(self, clock, client, query):
        create_prompt(client, title="Email writer")
        clock.advance(60)
        create_prompt(client, title="Reply", description="Answers an email")
        clock.advance(60)
        create_prompt(client, title="Translate")

        response = client.get("/prompts", params={"search": query})

        assert response.status_code == 200
        assert [p["title"] for p in response.json()["prompts"]] == ["Reply", "Email writer"]
        assert response.json()["total"] == 2

    def test_list_prompts_search_ignores_content(self, client):
        create_prompt(client, content="Write an email")

        response = client.get("/prompts", params={"search": "email"})

        assert response.status_code == 200
        assert response.json() == {"prompts": [], "total": 0}

    def test_list_prompts_collection_and_search_combined(self, client, created_collection):
        """Only a prompt that matches both filters is returned."""
        collection_id = created_collection["id"]
        both = create_prompt(client, title="Email", collection_id=collection_id)
        create_prompt(client, title="Translate", collection_id=collection_id)
        create_prompt(client, title="Email")

        response = client.get(
            "/prompts", params={"collection_id": collection_id, "search": "email"}
        )

        assert response.status_code == 200
        assert response.json() == {"prompts": [both], "total": 1}

    def test_list_prompts_empty_filters_are_ignored(self, client, created_prompt):
        response = client.get("/prompts", params={"collection_id": "", "search": ""})

        assert response.status_code == 200
        assert response.json() == {"prompts": [created_prompt], "total": 1}

    # ----- GET /prompts/{prompt_id} -----

    def test_get_prompt_success(self, client, created_prompt):
        response = client.get(f"/prompts/{created_prompt['id']}")

        assert response.status_code == 200
        assert response.json() == created_prompt

    def test_get_prompt_not_found(self, client):
        response = client.get("/prompts/does-not-exist")

        assert response.status_code == 404
        assert response.json() == {"detail": "Prompt not found"}

    # ----- PUT /prompts/{prompt_id} -----

    def test_update_prompt(self, clock, client, created_prompt, created_collection):
        """Every editable field changes, updated_at moves, and the change is stored."""
        body = {
            "title": "Updated Title",
            "content": "Updated content",
            "description": "Updated description",
            "collection_id": created_collection["id"],
        }
        clock.advance(60)

        response = client.put(f"/prompts/{created_prompt['id']}", json=body)

        assert response.status_code == 200
        assert response.json() == {
            **body,
            "id": created_prompt["id"],
            "created_at": "2026-01-01T12:00:00",
            "updated_at": "2026-01-01T12:01:00",
            "current_version": 2,
        }
        assert client.get(f"/prompts/{created_prompt['id']}").json() == response.json()

    def test_update_prompt_clears_omitted_optional_fields(self, client, created_collection):
        prompt = create_prompt(
            client, description="Old", collection_id=created_collection["id"]
        )

        response = client.put(f"/prompts/{prompt['id']}", json={"title": "T", "content": "C"})

        assert response.status_code == 200
        assert response.json()["description"] is None
        assert response.json()["collection_id"] is None

    def test_update_prompt_not_found(self, client, sample_prompt_data):
        response = client.put("/prompts/does-not-exist", json=sample_prompt_data)

        assert response.status_code == 404
        assert response.json() == {"detail": "Prompt not found"}

    def test_update_prompt_unknown_collection_returns_400(
        self, client, created_prompt, sample_prompt_data
    ):
        body = {**sample_prompt_data, "title": "New", "collection_id": "does-not-exist"}

        response = client.put(f"/prompts/{created_prompt['id']}", json=body)

        assert response.status_code == 400
        assert response.json() == {"detail": "Collection not found"}
        assert client.get(f"/prompts/{created_prompt['id']}").json() == created_prompt

    def test_update_prompt_missing_content_returns_422(self, client, created_prompt):
        response = client.put(f"/prompts/{created_prompt['id']}", json={"title": "Only title"})

        assert response.status_code == 422
        assert validation_errors(response) == [(["body", "content"], "missing")]

    @pytest.mark.parametrize("field, value, error_type", INVALID_PROMPT_FIELDS)
    def test_update_prompt_invalid_field_returns_422(
        self, client, created_prompt, sample_prompt_data, field, value, error_type
    ):
        body = {**sample_prompt_data, field: value}

        response = client.put(f"/prompts/{created_prompt['id']}", json=body)

        assert response.status_code == 422
        assert validation_errors(response) == [(["body", field], error_type)]

    # ----- PATCH /prompts/{prompt_id} -----

    @pytest.mark.parametrize("field", ["title", "content", "description"])
    def test_patch_single_field(self, clock, client, created_prompt, field):
        """Only the field sent and updated_at change, and the change is stored."""
        clock.advance(60)

        response = client.patch(f"/prompts/{created_prompt['id']}", json={field: "New"})

        assert response.status_code == 200
        assert response.json() == {
            **created_prompt,
            field: "New",
            "updated_at": "2026-01-01T12:01:00",
            "current_version": 2,
        }
        assert client.get(f"/prompts/{created_prompt['id']}").json() == response.json()

    def test_patch_empty_body_changes_only_updated_at(self, clock, client, created_prompt):
        clock.advance(60)

        response = client.patch(f"/prompts/{created_prompt['id']}", json={})

        assert response.status_code == 200
        assert response.json() == {**created_prompt, "updated_at": "2026-01-01T12:01:00"}

    def test_patch_moves_prompt_into_collection(self, client, created_prompt, created_collection):
        body = {"collection_id": created_collection["id"]}

        response = client.patch(f"/prompts/{created_prompt['id']}", json=body)

        assert response.status_code == 200
        assert response.json()["collection_id"] == created_collection["id"]

    def test_patch_null_clears_optional_fields(self, client, created_collection):
        prompt = create_prompt(
            client, description="Old", collection_id=created_collection["id"]
        )

        response = client.patch(
            f"/prompts/{prompt['id']}", json={"description": None, "collection_id": None}
        )

        assert response.status_code == 200
        assert response.json()["description"] is None
        assert response.json()["collection_id"] is None

    def test_patch_not_found(self, client):
        response = client.patch("/prompts/does-not-exist", json={"title": "New"})

        assert response.status_code == 404
        assert response.json() == {"detail": "Prompt not found"}

    def test_patch_unknown_collection(self, client, created_prompt):
        body = {"title": "New", "collection_id": "does-not-exist"}

        response = client.patch(f"/prompts/{created_prompt['id']}", json=body)

        assert response.status_code == 400
        assert response.json() == {"detail": "Collection not found"}
        assert client.get(f"/prompts/{created_prompt['id']}").json() == created_prompt

    @pytest.mark.parametrize("field", ["title", "content"])
    def test_patch_null_required_field_returns_422(self, client, created_prompt, field):
        response = client.patch(f"/prompts/{created_prompt['id']}", json={field: None})

        assert response.status_code == 422
        assert response.json() == {"detail": f"{field} cannot be null"}

    @pytest.mark.parametrize("field, value, error_type", INVALID_PROMPT_FIELDS)
    def test_patch_invalid_field_returns_422(
        self, client, created_prompt, field, value, error_type
    ):
        response = client.patch(f"/prompts/{created_prompt['id']}", json={field: value})

        assert response.status_code == 422
        assert validation_errors(response) == [(["body", field], error_type)]

    # ----- DELETE /prompts/{prompt_id} -----

    def test_delete_prompt(self, client, created_prompt):
        """The prompt is gone afterwards, and other prompts are untouched."""
        other = create_prompt(client)

        response = client.delete(f"/prompts/{created_prompt['id']}")

        assert response.status_code == 204
        assert response.content == b""
        get_response = client.get(f"/prompts/{created_prompt['id']}")
        assert get_response.status_code == 404
        assert get_response.json() == {"detail": "Prompt not found"}
        assert client.get("/prompts").json() == {"prompts": [other], "total": 1}

    def test_delete_prompt_not_found(self, client):
        response = client.delete("/prompts/does-not-exist")

        assert response.status_code == 404
        assert response.json() == {"detail": "Prompt not found"}

    def test_delete_prompt_twice_returns_404(self, client, created_prompt):
        client.delete(f"/prompts/{created_prompt['id']}")

        response = client.delete(f"/prompts/{created_prompt['id']}")

        assert response.status_code == 404
        assert response.json() == {"detail": "Prompt not found"}


class TestCollections:
    """Tests for the /collections endpoints."""

    # ----- POST /collections -----

    def test_create_collection(self, clock, client, sample_collection_data):
        response = client.post("/collections", json=sample_collection_data)

        assert response.status_code == 201
        data = response.json()
        assert UUID(data["id"]).version == 4
        assert data == {
            **sample_collection_data,
            "id": data["id"],
            "created_at": "2026-01-01T12:00:00",
        }

    def test_create_collection_without_description(self, client):
        response = client.post("/collections", json={"name": "Writing"})

        assert response.status_code == 201
        assert response.json()["description"] is None

    def test_create_collection_at_maximum_lengths(self, client):
        body = {"name": "x" * 100, "description": "x" * 500}

        response = client.post("/collections", json=body)

        assert response.status_code == 201
        assert response.json()["name"] == body["name"]
        assert response.json()["description"] == body["description"]

    def test_create_collection_missing_name_returns_422(self, client):
        response = client.post("/collections", json={})

        assert response.status_code == 422
        assert validation_errors(response) == [(["body", "name"], "missing")]

    @pytest.mark.parametrize("field, value, error_type", [
        ("name", "", "string_too_short"),
        ("name", "x" * 101, "string_too_long"),
        ("description", "x" * 501, "string_too_long"),
    ])
    def test_create_collection_invalid_field_returns_422(
        self, client, sample_collection_data, field, value, error_type
    ):
        response = client.post("/collections", json={**sample_collection_data, field: value})

        assert response.status_code == 422
        assert validation_errors(response) == [(["body", field], error_type)]

    # ----- GET /collections -----

    def test_list_collections_empty(self, client):
        response = client.get("/collections")

        assert response.status_code == 200
        assert response.json() == {"collections": [], "total": 0}

    def test_list_collections(self, client, created_collection):
        response = client.get("/collections")

        assert response.status_code == 200
        assert response.json() == {"collections": [created_collection], "total": 1}

    # ----- GET /collections/{collection_id} -----

    def test_get_collection_success(self, client, created_collection):
        response = client.get(f"/collections/{created_collection['id']}")

        assert response.status_code == 200
        assert response.json() == created_collection

    def test_get_collection_not_found(self, client):
        response = client.get("/collections/does-not-exist")

        assert response.status_code == 404
        assert response.json() == {"detail": "Collection not found"}

    # ----- DELETE /collections/{collection_id} -----

    def test_delete_collection_with_prompts(self, client, created_collection):
        """Deleting a collection deletes every prompt in it, and no others."""
        collection_id = created_collection["id"]
        inside = [create_prompt(client, collection_id=collection_id) for _ in range(2)]
        outside = create_prompt(client)

        response = client.delete(f"/collections/{collection_id}")

        assert response.status_code == 204
        assert response.content == b""
        assert client.get(f"/collections/{collection_id}").status_code == 404
        for prompt in inside:
            assert client.get(f"/prompts/{prompt['id']}").status_code == 404
        assert client.get("/prompts").json() == {"prompts": [outside], "total": 1}

    def test_delete_collection_not_found(self, client):
        response = client.delete("/collections/does-not-exist")

        assert response.status_code == 404
        assert response.json() == {"detail": "Collection not found"}




class TestPromptVersions:
    """Tests for prompt versioning: the /prompts/{prompt_id}/versions endpoints."""

    # ----- POST /prompts creates version 1 -----

    def test_create_prompt_sets_current_version_1(self, client, sample_prompt_data):
        response = client.post("/prompts", json=sample_prompt_data)

        assert response.status_code == 201
        assert response.json()["current_version"] == 1

    def test_create_prompt_creates_version_1_snapshot(self, clock, client, created_prompt):
        response = client.get(f"/prompts/{created_prompt['id']}/versions")

        assert response.status_code == 200
        assert response.json()["total"] == 1
        version = response.json()["versions"][0]
        assert UUID(version["id"]).version == 4
        assert version == {
            "id": version["id"],
            "prompt_id": created_prompt["id"],
            "version_number": 1,
            "title": created_prompt["title"],
            "content": created_prompt["content"],
            "description": created_prompt["description"],
            "change_note": None,
            "created_at": "2026-01-01T12:00:00",
        }

    def test_version_1_created_at_matches_prompt(self, clock, client, sample_prompt_data):
        """Version 1 copies the prompt's created_at instead of reading the clock again."""
        clock.step = 1
        prompt = client.post("/prompts", json=sample_prompt_data).json()

        response = client.get(f"/prompts/{prompt['id']}/versions")

        assert response.json()["versions"][0]["created_at"] == prompt["created_at"]

    # ----- Updates that must not create a version -----

    def test_identical_update_creates_no_version(self, client, created_prompt):
        url = f"/prompts/{created_prompt['id']}"
        same = {key: created_prompt[key] for key in ("title", "content", "description")}

        put_response = client.put(url, json=same)
        patch_response = client.patch(url, json={"title": created_prompt["title"]})

        assert put_response.status_code == 200
        assert patch_response.status_code == 200
        assert patch_response.json()["current_version"] == 1
        assert client.get(f"{url}/versions").json()["total"] == 1

    def test_patch_collection_only_creates_no_version(self, client, created_prompt, created_collection):
        url = f"/prompts/{created_prompt['id']}"

        response = client.patch(url, json={"collection_id": created_collection["id"]})

        assert response.status_code == 200
        assert response.json()["collection_id"] == created_collection["id"]
        assert response.json()["current_version"] == 1
        assert client.get(f"{url}/versions").json()["total"] == 1

    def test_update_without_new_version_still_changes_updated_at(self, clock, client, created_prompt):
        url = f"/prompts/{created_prompt['id']}"
        same = {key: created_prompt[key] for key in ("title", "content", "description")}

        clock.advance(60)
        put_response = client.put(url, json=same)
        clock.advance(60)
        patch_response = client.patch(url, json={})

        assert put_response.json()["updated_at"] == "2026-01-01T12:01:00"
        assert patch_response.json()["updated_at"] == "2026-01-01T12:02:00"
        assert patch_response.json()["current_version"] == 1

     # ----- PUT and PATCH create versions -----

    def test_patch_content_increments_current_version(self, client, created_prompt):
        response = client.patch(f"/prompts/{created_prompt['id']}", json={"content": "New content"})

        assert response.status_code == 200
        assert response.json()["current_version"] == 2

    def test_put_title_increments_current_version(self, client, created_prompt):
        body = {
            "title": "New title",
            "content": created_prompt["content"],
            "description": created_prompt["description"],
        }

        response = client.put(f"/prompts/{created_prompt['id']}", json=body)

        assert response.status_code == 200
        assert response.json()["current_version"] == 2

    def test_new_version_stores_values_after_change(self, clock, client, created_prompt):
        url = f"/prompts/{created_prompt['id']}"
        clock.advance(60)
        client.patch(url, json={"title": "New title", "description": "New description"})

        versions = client.get(f"{url}/versions").json()["versions"]

        version_2 = [v for v in versions if v["version_number"] == 2]
        assert len(version_2) == 1
        assert version_2[0] == {
            "id": version_2[0]["id"],
            "prompt_id": created_prompt["id"],
            "version_number": 2,
            "title": "New title",
            "content": created_prompt["content"],
            "description": "New description",
            "change_note": None,
            "created_at": "2026-01-01T12:01:00",
        }

    def test_put_omitting_description_counts_as_change(self, client, created_prompt):
        url = f"/prompts/{created_prompt['id']}"
        body = {"title": created_prompt["title"], "content": created_prompt["content"]}

        response = client.put(url, json=body)

        assert response.status_code == 200
        assert response.json()["description"] is None
        assert response.json()["current_version"] == 2
        assert client.get(f"{url}/versions").json()["total"] == 2

    def test_rapid_updates_numbered_sequentially(self, client, created_prompt):
        url = f"/prompts/{created_prompt['id']}"
        for number in range(3):
            client.patch(url, json={"content": f"Content {number}"})

        versions = client.get(f"{url}/versions").json()["versions"]

        assert [v["version_number"] for v in versions] == [4, 3, 2, 1]

    def test_list_versions_newest_first_with_total(self, client, created_prompt):
        url = f"/prompts/{created_prompt['id']}"
        client.patch(url, json={"content": "Second"})

        response = client.get(f"{url}/versions")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == len(data["versions"]) == 2
        assert [v["version_number"] for v in data["versions"]] == [2, 1]
        assert data["versions"][0]["content"] == "Second"

    def test_current_version_equals_highest_version_number(self, client, created_prompt):
        """current_version keeps up with the history, and an unchanged PUT keeps it."""
        url = f"/prompts/{created_prompt['id']}"
        client.patch(url, json={"content": "Second"})
        changed = {"title": "Third", "content": "Second", "description": None}
        client.put(url, json=changed)
        client.put(url, json=changed)

        prompt = client.get(url).json()
        versions = client.get(f"{url}/versions").json()["versions"]

        assert prompt["current_version"] == 3
        assert max(v["version_number"] for v in versions) == 3

    # ----- GET /prompts/{prompt_id}/versions -----

    def test_list_versions_returns_404_for_unknown_prompt(self, client):
        response = client.get("/prompts/does-not-exist/versions")

        assert response.status_code == 404
        assert response.json() == {"detail": "Prompt not found"}