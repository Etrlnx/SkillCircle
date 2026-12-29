"""Question bank review and quizzes (M4, README "Assessment").

A quiz is stored when it is issued, so its questions can't be re-rolled or chosen by the client.
Each quiz shows its questions and their options in its own order. Placement, pre- and post-session answers update
BKT mastery (core/bkt.py); practice does not. Placements
are rationed, so guessing again and again doesn't pay.

A unified test is a placement over the subtopics the user says they learned: the more and the deeper, the more
questions, and mastery can't pass the share of the skill they cover.

A teaching test is a harder quiz, open once the skill is mastered; passing it lets the user list the skill to teach.
It leaves mastery alone.

Exam mode is always on for a placement or teaching test, and on for a session's quizzes when its teacher asks. The browser
reports each time the student leaves; EXAM_STRIKES of them void the attempt. A deterrent, not proof.
"""
import os
import random
from collections import Counter
from datetime import timedelta

from flask import Blueprint, abort, current_app, g, jsonify, request

from core.bkt import grade
from core.skill_tree import MASTERED

from .api import SUBTOPICS, load_skills, mastery_of
from .auth import admin_required, json_body, login_required
from .generator import (DIFFICULTIES, PROVIDERS, GenerationError, chosen_provider, clean_question,
                        generate_questions)
from .ledger import is_settled
from .models import (LearningSession, Mastery, Question, Quiz, QuizAttempt, QuizStrikes, SessionExam, Skill, User,
                     QuestionSubtopic, Setting, TeachingQuiz, UnifiedQuiz, db, locked, now)
from .sessions import finish, locked_session, record_after, utc_now

bp = Blueprint("quizzes", __name__, url_prefix="/api")

PLACEMENT_QUESTIONS, PRE_QUESTIONS, POST_QUESTIONS, PRACTICE_QUESTIONS = 10, 3, 5, 5
SHORT_PLACEMENT, LONG_PLACEMENT = 5, 20
SIZES = dict(placement=PLACEMENT_QUESTIONS, pre=PRE_QUESTIONS, post=POST_QUESTIONS, practice=PRACTICE_QUESTIONS)
# languages, music, speaking and the design tools get the short placement quiz
SHORT_SKILLS = frozenset({"figma", "ui_ux", "photoshop", "guitar", "music_theory", "public_speaking", "spanish",
                          "japanese"})
LONG_SKILLS_BENEATH = 4  # a skill with this many skills under it gets the long placement quiz
LONG_HARD = 8            # hard questions, which apply those skills, in a long placement quiz
RETAKE_SHARE = 0.5       # a placement scored at or under this share repeats what was missed
EXAM_STRIKES = 5
TEACH_QUESTIONS, TEACH_PASS = 10, 8  # medium and hard only: guessing passes about 0.04% of the time
TEACH_IDS = db.select(TeachingQuiz.quiz_id)
# placements a student may finish (voided ones too) per skill in any window of this length
PLACEMENT_TRIES, PLACEMENT_WINDOW = 3, timedelta(days=7)
VOIDED = "this attempt is void: you reached 5 strikes in exam mode"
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
        drafts = generate_questions(skill.name, difficulty, count, conceptual=skill.domain != "math" and difficulty != "hard")
    except GenerationError as e:
        current_app.logger.warning("%s", e)
        abort(502, str(e))
    questions = [Question(skill_id=skill.id, difficulty=difficulty, **d) for d in drafts]
    db.session.add_all(questions)
    db.session.commit()
    return jsonify([question_json(q) for q in questions]), 201


@bp.get("/admin/ai-provider")
@admin_required
def get_provider():
    return jsonify(provider=chosen_provider())


@bp.put("/admin/ai-provider")
@admin_required
def set_provider():
    """Which model to ask first: {provider: "ollama" | "gemini"}. The Gemini key stays in the environment."""
    provider = json_body().get("provider")
    if provider not in PROVIDERS:
        abort(400, f"provider must be one of {', '.join(PROVIDERS)}")
    if provider == "gemini" and not os.environ.get("GEMINI_API_KEY"):
        abort(409, "set GEMINI_API_KEY on the server first")
    db.session.merge(Setting(key="ai_provider", value=provider))
    db.session.commit()
    return jsonify(provider=provider)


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


def placement_size(skill_id):
    if len(load_skills()[1].learning_path(skill_id, {})) > LONG_SKILLS_BENEATH:  # the path includes the skill
        return LONG_PLACEMENT
    return SHORT_PLACEMENT if skill_id in SHORT_SKILLS else PLACEMENT_QUESTIONS


def missed_questions(user_id, skill_id):
    """Questions the next placement must repeat: those missed last time, unless more than half were right."""
    voided = db.select(QuizStrikes.quiz_id).where(QuizStrikes.strikes >= EXAM_STRIKES)
    last = (Quiz.query.filter_by(user_id=user_id, skill_id=skill_id, kind="placement")
            .filter(Quiz.submitted_at.is_not(None), Quiz.id.not_in(voided), Quiz.id.not_in(TEACH_IDS)).order_by(Quiz.id.desc()).first())
    if last is None:
        return set()
    attempts = QuizAttempt.query.filter_by(user_id=user_id, skill_id=skill_id, kind="placement")
    latest = {a.question_id: a.correct for a in attempts.order_by(QuizAttempt.id)}
    graded = [i for i in last.question_ids if i in latest]
    if sum(latest[i] for i in graded) > RETAKE_SHARE * len(graded):
        return set()
    return {i for i in graded if not latest[i]}


def draw_unified(user_id, skill_id, subtopics):
    """For each chosen subtopic, one question more than its depth: new ones first, practice ones last."""
    practice = {q.id for q in Question.query.filter_by(skill_id=skill_id, status="approved")
                .order_by(Question.id).limit(PRACTICE_QUESTIONS)}
    seen = {i for quiz in Quiz.query.filter_by(user_id=user_id, skill_id=skill_id) for i in quiz.question_ids}
    missed = missed_questions(user_id, skill_id)
    chosen = []
    for topic in SUBTOPICS[skill_id]:
        if topic["id"] not in subtopics:
            continue
        pool = [q.id for q in Question.query.join(QuestionSubtopic, QuestionSubtopic.question_id == Question.id)
                .filter(Question.skill_id == skill_id, Question.status == "approved",
                        QuestionSubtopic.subtopic == topic["id"])]
        if len(pool) < 2:
            abort(409, "not enough approved questions for this skill yet")
        random.shuffle(pool)
        pool.sort(key=lambda i: (i not in missed, i in practice, i in seen))
        chosen += pool[:topic["depth"] + 1]
    return random.sample(chosen, len(chosen))


def coverage(skill_id, question_ids):
    """The share of the skill's depth that these questions touch."""
    touched = {row.subtopic for row in QuestionSubtopic.query.filter(QuestionSubtopic.question_id.in_(question_ids))}
    return (sum(t["depth"] for t in SUBTOPICS[skill_id] if t["id"] in touched)
            / sum(t["depth"] for t in SUBTOPICS[skill_id]))


def draw_questions(user_id, skill_id, kind):
    """The approved questions for a new quiz, in random order.

    Practice is always the same set: the skill's first PRACTICE_QUESTIONS. Scored quizzes keep off that set
    while the bank has enough besides it, as practice shows the answers. A placement repeats what was missed
    last time (missed_questions) and fills up with questions not asked before, spread across difficulties.
    """
    pool = Question.query.filter_by(skill_id=skill_id, status="approved").order_by(Question.id).all()
    practice = {q.id for q in pool[:PRACTICE_QUESTIONS]}
    mine = Quiz.query.filter_by(user_id=user_id, skill_id=skill_id).all()
    if kind == "practice":
        unfinished = {i for quiz in mine if quiz.submitted_at is None and quiz.kind != "practice"
                      for i in quiz.question_ids}
        if not practice:
            abort(409, "not enough approved questions for this skill yet")
        if practice & unfinished:
            abort(409, "finish your open quiz on this skill first: it uses some of the practice questions")
        return random.sample(sorted(practice), len(practice))
    if kind == "teach":
        if len(pool) < TEACH_QUESTIONS:
            abort(409, "not enough approved questions for this skill yet")
        seen = {i for quiz in mine for i in quiz.question_ids}
        random.shuffle(pool)  # the sort keeps the shuffle within each group
        # ponytail: a thin bank is filled up with practice or easy questions, last; bank 10 more medium and hard
        # ones per skill to stop that
        pool.sort(key=lambda q: (q.difficulty == "easy", q.id in practice, q.id in seen))
        return random.sample([q.id for q in pool[:TEACH_QUESTIONS]], TEACH_QUESTIONS)

    size = placement_size(skill_id) if kind == "placement" else SIZES[kind]
    # a long quiz still opens with 10 approved, so a bank that is half reviewed does not lock the skill
    if len(pool) < min(size, PLACEMENT_QUESTIONS):
        abort(409, "not enough approved questions for this skill yet")
    missed = missed_questions(user_id, skill_id) if kind == "placement" else set()
    seen = {i for quiz in mine for i in quiz.question_ids}
    random.shuffle(pool)
    rank, keys = Counter(), {}
    for q in pool:
        # before and after a session, a new question matters more than keeping off the practice set
        group = (q.id not in missed, q.id in practice, q.id in seen)
        if kind != "placement":
            group = (q.id in seen, q.id in practice)
        keys[q.id] = (group, rank[group, q.difficulty])
        rank[group, q.difficulty] += 1
    ordered = sorted(pool, key=lambda q: keys[q.id])

    chosen = [q for q in ordered if q.id in missed]
    if size == LONG_PLACEMENT:
        short_of = max(0, LONG_HARD - sum(q.difficulty == "hard" for q in chosen))
        chosen += [q for q in ordered if q.difficulty == "hard" and q not in chosen][:short_of]
        ordered = sorted(ordered, key=lambda q: q.difficulty == "hard")  # then easy and medium
    chosen += [q for q in ordered if q not in chosen]
    return random.sample([q.id for q in chosen[:size]], len(chosen[:size]))


def option_order(quiz_id, question):
    """The order this quiz shows a question's options in: fixed for the quiz, different between quizzes."""
    count = len(question.options)
    return random.Random(f"{quiz_id}:{question.id}").sample(range(count), count)


def exam_on(quiz):
    return quiz.kind == "placement" or (
        quiz.session_id is not None and db.session.get(SessionExam, quiz.session_id) is not None)


def quiz_json(quiz):
    """What the person taking the quiz sees: no answers."""
    questions = [db.session.get(Question, i) for i in quiz.question_ids]
    taken = db.session.get(QuizStrikes, quiz.id)
    kind = ("teach" if db.session.get(TeachingQuiz, quiz.id)
            else "unified" if db.session.get(UnifiedQuiz, quiz.id) else quiz.kind)
    return dict(id=quiz.id, kind=kind, skill=quiz.skill_id, session_id=quiz.session_id,
                exam=exam_on(quiz), started=taken is not None, strikes=taken.strikes if taken else 0,
                questions=[dict(id=q.id, difficulty=q.difficulty, prompt=q.prompt,
                                options=[q.options[i] for i in option_order(quiz.id, q)])
                           for q in questions])


@bp.post("/quizzes")
@login_required
def start_quiz():
    """Issue a quiz: {kind, skill} for placement, teach and practice, {kind, skill, subtopics} for unified, {kind, session_id} for pre and post.

    Asking again before answering returns the same quiz.
    """
    data = json_body()
    kind, uid, session_id = data.get("kind"), g.user.id, None
    if kind not in (*SIZES, "teach", "unified"):
        abort(400, f"kind must be one of {', '.join(SIZES)}, teach, unified")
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
    teach, subtopics = kind == "teach", None
    if kind == "unified":  # a placement in all but its questions, so it shares the placement's tries
        subtopics, known = data.get("subtopics"), {t["id"] for t in SUBTOPICS.get(skill_id, [])}
        if not isinstance(subtopics, list) or not subtopics or not all(t in known for t in subtopics):
            abort(400, "choose the topics you have learned")
        kind = "placement"
    if teach:
        if mastery_of(uid).get(skill_id, 0.0) < MASTERED:
            abort(409, "master the skill before taking its teaching test")
        kind = "placement"

    locked(User, uid)  # so requests sent at once can't each get a quiz, and with it another try
    same_sort = Quiz.id.in_(TEACH_IDS) if teach else Quiz.id.not_in(TEACH_IDS)
    quiz = Quiz.query.filter_by(user_id=uid, skill_id=skill_id, kind=kind, session_id=session_id,
                                submitted_at=None).filter(same_sort).first()
    if quiz is None:
        if kind == "placement" and Quiz.query.filter(
                Quiz.user_id == uid, Quiz.skill_id == skill_id, Quiz.kind == kind,
                Quiz.submitted_at > now() - PLACEMENT_WINDOW, same_sort).count() >= PLACEMENT_TRIES:
            abort(429, "you have used your 3 teaching test tries for this skill: try again in a few days" if teach
                  else "you have used your 3 placement tries for this skill: try again in a few days")
        quiz = Quiz(user_id=uid, skill_id=skill_id, kind=kind, session_id=session_id,
                    question_ids=draw_unified(uid, skill_id, subtopics) if subtopics
                    else draw_questions(uid, skill_id, "teach" if teach else kind))
        db.session.add(quiz)
        if subtopics:
            db.session.flush()
            db.session.add(UnifiedQuiz(quiz_id=quiz.id, subtopics=subtopics))
        if teach:
            db.session.flush()
            db.session.add(TeachingQuiz(quiz_id=quiz.id))
        db.session.commit()
    return jsonify(quiz_json(quiz)), 201


@bp.post("/quizzes/<int:quiz_id>/exam")
@login_required
def exam_event(quiz_id):
    """Exam mode, {event}: "start" (also after a reload), "leave" (a strike) or "return".

    One exit costs one strike: nothing more is counted until "return" or the next "start". Starting an exam
    that was already started is itself a strike, unless the exit that led here was counted already.
    """
    event = json_body().get("event")
    if event not in ("start", "leave", "return"):
        abort(400, "event must be start, leave or return")
    quiz = locked(Quiz, quiz_id)  # so two reports at once can't count as one, or land after a submit
    if quiz is None or quiz.user_id != g.user.id:
        abort(404, "no such quiz")
    if not exam_on(quiz):
        abort(400, "exam mode is off for this quiz")
    row = db.session.get(QuizStrikes, quiz.id, populate_existing=True)
    if quiz.submitted_at is not None:
        abort(409, VOIDED if row and row.strikes >= EXAM_STRIKES else "this quiz has already been answered")
    if event == "start":
        if row is None:
            row = QuizStrikes(quiz_id=quiz.id, strikes=0)
            db.session.add(row)
        elif not row.away:
            row.strikes += 1
        row.away = False
    elif row is None:
        abort(409, "the exam has not been started")
    elif event == "return":
        row.away = False
    elif not row.away:
        row.strikes += 1
        row.away = True
    void = row.strikes >= EXAM_STRIKES
    if void:  # closed with nothing graded, so mastery stays as it was
        quiz.submitted_at = now()
    db.session.commit()
    return jsonify(strikes=row.strikes, void=void)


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
    if exam_on(quiz) and db.session.get(QuizStrikes, quiz.id) is None:
        abort(409, "the exam has not been started")
    s = locked_session(quiz.session_id) if quiz.session_id else None
    if s:
        check_window(s, quiz.kind)
        if QuizAttempt.query.filter_by(session_id=s.id, user_id=g.user.id, kind=quiz.kind).first():
            abort(409, f"you have already taken this {quiz.kind}-quiz")
    # claiming the quiz takes SQLite's write lock, so a double submit can't count twice
    if not Quiz.query.filter_by(id=quiz.id, submitted_at=None).update({"submitted_at": now()}):
        row = db.session.get(QuizStrikes, quiz.id)
        abort(409, VOIDED if row and row.strikes >= EXAM_STRIKES else "this quiz has already been answered")

    # a question the reviewer has since rejected may be wrong, so it doesn't count
    graded = [(q, option_order(quiz.id, q)[a] == q.answer_index)  # a is the position the student saw
              for q, a in zip(questions, answers) if q.status == "approved"]
    test = db.session.get(TeachingQuiz, quiz.id)
    if test:  # pass or fail only: no attempts recorded and mastery as it was
        test.passed = sum(correct for _, correct in graded) >= TEACH_PASS
        db.session.commit()
        return jsonify(score=sum(correct for _, correct in graded), total=len(graded), passed=test.passed,
                       mastery=mastery_of(g.user.id).get(quiz.skill_id, 0.0))
    db.session.add_all(QuizAttempt(user_id=g.user.id, skill_id=quiz.skill_id, question_id=q.id,
                                   session_id=quiz.session_id, kind=quiz.kind, correct=correct)
                       for q, correct in graded)
    if quiz.kind != "practice" and graded:
        row = db.session.get(Mastery, (g.user.id, quiz.skill_id))
        p_known = grade(row.p_known if row else None, quiz.kind, [correct for _, correct in graded])
        if db.session.get(UnifiedQuiz, quiz.id):
            capped = min(p_known, coverage(quiz.skill_id, [question.id for question, _ in graded]))
            # testing part of a skill proves no more than that part, but takes nothing from an earlier result
            p_known = max(capped, min(row.p_known, p_known)) if row and capped < p_known else capped
        if row is None:
            db.session.add(Mastery(user_id=g.user.id, skill_id=quiz.skill_id, p_known=p_known))
        else:
            row.p_known = p_known
    db.session.flush()
    if quiz.kind == "post":  # now, not at confirmation: by then later sessions may have added to it
        record_after(s)
    # a post-quiz can be the last thing a confirmed session was waiting for
    if quiz.kind == "post" and s.learner_confirmed and s.teacher_confirmed and not is_settled(s.id):
        finish(s)
    db.session.commit()

    result = dict(score=sum(c for _, c in graded), total=len(graded),
                  mastery=mastery_of(g.user.id).get(quiz.skill_id, 0.0))
    if quiz.kind == "practice":  # scored quizzes keep their answers secret, to stay usable
        result["review"] = [dict(id=q.id, correct=c, explanation=q.explanation,
                                 answer_index=option_order(quiz.id, q).index(q.answer_index))
                            for q, c in graded]
    return jsonify(result)
