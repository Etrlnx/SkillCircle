"""Shared test setup: no test may reach a cloud model."""
import pytest


@pytest.fixture(autouse=True)
def no_cloud_keys(monkeypatch):
    """Tests must never call an API, even on a machine that has the keys set."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
