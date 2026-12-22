"""Shared pytest fixtures for the PromptLab tests."""

from datetime import datetime, timedelta
from typing import Dict, Iterator

import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.storage import Storage, storage


class FakeClock:
    """
    A clock that only moves when a test tells it to.

    Attributes:
        now (datetime): The time the app sees, as a naive UTC datetime.
        step (int): Seconds the clock moves forward after each read; 0 keeps it stopped.
    """

    def __init__(self, start: datetime) -> None:
        """
        Stop the clock at the given time.

        Args:
            start (datetime): The first time the clock reports.
        """
        self.now = start
        self.step = 0

    def advance(self, seconds: int) -> None:
        """
        Move the clock forward.

        Args:
            seconds (int): How many seconds to add to the current fake time.
        """
        self.now += timedelta(seconds=seconds)

    def read(self) -> datetime:
        """
        Return the current fake time, then move it forward by step seconds.

        Returns:
            datetime: The fake time before this read moved it.
        """
        current = self.now
        self.now += timedelta(seconds=self.step)
        return current


# ============== App and Storage ==============

@pytest.fixture
def client() -> TestClient:
    """Return a test client that calls the app directly, with no running server."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def clear_storage() -> Iterator[None]:
    """Empty the shared storage before and after every test, so tests stay independent."""
    storage.clear()
    yield
    storage.clear()


@pytest.fixture
def fresh_storage() -> Storage:
    """Return a new, empty Storage that is separate from the one the app uses."""
    return Storage()


# ============== Time ==============

@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """
    Replace the app's clock with one stopped at 2026-01-01 12:00:00 UTC.

    Patches datetime inside app.models rather than get_current_time, because the
    models and api.py already hold their own references to that function.

    Args:
        monkeypatch (pytest.MonkeyPatch): Restores the real clock after the test.

    Returns:
        FakeClock: The fake clock; call advance() to move time forward, or set step
        to make every read move it forward.
    """
    fake_clock = FakeClock(datetime(2026, 1, 1, 12, 0, 0))

    class FakeDatetime(datetime):
        """A datetime whose utcnow() reads the fake clock."""

        @classmethod
        def utcnow(cls) -> datetime:
            """Return the fake clock's time instead of the real time."""

            #return fake_clock.now
            return fake_clock.read()

    monkeypatch.setattr("app.models.datetime", FakeDatetime)
    return fake_clock


# ============== Request Data ==============

@pytest.fixture
def sample_prompt_data() -> Dict[str, str]:
    """Return a valid body for POST /prompts, with no collection."""
    return {
        "title": "Code Review Prompt",
        "content": "Review the following code and provide feedback:\n\n{{code}}",
        "description": "A prompt for AI code review"
    }


@pytest.fixture
def sample_collection_data() -> Dict[str, str]:
    """Return a valid body for POST /collections."""
    return {
        "name": "Development",
        "description": "Prompts for development tasks"
    }


# ============== Data Created Through the API ==============

@pytest.fixture
def created_prompt(client: TestClient, sample_prompt_data: Dict[str, str]) -> dict:
    """Create a prompt with no collection through the API and return its JSON."""
    response = client.post("/prompts", json=sample_prompt_data)
    assert response.status_code == 201
    return response.json()


@pytest.fixture
def created_collection(client: TestClient, sample_collection_data: Dict[str, str]) -> dict:
    """Create a collection through the API and return its JSON."""
    response = client.post("/collections", json=sample_collection_data)
    assert response.status_code == 201
    return response.json()

