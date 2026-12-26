"""The Claude calls: quiz questions (M4, README "Assessment") and study plan text (M9, "AI tools").

Generated questions are only drafts: an admin approves them into the bank before any quiz uses them.
Study plan text is advice the learner can edit; the plan itself is built without it (core/plan.py).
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


_STEP_TEXT = {
    "type": "object",
    "properties": {"skill": {"type": "string"}, "activities": {"type": "string"}, "revision": {"type": "string"}},
    "required": ["skill", "activities", "revision"],
    "additionalProperties": False,
}
PLAN_SCHEMA = {
    "type": "object",
    "properties": {"steps": {"type": "array", "items": _STEP_TEXT}},
    "required": ["steps"],
    "additionalProperties": False,
}
MAX_STEP_TEXT = 2000  # characters, for generated and learner-edited study plan text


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


def _ask(prompt, schema, client):
    """Claude's answer to the prompt as JSON matching the schema. Raises GenerationError."""
    if client is None:
        try:
            import anthropic
        except ImportError:
            raise GenerationError("the anthropic package is not installed: pip install -r requirements.txt")
    try:
        client = client or anthropic.Anthropic()  # raises on a broken credentials setup
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # a declined request is re-run on another model
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        if response.stop_reason != "end_turn":
            raise GenerationError(f"the model stopped early ({response.stop_reason}): try again")
        return json.loads(next(b.text for b in reversed(response.content) if b.type == "text"))
    except GenerationError:
        raise
    except Exception as e:  # SDK, credential and network errors; the SDK has already retried
        raise GenerationError(f"generation failed ({type(e).__name__}: {e})") from e


def generate_questions(skill_name, difficulty, count, client=None):
    """Up to `count` valid draft questions. Raises GenerationError. `client` is for tests."""
    drafts = _ask(
        f"Write {count} {difficulty} multiple-choice questions that test a college student's knowledge "
        f"of {skill_name}. Each question has 4 options with exactly one correct answer, answer_index "
        "(counting from 0) and a short explanation. Each must be answerable from the text alone, and "
        "no two may test the same fact.", SCHEMA, client)["questions"]

    questions = []
    for draft in drafts[:count]:
        try:
            questions.append(clean_question(draft))
        except (ValueError, AttributeError):
            continue  # the schema can't express option counts or index range
    if not questions:
        raise GenerationError("the model returned no usable questions: try again")
    return questions


def write_activities(goal_name, steps, client=None):
    """{skill id: {activities, revision}} for study plan steps. Raises GenerationError.

    steps: dicts with skill, name, hours and, for a stuck learner, weak (prerequisite names). Nothing
    identifying the learner is sent.
    """
    lines = []
    for x in steps:
        line = f"- {x['skill']}: {x['name']}, about {x['hours']:g} hours"
        if x.get("stuck"):
            line += "; the learner has used the expected hours with little progress, so suggest a different approach"
            if x.get("weak"):
                line += f" and shoring up {', '.join(x['weak'])} first"
        lines.append(line)
    drafts = _ask(
        f"A college student is working towards {goal_name}. For each study step below, write `activities`: "
        "2 or 3 hands-on practice activities that fit the hours, and `revision`: 1 or 2 suggestions for "
        "revising it later. Plain text, one item per line, no markdown. Put the step's id (before the colon) "
        "in `skill`.\n" + "\n".join(lines), PLAN_SCHEMA, client)["steps"]
    wanted = {x["skill"] for x in steps}
    texts = {d["skill"]: {k: d[k].strip()[:MAX_STEP_TEXT] for k in ("activities", "revision")}
             for d in drafts if d["skill"] in wanted}
    if not texts:
        raise GenerationError("the model returned no usable study plan text: try again")
    return texts
