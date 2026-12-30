"""The LLM calls: quiz questions (M4, docs/RULES.md "Assessment") and study plan text (M9, "AI tools").

Generated questions are only drafts: an admin approves them into the bank before any quiz uses them.
Study plan text is advice the learner can edit; the plan itself is built without it (core/plan.py).
Each call tries Ollama on this machine, then Groq if Ollama fails, then Gemini if Groq fails too. An admin can
put Gemini first instead (the others still follow).
A cloud model is used only if GEMINI_API_KEY or GROQ_API_KEY is set. What is sent to them is the prompt built
here: catalogue skill and goal names and study figures, never names, contact details or text typed by users.
"""
import json
import logging
import os
import time
import urllib.request

from flask import g, has_app_context

from .models import Setting, Skill, db

URL = "http://127.0.0.1:11434/api/chat"
MODEL = "qwen3.5:9b"
TIMEOUT = 300  # seconds; the first call also loads the model
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_TIMEOUT = 60  # seconds
GEMINI_TIMEOUT = 180  # seconds; it is the last resort, and its free tier has taken about two minutes
PLAN_WAIT = 80  # seconds for all of one request's study plan text: Cloudflare gives up on a request at about 100
PROVIDERS = ("ollama", "gemini")  # what an admin can choose to ask first
DIFFICULTIES = ("easy", "medium", "hard")
MIN_OPTIONS, MAX_OPTIONS = 2, 6

CONCEPTUAL = (" Every question must be conceptual: test why, when or how something works. Do not ask the "
              "student to calculate, work out what some code or numbers give, or recall a figure.")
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


def _post(body, url=URL, headers=None, timeout=TIMEOUT):
    """The JSON reply to a JSON request, by default a chat request to Ollama."""
    headers = {"Content-Type": "application/json", "User-Agent": "skillcircle",  # Groq blocks urllib's own agent
               **(headers or {})}
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _complete(reason, done):
    if reason != done:
        raise GenerationError(f"the model stopped early ({reason})")


def _gemini(prompt, schema, key, timeout):
    """Gemini's reply text."""
    body = dict(contents=[dict(parts=[dict(text=prompt)])], generationConfig=dict(
        responseFormat=dict(text=dict(mimeType="APPLICATION_JSON", schema=schema)),
        thinkingConfig=dict(thinkingLevel="LOW")))
    candidate = _post(body, GEMINI_URL, {"x-goog-api-key": key}, timeout)["candidates"][0]
    _complete(candidate["finishReason"], "STOP")
    return "".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought"))


def _groq(prompt, schema, key, timeout):
    """Groq's reply text."""
    body = dict(model=GROQ_MODEL, messages=[{"role": "user", "content": prompt}], reasoning_effort="low",
                response_format=dict(type="json_schema",
                                     json_schema=dict(name="reply", strict=True, schema=schema)))
    choice = _post(body, GROQ_URL, {"Authorization": f"Bearer {key}"}, timeout)["choices"][0]
    _complete(choice["finish_reason"], "stop")
    return choice["message"]["content"]


def _ollama(prompt, schema, client, timeout):
    """The local model's reply text."""
    body = dict(model=MODEL, messages=[{"role": "user", "content": prompt}], format=schema, stream=False,
                think=False, options={"num_ctx": 8192})  # the default window is too small for a long reply
    response = client(body) if client else _post(body, timeout=timeout)
    _complete(response["done_reason"], "stop")
    return response["message"]["content"]


def chosen_provider():
    """The admin's choice of model to ask first; Ollama until one is made."""
    row = db.session.get(Setting, "ai_provider") if has_app_context() else None
    return row.value if row else PROVIDERS[0]


def _check_names(names):
    """Only catalogue names may go into a prompt: anything else and nothing is sent, to any model."""
    if has_app_context() and not set(names) <= {s.name for s in Skill.query.all()}:
        raise GenerationError("not sent: a name in the request is not in the skill catalogue")


def _ask(prompt, schema, client, deadline=None):
    """The first model's answer to the prompt as JSON matching the schema. Raises GenerationError.

    `client` stands in for Ollama, and no cloud model is called. With a deadline (time.monotonic), the
    time left is shared between the models still to try.
    """
    models = [(f"Ollama ({MODEL})", _ollama, client, TIMEOUT)]
    models += [(name, call, key, timeout) for name, call, variable, timeout in
               (("Groq", _groq, "GROQ_API_KEY", GROQ_TIMEOUT), ("Gemini", _gemini, "GEMINI_API_KEY", GEMINI_TIMEOUT))
               if not client and (key := os.environ.get(variable))]
    if chosen_provider() == "gemini":
        models.sort(key=lambda model: model[0] != "Gemini")  # the sort keeps the others in order
    failures = []
    for i, (name, call, extra, timeout) in enumerate(models):
        if deadline:
            timeout = min(timeout, (deadline - time.monotonic()) / (len(models) - i))
            if timeout < 1:
                failures.append("out of time")
                break
        try:
            return json.loads(call(prompt, schema, extra, timeout))
        except Exception as e:  # no network, rate limit, server not running, timeout or a malformed reply
            failures.append(f"{name}: {type(e).__name__}: {e}")
            logging.getLogger(__name__).warning("%s", failures[-1])
    raise GenerationError("generation failed, try again. " + "; ".join(failures))


def generate_questions(skill_name, difficulty, count, client=None, conceptual=True):
    """Up to `count` valid draft questions. Raises GenerationError. `client` is for tests."""
    _check_names([skill_name])
    drafts = _ask(
        f"Write {count} {difficulty} multiple-choice questions that test a college student's knowledge "
        f"of {skill_name}. Each question has 4 options with exactly one correct answer, answer_index "
        "(counting from 0) and a short explanation. Each must be answerable from the text alone, and "
        "no two may test the same fact." + (CONCEPTUAL if conceptual else ""), SCHEMA, client)["questions"]

    questions = []
    for draft in drafts[:count]:
        try:
            questions.append(clean_question(draft))
        except (ValueError, AttributeError):
            continue  # the schema can't express option counts or index range
    if not questions:
        raise GenerationError("the model returned no usable questions: try again")
    return questions


def _plan_deadline():
    """One deadline for the whole web request, which may write more than one plan."""
    if not has_app_context():
        return time.monotonic() + PLAN_WAIT
    if "plan_deadline" not in g:
        g.plan_deadline = time.monotonic() + PLAN_WAIT
    return g.plan_deadline


def write_activities(goal_name, steps, client=None):
    """{skill id: {activities, revision}} for study plan steps. Raises GenerationError.

    steps: dicts with skill, name, hours and, for a stuck learner, weak (prerequisite names). Nothing
    identifying the learner is sent.
    """
    _check_names([goal_name, *(x["name"] for x in steps), *(w for x in steps for w in x.get("weak", ()))])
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
        "in `skill`.\n" + "\n".join(lines), PLAN_SCHEMA, client, _plan_deadline())["steps"]
    wanted = {x["skill"] for x in steps}
    texts = {d["skill"]: {k: d[k].strip()[:MAX_STEP_TEXT] for k in ("activities", "revision")}
             for d in drafts if d["skill"] in wanted}
    if not texts:
        raise GenerationError("the model returned no usable study plan text: try again")
    return texts
