"""Demo data for DEMO.md (M11): a few students ready to match, swap, form a cycle and finish a session.

`flask --app backend seed-demo` fills an empty database. It approves the starter questions without review
and gives every account the same password, so it is for a throwaway database only.
"""
import secrets
from datetime import timedelta

from werkzeug.security import generate_password_hash

from .ledger import give_starter_credits
from .models import (Availability, LearningGoal, LearningSession, Mastery, MatchRequest, Question, Quiz,
                     QuizAttempt, SessionMastery, SkillOffered, StudentProfile, User, UserLanguage, db,
                     grant_teaching_pass, now, utc_now)

MORNING, AFTERNOON, EVENING = range(6, 12), range(12, 16), range(16, 22)  # hours
# name: (free hours every day, skills passed (prerequisites first), skills taught, skills wanted)
PEOPLE = {
    "asha": ((MORNING, EVENING), ["sql"], ["sql"], ["pandas"]),             # swaps with ben
    "ben": ((MORNING, AFTERNOON, EVENING), ["python_basics", "pandas"], ["pandas"], ["sql"]),
    "chitra": ((EVENING,), ["python_basics", "pandas", "git"], ["pandas", "git"], ["statistics"]),
    "dev": ((EVENING,), ["statistics"], ["statistics"], ["linear_algebra"]),  # chitra, dev, esha: a cycle
    "esha": ((EVENING,), ["linear_algebra"], ["linear_algebra"], ["git"]),
    "admin": ((), [], [], []),
}
PRE_QUIZ = (True, False, False)  # asha's answers before the session that is waiting to be finished


def seed_demo(password=None):
    """Create the demo accounts and one past session awaiting its post-quiz; returns (emails, password).

    Needs the starter questions to be in the bank already, and a database with no users.
    """
    if User.query.first():
        raise ValueError("seed-demo needs an empty database: point DATABASE_URL at a new one")
    password = password or secrets.token_urlsafe(9)
    hashed = generate_password_hash(password)
    ids = {}
    for name, (slots, passed, teaches, wants) in PEOPLE.items():
        user = User(email=f"{name}@demo.test", password_hash=hashed, consented_at=now(),
                    role="admin" if name == "admin" else "student")
        db.session.add(user)
        db.session.flush()
        uid = ids[name] = user.id
        db.session.add(StudentProfile(user_id=uid, name=name.title()))
        db.session.add(UserLanguage(user_id=uid, language="english"))
        db.session.add_all(Availability(user_id=uid, day=d, hour=h) for d in range(7) for block in slots for h in block)
        db.session.add_all(Mastery(user_id=uid, skill_id=k, p_known=0.95) for k in passed)
        db.session.add_all(SkillOffered(user_id=uid, skill_id=k, reported_level=4) for k in teaches)
        for k in teaches:
            grant_teaching_pass(uid, k)
        db.session.add_all(LearningGoal(user_id=uid, skill_id=k, target_level=4) for k in wants)
        give_starter_credits(uid)

    # yesterday Chitra taught Asha pandas: the post-quiz and both confirmations are left to the demo
    asha, chitra = ids["asha"], ids["chitra"]
    db.session.add(MatchRequest(learner_id=asha, teacher_id=chitra, skill_id="pandas", status="accepted"))
    s = LearningSession(learner_id=asha, teacher_id=chitra, skill_id="pandas", hours=1.0,
                        starts_at=utc_now().replace(minute=0, second=0, microsecond=0) - timedelta(days=1))
    db.session.add(s)
    db.session.flush()
    db.session.add(SessionMastery(session_id=s.id, before=0.0))
    asked = (Question.query.filter_by(skill_id="pandas", status="approved")
             .order_by(Question.id).limit(len(PRE_QUIZ)).all())
    db.session.add(Quiz(user_id=asha, skill_id="pandas", session_id=s.id, kind="pre",
                        question_ids=[q.id for q in asked], submitted_at=now()))
    db.session.add_all(QuizAttempt(user_id=asha, skill_id="pandas", question_id=q.id, session_id=s.id,
                                   kind="pre", correct=right) for q, right in zip(asked, PRE_QUIZ))
    db.session.commit()
    return [f"{name}@demo.test" for name in PEOPLE], password
