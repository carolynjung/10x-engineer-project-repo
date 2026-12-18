"""Unit tests for the pure helper functions in app/utils.py."""

from datetime import datetime

import pytest

from app.models import Prompt
from app.utils import (
    extract_variables,
    filter_prompts_by_collection,
    search_prompts,
    sort_prompts_by_date,
    validate_prompt_content,
)


def make_prompt(title="T", day=1, **fields):
    """Build a prompt created on the given day of January 2026."""
    return Prompt(title=title, content="C", created_at=datetime(2026, 1, day), **fields)


class TestSortPromptsByDate:
    """Tests for sort_prompts_by_date()."""

    def test_sorts_newest_first_by_default(self):
        old, middle, new = make_prompt(day=1), make_prompt(day=2), make_prompt(day=3)

        assert sort_prompts_by_date([middle, old, new]) == [new, middle, old]

    def test_sorts_oldest_first_when_not_descending(self):
        old, middle, new = make_prompt(day=1), make_prompt(day=2), make_prompt(day=3)

        assert sort_prompts_by_date([middle, old, new], descending=False) == [old, middle, new]

    def test_returns_a_new_list_and_leaves_the_input_unchanged(self):
        old, new = make_prompt(day=1), make_prompt(day=2)
        prompts = [old, new]

        result = sort_prompts_by_date(prompts)

        assert result == [new, old]
        assert prompts == [old, new]

    def test_prompts_with_equal_dates_keep_their_order(self):
        first, second = make_prompt("First"), make_prompt("Second")

        assert sort_prompts_by_date([first, second]) == [first, second]

    def test_empty_list(self):
        assert sort_prompts_by_date([]) == []

    def test_item_that_is_not_a_prompt_raises_attribute_error(self):
        with pytest.raises(AttributeError, match="created_at"):
            sort_prompts_by_date(["not a prompt"])


class TestFilterPromptsByCollection:
    """Tests for filter_prompts_by_collection()."""

    def test_returns_only_matching_prompts_in_order(self):
        first = make_prompt("First", collection_id="writing")
        other = make_prompt("Other", collection_id="coding")
        no_collection = make_prompt("None")
        second = make_prompt("Second", collection_id="writing")

        result = filter_prompts_by_collection([first, other, no_collection, second], "writing")

        assert result == [first, second]

    @pytest.mark.parametrize("collection_id", ["does-not-exist", "WRITING", "writ", ""])
    def test_only_an_exact_match_counts(self, collection_id):
        prompts = [make_prompt(collection_id="writing"), make_prompt()]

        assert filter_prompts_by_collection(prompts, collection_id) == []

    def test_empty_list(self):
        assert filter_prompts_by_collection([], "writing") == []

    @pytest.mark.parametrize("collection_id", [None, 123])
    def test_non_string_id_raises_type_error(self, collection_id):
        with pytest.raises(TypeError, match="collection_id must be a string."):
            filter_prompts_by_collection([make_prompt()], collection_id)


class TestSearchPrompts:
    """Tests for search_prompts()."""

    @pytest.mark.parametrize("query", ["email", "EMAIL", "mai"])
    def test_matches_title_or_description_ignoring_case(self, query):
        in_title = make_prompt("Email writer")
        in_description = make_prompt("Reply", description="Answers an EMAIL")
        neither = make_prompt("Translate", description="Changes language")

        result = search_prompts([in_title, in_description, neither], query)

        assert result == [in_title, in_description]

    def test_does_not_search_content(self):
        prompt = Prompt(title="T", content="Write an email")

        assert search_prompts([prompt], "email") == []

    def test_prompt_matching_twice_is_returned_once(self):
        prompt = make_prompt("Email", description="An email helper")

        assert search_prompts([prompt], "email") == [prompt]

    def test_special_characters_are_matched_literally(self):
        """The query is plain text, not a pattern, so "." does not match every title."""
        with_dot, without_dot = make_prompt("v2.0"), make_prompt("v210")

        assert search_prompts([with_dot, without_dot], "2.0") == [with_dot]

    def test_empty_query_matches_every_prompt(self):
        prompts = [make_prompt("First"), make_prompt("Second")]

        assert search_prompts(prompts, "") == prompts

    def test_empty_list(self):
        assert search_prompts([], "email") == []

    def test_none_query_raises_attribute_error(self):
        with pytest.raises(AttributeError, match="lower"):
            search_prompts([make_prompt()], None)


class TestValidatePromptContent:
    """Tests for validate_prompt_content(): at least 10 characters after trimming."""

    @pytest.mark.parametrize("length, expected", [(9, False), (10, True), (11, True)])
    def test_length_boundary(self, length, expected):
        assert validate_prompt_content("x" * length) is expected

    @pytest.mark.parametrize("length, expected", [(9, False), (10, True)])
    def test_outer_whitespace_is_not_counted(self, length, expected):
        assert validate_prompt_content("  \n" + "x" * length + "\t  ") is expected

    def test_inner_whitespace_is_counted(self):
        assert validate_prompt_content("abcd efghi") is True

    @pytest.mark.parametrize("content", ["", " " * 20, "\n\t", None])
    def test_empty_blank_or_none_is_invalid(self, content):
        assert validate_prompt_content(content) is False


class TestExtractVariables:
    """Tests for extract_variables()."""

    @pytest.mark.parametrize("content, expected", [
        ("Review {{code}}", ["code"]),
        ("Hi {{name}}, see {{doc_id}}", ["name", "doc_id"]),
        ("{{name}} and {{name}}", ["name", "name"]),
        ("{{Name}} and {{name}}", ["Name", "name"]),
        ("{{a}}{{b2}}", ["a", "b2"]),
        ("{{{name}}}", ["name"]),
    ])
    def test_finds_variables_in_order_with_repeats(self, content, expected):
        assert extract_variables(content) == expected

    @pytest.mark.parametrize("content", [
        "",
        "No variables here",
        "{name}",
        "{{name}",
        "{{}}",
        "{{ name }}",
        "{{first name}}",
        "{{first-name}}",
    ])
    def test_returns_empty_list_when_nothing_matches(self, content):
        assert extract_variables(content) == []

    def test_none_raises_type_error(self):
        with pytest.raises(TypeError):
            extract_variables(None)
