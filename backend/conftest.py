"""Shared test setup: no test may reach a cloud model, or need the real question bank."""
import json

import pytest

import backend


@pytest.fixture(autouse=True)
def no_cloud_keys(monkeypatch):
    """Tests must never call an API, even on a machine that has the keys set."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)  # nor send email


@pytest.fixture(autouse=True)
def sample_questions(tmp_path, monkeypatch):
    """Stand in for the private question bank: ten made-up questions for every skill."""
    items = [dict(skill=s["id"], difficulty=("easy", "medium", "hard")[n % 3], prompt=f"{s['id']} sample {n}?",
                  options=["no", "yes"], answer_index=1, explanation="because")
             for s in json.loads(backend.SKILLS_FILE.read_text()) for n in range(10)]
    path = tmp_path / "questions.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    monkeypatch.setattr(backend, "QUESTIONS_FILE", path)
