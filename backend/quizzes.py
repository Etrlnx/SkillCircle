"""Question bank review and quizzes (M4, README "Assessment").

A quiz is stored when it is issued, so its questions can't be re-rolled or chosen by the client.
Placement, pre- and post-session answers update BKT mastery (core/bkt.py); practice does not.
"""
import random
from collections import Counter
from datetime import timedelta

from flask import Blueprint, abort, current_app, g, jsonify, request

from core.bkt import PLACEMENT_PRIOR, update

from .api import mastery_of
from .auth import admin_required, json_body, login_required
from .generator import DIFFICULTIES, GenerationError, clean_question, generate_questions
from .ledger import is_settled
from .models import LearningSession, Mastery, Question, Quiz, QuizAttempt, Skill, db, now
from .sessions import finish, locked_session, utc_now

bp = Blueprint("quizzes", __name__, url_prefix="/api")

PLACEMENT_QUESTIONS, PRE_QUESTIONS, POST_QUESTIONS, PRACTICE_QUESTIONS = 10, 3, 5, 5
SIZES = dict(placement=PLACEMENT_QUESTIONS, pre=PRE_QUESTIONS, post=POST_QUESTIONS, practice=PRACTICE_QUESTIONS)
MAX_GENERATE = 10
STATUSES = ("pending", "approved", "rejected")


def known_skill(skill_id):
    skill = db.session.get(Skill, skill_id) if isinstance(skill_id, str) else None
    if skill is None:
        abort(400, "unknown skill")
    return skill


# ---- question bank (admin) ------------------------------------------------------------------

def question_json(q):
    return dict(id=q.id, skill=q.skill_id, difficulty=q.difficulty, status=q.status, prompt=q.prompt,
                options=q.options, answer_index=q.answer_index, explanation=q.explanation)


@bp.post("/admin/questions/generate")
@admin_required
def generate():
    """Ask the LLM for draft questions; they wait as "pending" for review."""
    data = json_body()
    skill, difficulty, count = known_skill(data.get("skill")), data.get("difficulty"), data.get("count", 5)
    if difficulty not in DIFFICULTIES:
        abort(400, f"difficulty must be one of {', '.join(DIFFICULTIES)}")
    if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= MAX_GENERATE:
        abort(400, f"count must be a whole number from 1 to {MAX_GENERATE}")
    try:
        drafts = generate_questions(skill.name, difficulty, count, conceptual=skill.domain != "math")
    except GenerationError as e:
        current_app.logger.warning("%s", e)
        abort(502, str(e))
    questions = [Question(skill_id=skill.id, difficulty=difficulty, **d) for d in drafts]
    db.session.add_all(questions)
    db.session.commit()
    return jsonify([question_json(q) for q in questions]), 201


@bp.get("/admin/questions")
@admin_required
def list_questions():
    """The bank, optionally filtered by ?status= and ?skill=."""
    query = Question.query
    if request.args.get("status"):
        query = query.filter_by(status=request.args["status"])
    if request.args.get("skill"):
        query = query.filter_by(skill_id=request.args["skill"])
    return jsonify([question_json(q) for q in query.order_by(Question.id)])


@bp.put("/admin/questions/<int:question_id>")
@admin_required
def review_question(question_id):
    """Approve, reject and/or edit a question. Only the fields sent are changed."""
    data = json_body()
    q = db.session.get(Question, question_id)
    if q is None:
        abort(404, "no such question")
    merged = {**question_json(q), **data}
    if merged["status"] not in STATUSES:
        abort(400, f"status must be one of {', '.join(STATUSES)}")
    if merged["difficulty"] not in DIFFICULTIES:
        abort(400, f"difficulty must be one of {', '.join(DIFFICULTIES)}")
    try:
        fields = clean_question(merged)
    except ValueError as e:
        abort(400, str(e))
    for name, value in fields.items():
        setattr(q, name, value)
    q.status, q.difficulty = merged["status"], merged["difficulty"]
    db.session.commit()
    return jsonify(question_json(q))


# ---- quizzes --------------------------------------------------------------------------------

def check_window(s, kind):
    """A pre-quiz is taken before the session starts, a post-quiz after it ends."""
    if s.status == "cancelled" or s.status.startswith("no_show"):
        abort(409, "this session did not take place")
    if kind == "pre" and utc_now() >= s.starts_at:
        abort(409, "the pre-quiz closed when the session started")
    if kind == "post":
        if utc_now() < s.starts_at + timedelta(hours=s.hours):
            abort(409, "the post-quiz opens when the session ends")
        if not QuizAttempt.query.filter_by(session_id=s.id, user_id=s.learner_id, kind="pre").first():
            abort(409, "there is no pre-quiz for this session, so it can't have a post-quiz")


def draw_questions(user_id, skill_id, kind):
    """Random approved questions, spread across difficulties, ones the user hasn't been asked first.

    Placement only uses new questions, so retaking it can't be passed from memory. Practice shows
    answers, so it leaves out whatever is in the user's unfinished scored quizzes.
    """
    pool = Question.query.filter_by(skill_id=skill_id, status="approved").all()
    mine = Quiz.query.filter_by(user_id=user_id, skill_id=skill_id).all()
    seen = {i for quiz in mine for i in quiz.question_ids}
    if kind == "placement":
        pool = [q for q in pool if q.id not in seen]
    elif kind == "practice":
        pending = {i for quiz in mine if quiz.submitted_at is None and quiz.kind != "practice"
                   for i in quiz.question_ids}
        pool = [q for q in pool if q.id not in pending]

    size = SIZES[kind]
    if len(pool) < (1 if kind == "practice" else size):
        abort(409, "not enough approved questions for this skill yet")
    random.shuffle(pool)
    rank, keys = Counter(), {}
    for q in pool:
        old = q.id in seen
        keys[q.id] = (old, rank[old, q.difficulty])
        rank[old, q.difficulty] += 1
    return [q.id for q in sorted(pool, key=lambda q: keys[q.id])[:size]]


def quiz_json(quiz):
    """What the person taking the quiz sees: no answers."""
    questions = [db.session.get(Question, i) for i in quiz.question_ids]
    return dict(id=quiz.id, kind=quiz.kind, skill=quiz.skill_id, session_id=quiz.session_id,
                questions=[dict(id=q.id, difficulty=q.difficulty, prompt=q.prompt, options=q.options)
                           for q in questions])


@bp.post("/quizzes")
@login_required
def start_quiz():
    """Issue a quiz: {kind, skill} for placement and practice, {kind, session_id} for pre and post.

    Asking again before answering returns the same quiz.
    """
    data = json_body()
    kind, uid, session_id = data.get("kind"), g.user.id, None
    if kind not in tuple(SIZES):
        abort(400, f"kind must be one of {', '.join(SIZES)}")
    if kind in ("pre", "post"):
        session_id = data.get("session_id")
        s = db.session.get(LearningSession, session_id) if isinstance(session_id, int) else None
        if s is None or s.learner_id != uid:
            abort(404, "no such session")
        check_window(s, kind)
        if QuizAttempt.query.filter_by(session_id=s.id, user_id=uid, kind=kind).first():
            abort(409, f"you have already taken this {kind}-quiz")
        skill_id = s.skill_id
    else:
        skill_id = known_skill(data.get("skill")).id

    # ponytail: two simultaneous requests could each get a quiz; add a unique index if that gets abused
    quiz = Quiz.query.filter_by(user_id=uid, skill_id=skill_id, kind=kind, session_id=session_id,
                                submitted_at=None).first()
    if quiz is None:
        quiz = Quiz(user_id=uid, skill_id=skill_id, kind=kind, session_id=session_id,
                    question_ids=draw_questions(uid, skill_id, kind))
        db.session.add(quiz)
        db.session.commit()
    return jsonify(quiz_json(quiz)), 201


@bp.post("/quizzes/<int:quiz_id>/answers")
@login_required
def submit_quiz(quiz_id):
    """Grade {answers: [option index per question, in order]}; scored quizzes update mastery."""
    answers = json_body().get("answers")
    quiz = db.session.get(Quiz, quiz_id)
    if quiz is None or quiz.user_id != g.user.id:
        abort(404, "no such quiz")
    questions = [db.session.get(Question, i) for i in quiz.question_ids]
    if (not isinstance(answers, list) or len(answers) != len(questions)
            or not all(type(a) is int and 0 <= a < len(q.options) for a, q in zip(answers, questions))):
        abort(400, "send one option number for every question")
    s = locked_session(quiz.session_id) if quiz.session_id else None
    if s:
        check_window(s, quiz.kind)
        if QuizAttempt.query.filter_by(session_id=s.id, user_id=g.user.id, kind=quiz.kind).first():
            abort(409, f"you have already taken this {quiz.kind}-quiz")
    # claiming the quiz takes SQLite's write lock, so a double submit can't count twice
    if not Quiz.query.filter_by(id=quiz.id, submitted_at=None).update({"submitted_at": now()}):
        abort(409, "this quiz has already been answered")

    # a question the reviewer has since rejected may be wrong, so it doesn't count
    graded = [(q, a == q.answer_index) for q, a in zip(questions, answers) if q.status == "approved"]
    db.session.add_all(QuizAttempt(user_id=g.user.id, skill_id=quiz.skill_id, question_id=q.id,
                                   session_id=quiz.session_id, kind=quiz.kind, correct=correct)
                       for q, correct in graded)
    if quiz.kind != "practice" and graded:
        row = db.session.get(Mastery, (g.user.id, quiz.skill_id))
        if row is None:
            row = Mastery(user_id=g.user.id, skill_id=quiz.skill_id, p_known=PLACEMENT_PRIOR)
            db.session.add(row)
        for _, correct in graded:
            row.p_known = update(row.p_known, correct)
    db.session.flush()
    # a post-quiz can be the last thing a confirmed session was waiting for
    if quiz.kind == "post" and s.learner_confirmed and s.teacher_confirmed and not is_settled(s.id):
        finish(s)
    db.session.commit()

    result = dict(score=sum(c for _, c in graded), total=len(graded),
                  mastery=mastery_of(g.user.id).get(quiz.skill_id, 0.0))
    if quiz.kind == "practice":  # scored quizzes keep their answers secret, to stay usable
        result["review"] = [dict(id=q.id, correct=c, answer_index=q.answer_index, explanation=q.explanation)
                            for q, c in graded]
    return jsonify(result)
