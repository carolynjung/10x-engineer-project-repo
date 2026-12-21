"""Unit tests for the in-memory Storage class, called directly without the API."""

from app import models
from app.models import Collection, Prompt
from app.storage import storage


class TestPromptStorage:
    """Tests for storing, reading, updating and deleting prompts."""

    def test_create_prompt_returns_and_stores_it(self, fresh_storage):
        prompt = Prompt(title="T", content="C")

        result = fresh_storage.create_prompt(prompt)

        assert result == prompt
        assert fresh_storage.get_prompt(prompt.id) == prompt

    def test_create_prompt_with_same_id_overwrites(self, fresh_storage):
        original = fresh_storage.create_prompt(Prompt(title="Old", content="C"))
        replacement = Prompt(id=original.id, title="New", content="C")

        fresh_storage.create_prompt(replacement)

        assert fresh_storage.get_all_prompts() == [replacement]

    def test_get_prompt_missing_id_returns_none(self, fresh_storage):
        assert fresh_storage.get_prompt("does-not-exist") is None

    def test_get_all_prompts_empty(self, fresh_storage):
        assert fresh_storage.get_all_prompts() == []

    def test_get_all_prompts_keeps_insertion_order(self, fresh_storage):
        first = fresh_storage.create_prompt(Prompt(title="First", content="C"))
        second = fresh_storage.create_prompt(Prompt(title="Second", content="C"))

        assert fresh_storage.get_all_prompts() == [first, second]

    def test_get_all_prompts_returns_a_new_list(self, fresh_storage):
        """Emptying the returned list must not empty the storage."""
        prompt = fresh_storage.create_prompt(Prompt(title="T", content="C"))

        fresh_storage.get_all_prompts().clear()

        assert fresh_storage.get_all_prompts() == [prompt]

    def test_update_prompt_replaces_only_that_prompt(self, fresh_storage):
        target = fresh_storage.create_prompt(Prompt(title="Old", content="C"))
        other = fresh_storage.create_prompt(Prompt(title="Other", content="C"))
        replacement = Prompt(id=target.id, title="New", content="C")

        result = fresh_storage.update_prompt(target.id, replacement)

        assert result == replacement
        assert fresh_storage.get_prompt(target.id) == replacement
        assert fresh_storage.get_prompt(other.id) == other

    def test_update_prompt_missing_id_returns_none_and_stores_nothing(self, fresh_storage):
        result = fresh_storage.update_prompt("does-not-exist", Prompt(title="T", content="C"))

        assert result is None
        assert fresh_storage.get_all_prompts() == []

    def test_delete_prompt_removes_only_that_prompt(self, fresh_storage):
        target = fresh_storage.create_prompt(Prompt(title="Target", content="C"))
        other = fresh_storage.create_prompt(Prompt(title="Other", content="C"))

        assert fresh_storage.delete_prompt(target.id) is True
        assert fresh_storage.get_prompt(target.id) is None
        assert fresh_storage.get_all_prompts() == [other]

    def test_delete_prompt_missing_id_returns_false(self, fresh_storage):
        prompt = fresh_storage.create_prompt(Prompt(title="T", content="C"))

        assert fresh_storage.delete_prompt("does-not-exist") is False
        assert fresh_storage.get_all_prompts() == [prompt]


class TestCollectionStorage:
    """Tests for storing, reading and deleting collections (there is no update method)."""

    def test_create_collection_returns_and_stores_it(self, fresh_storage):
        collection = Collection(name="Writing")

        result = fresh_storage.create_collection(collection)

        assert result == collection
        assert fresh_storage.get_collection(collection.id) == collection

    def test_get_collection_missing_id_returns_none(self, fresh_storage):
        assert fresh_storage.get_collection("does-not-exist") is None

    def test_get_all_collections_empty(self, fresh_storage):
        assert fresh_storage.get_all_collections() == []

    def test_get_all_collections_keeps_insertion_order(self, fresh_storage):
        first = fresh_storage.create_collection(Collection(name="First"))
        second = fresh_storage.create_collection(Collection(name="Second"))

        assert fresh_storage.get_all_collections() == [first, second]

    def test_delete_collection_removes_only_that_collection(self, fresh_storage):
        target = fresh_storage.create_collection(Collection(name="Target"))
        other = fresh_storage.create_collection(Collection(name="Other"))

        assert fresh_storage.delete_collection(target.id) is True
        assert fresh_storage.get_all_collections() == [other]

    def test_delete_collection_missing_id_returns_false(self, fresh_storage):
        assert fresh_storage.delete_collection("does-not-exist") is False

    def test_delete_collection_keeps_its_prompts(self, fresh_storage):
        """Storage removes only the collection; the API endpoint deletes the prompts."""
        collection = fresh_storage.create_collection(Collection(name="Writing"))
        prompt = fresh_storage.create_prompt(
            Prompt(title="T", content="C", collection_id=collection.id)
        )

        fresh_storage.delete_collection(collection.id)

        assert fresh_storage.get_prompt(prompt.id) == prompt


class TestGetPromptsByCollection:
    """Tests for finding the prompts in one collection."""

    def test_returns_only_prompts_in_that_collection(self, fresh_storage):
        wanted = fresh_storage.create_collection(Collection(name="Wanted"))
        other = fresh_storage.create_collection(Collection(name="Other"))
        inside = fresh_storage.create_prompt(
            Prompt(title="Inside", content="C", collection_id=wanted.id)
        )
        fresh_storage.create_prompt(Prompt(title="Other", content="C", collection_id=other.id))
        fresh_storage.create_prompt(Prompt(title="None", content="C"))

        assert fresh_storage.get_prompts_by_collection(wanted.id) == [inside]

    def test_missing_collection_returns_empty_list(self, fresh_storage):
        fresh_storage.create_prompt(Prompt(title="T", content="C"))

        assert fresh_storage.get_prompts_by_collection("does-not-exist") == []


class TestStorageLifetime:
    """Tests for how long data lasts, and what clear() removes."""

    def test_data_persists_across_operations(self, fresh_storage):
        """Earlier data survives later creates, updates and deletes in the same session."""
        collection = fresh_storage.create_collection(Collection(name="Writing"))
        kept = fresh_storage.create_prompt(Prompt(title="Kept", content="C"))
        changed = fresh_storage.create_prompt(Prompt(title="Changed", content="C"))
        removed = fresh_storage.create_prompt(Prompt(title="Removed", content="C"))
        new_version = Prompt(id=changed.id, title="New", content="C")

        fresh_storage.update_prompt(changed.id, new_version)
        fresh_storage.delete_prompt(removed.id)

        assert fresh_storage.get_all_prompts() == [kept, new_version]
        assert fresh_storage.get_all_collections() == [collection]

    def test_storage_objects_do_not_share_data(self, fresh_storage):
        """Data lives in one Storage object, so the app's storage is unaffected."""
        fresh_storage.create_prompt(Prompt(title="T", content="C"))

        assert storage.get_all_prompts() == []

    def test_clear_removes_prompts_and_collections(self, fresh_storage):
        fresh_storage.create_prompt(Prompt(title="T", content="C"))
        fresh_storage.create_collection(Collection(name="Writing"))

        fresh_storage.clear()

        assert fresh_storage.get_all_prompts() == []
        assert fresh_storage.get_all_collections() == []

    def test_storage_is_usable_after_clear(self, fresh_storage):
        fresh_storage.clear()

        prompt = fresh_storage.create_prompt(Prompt(title="T", content="C"))

        assert fresh_storage.get_all_prompts() == [prompt]


def make_version(prompt_id: str, number: int) -> "models.PromptVersion":
    """Build a version snapshot for prompt_id with the given version number."""
    return models.PromptVersion(
        prompt_id=prompt_id, version_number=number, title=f"T{number}", content="C"
    )


class TestVersionStorage:
    """Tests for storing, reading and deleting prompt versions."""

    def test_get_versions_unknown_prompt_returns_empty_list(self, fresh_storage):
        assert fresh_storage.get_versions("does-not-exist") == []

    def test_add_version_returns_it_and_stores_it(self, fresh_storage):
        version = make_version("p1", 1)

        assert fresh_storage.add_version(version) == version
        assert fresh_storage.get_versions("p1") == [version]

    def test_get_versions_keeps_the_order_added(self, fresh_storage):
        first = fresh_storage.add_version(make_version("p1", 1))
        second = fresh_storage.add_version(make_version("p1", 2))

        assert fresh_storage.get_versions("p1") == [first, second]

    def test_get_versions_returns_only_that_prompts_versions(self, fresh_storage):
        mine = fresh_storage.add_version(make_version("p1", 1))
        fresh_storage.add_version(make_version("p2", 1))

        assert fresh_storage.get_versions("p1") == [mine]

    def test_get_versions_returns_a_new_list(self, fresh_storage):
        """Emptying the returned list must not empty the storage."""
        version = fresh_storage.add_version(make_version("p1", 1))

        fresh_storage.get_versions("p1").clear()

        assert fresh_storage.get_versions("p1") == [version]

    def test_get_version_returns_that_number(self, fresh_storage):
        fresh_storage.add_version(make_version("p1", 1))
        second = fresh_storage.add_version(make_version("p1", 2))

        assert fresh_storage.get_version("p1", 2) == second

    def test_get_version_missing_number_returns_none(self, fresh_storage):
        fresh_storage.add_version(make_version("p1", 1))

        assert fresh_storage.get_version("p1", 2) is None

    def test_get_version_unknown_prompt_returns_none(self, fresh_storage):
        assert fresh_storage.get_version("does-not-exist", 1) is None

    def test_delete_versions_removes_only_that_prompts_versions(self, fresh_storage):
        fresh_storage.add_version(make_version("p1", 1))
        other = fresh_storage.add_version(make_version("p2", 1))

        fresh_storage.delete_versions("p1")

        assert fresh_storage.get_versions("p1") == []
        assert fresh_storage.get_versions("p2") == [other]

    def test_delete_versions_unknown_prompt_does_nothing(self, fresh_storage):
        version = fresh_storage.add_version(make_version("p1", 1))

        fresh_storage.delete_versions("does-not-exist")

        assert fresh_storage.get_versions("p1") == [version]

    def test_clear_removes_versions(self, fresh_storage):
        fresh_storage.add_version(make_version("p1", 1))

        fresh_storage.clear()

        assert fresh_storage.get_versions("p1") == []