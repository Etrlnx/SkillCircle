"""LLM quiz generator (M4, README "Assessment"): skill + difficulty -> multiple-choice questions.

Generated questions are only drafts: an admin approves them into the bank before any quiz uses them.
Credentials come from the environment (ANTHROPIC_API_KEY or an `ant auth login` profile).
"""
import json

MODEL = "claude-opus-5-6"
DIFFICULTIES = ("easy", "medium", "hard")
MIN_OPTIONS, MAX_OPTIONS = 2, 6

_QUESTION = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
        "answer_index": {"type": "integer"},
        "explanation": {"type": "string"},
    },
    "required": ["prompt", "options", "answer_index", "explanation"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {"questions": {"type": "array", "items": _QUESTION}},
    "required": ["questions"],
    "additionalProperties": False,
}


class GenerationError(Exception):
    """The model gave nothing usable; the message is safe to show an admin."""


def clean_question(data):
    """The question's fields, trimmed, or ValueError. Used for generated and reviewer-edited questions."""
    prompt, options, answer = data.get("prompt"), data.get("options"), data.get("answer_index")
    explanation = data.get("explanation", "")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt is required")
    if (not isinstance(options, list) or not MIN_OPTIONS <= len(options) <= MAX_OPTIONS
            or not all(isinstance(o, str) and o.strip() for o in options)):
        raise ValueError(f"options must be {MIN_OPTIONS}-{MAX_OPTIONS} non-empty strings")
    options = [o.strip() for o in options]
    if len(set(options)) != len(options):
        raise ValueError("options must be different from each other")
    if not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer < len(options):
        raise ValueError("answer_index must point at one of the options")
    if not isinstance(explanation, str):
        raise ValueError("explanation must be text")
    return dict(prompt=prompt.strip(), options=options, answer_index=answer, explanation=explanation.strip())


def generate_questions(skill_name, difficulty, count, client=None):
    """Up to `count` valid draft questions. Raises GenerationError. `client` is for tests."""
    if client is None:
        try:
            import anthropic
        except ImportError:
            raise GenerationError("the anthropic package is not installed: pip install -r requirements.txt")
        client = anthropic.Anthropic()
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # a declined request is re-run on another model
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": (
                f"Write {count} {difficulty} multiple-choice questions that test a college student's knowledge "
                f"of {skill_name}. Each question has 4 options with exactly one correct answer, answer_index "
                "(counting from 0) and a short explanation. Each must be answerable from the text alone, and "
                "no two may test the same fact.")}],
        )
        if response.stop_reason != "end_turn":
            raise GenerationError(f"the model stopped early ({response.stop_reason}): try again")
        drafts = json.loads(next(b.text for b in reversed(response.content) if b.type == "text"))["questions"]
    except GenerationError:
        raise
    except Exception as e:  # SDK, credential and network errors; the SDK has already retried
        raise GenerationError(f"quiz generation failed ({type(e).__name__}: {e})") from e

    questions = []
    for draft in drafts[:count]:
        try:
            questions.append(clean_question(draft))
        except (ValueError, AttributeError):
            continue  # the schema can't express option counts or index range
    if not questions:
        raise GenerationError("the model returned no usable questions: try again")
    return questions
