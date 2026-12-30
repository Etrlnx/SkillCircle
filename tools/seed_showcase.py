"""Add eight @demo.test accounts with a lived-in history, for showing the site to a reviewer.

    python tools/seed_showcase.py              # into instance/skillcircle.db, or DATABASE_URL
    python tools/seed_showcase.py --practice   # only fill the activity calendars of accounts already there

Showcase accounts: aarav, meera (students), kavya, arjun (teachers). Supporting: rohan, sana (students),
vikram, nisha (teachers). Everything goes through the app's own API with a simulated clock, so credits,
mastery, scores and notifications are what the site itself works out. The password for all eight is
written to instance/demo_accounts.txt. Other accounts are left alone. Refuses to run twice.
"""
import json
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from itertools import product
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from flask.cli import load_dotenv

load_dotenv(ROOT / ".env")  # the study plan's model keys, as `flask run` would read them

import backend.models as models
from backend import create_app
from backend.auth import password_mark
from backend.ledger import give_starter_credits
from backend.exchange import form_cycles
from backend.quizzes import option_order
from backend.upkeep import run_due
from core.mastery import grade

IST = timezone(timedelta(hours=5, minutes=30))
REAL_NOW = datetime.now(IST)


class Clock(datetime):
    """The app reads the time through backend.models.datetime only, so this moves its clock."""
    at = REAL_NOW

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz else cls.at.astimezone().replace(tzinfo=None)


models.datetime = Clock


def day(offset, hour=10, minute=0):
    return (REAL_NOW + timedelta(days=offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)


STUDENTS = {  # key: (name, education level, extra language)
    "aarav": ("Aarav Sharma", "B.Tech CSE, year 3", "hindi"),
    "meera": ("Meera Nair", "B.Sc Statistics, year 2", "tamil"),
    "rohan": ("Rohan Das", "B.Tech IT, year 2", "hindi"),
    "sana": ("Sana Sheikh", "BCA, year 1", "hindi"),
}
TEACHERS = {  # key: (name, qualification, extra language)
    "kavya": ("Kavya Iyer", "M.Tech CSE", "tamil"),
    "arjun": ("Arjun Menon", "PhD Statistics", "tamil"),
    "vikram": ("Vikram Rao", "MCA", "hindi"),
    "nisha": ("Nisha Pillai", "M.E. Electronics", "hindi"),
}
SHOWCASE = ("aarav", "meera", "kavya", "arjun")
INSTITUTION = "Demo Institute of Technology"
TEACHES = {  # prerequisites first
    "aarav": ["python_basics", "sql", "c_programming"],
    "meera": ["statistics", "design_fundamentals", "music_theory"],
    "rohan": ["html_css"],
    "sana": ["git"],
    "kavya": ["python_basics", "pandas", "git", "python_oop"],
    "arjun": ["statistics", "probability", "linear_algebra", "calculus"],
    "vikram": ["html_css", "javascript", "sql"],
    "nisha": ["git", "digital_electronics"],
}
CYCLE_GOALS = {"aarav": ["html_css"], "meera": ["python_basics"], "rohan": ["design_fundamentals"],
               "kavya": ["javascript"], "arjun": ["pandas"], "vikram": ["linear_algebra"]}
GOALS = {  # everything anyone asks for below
    "aarav": ["html_css", "statistics", "pandas", "javascript", "python_oop", "probability", "music_theory",
              "digital_electronics", "git", "linear_algebra", "calculus", "design_fundamentals"],
    "meera": ["git", "python_basics", "sql", "javascript", "digital_electronics", "python_oop", "c_programming",
              "probability", "calculus", "pandas", "linear_algebra", "html_css"],
    "rohan": ["design_fundamentals", "python_basics", "sql", "git", "c_programming", "calculus"],
    "sana": ["statistics", "design_fundamentals", "python_basics", "pandas", "calculus", "music_theory"],
    "kavya": ["javascript", "html_css", "statistics", "calculus", "sql", "linear_algebra", "probability"],
    "arjun": ["pandas", "git", "python_basics", "python_oop", "digital_electronics"],
    "vikram": ["linear_algebra", "git", "pandas", "calculus"],
    "nisha": ["statistics", "linear_algebra", "pandas", "calculus"],
}
FINAL_GOALS = {  # what each profile still lists afterwards, so Matches stays readable
    "aarav": ["html_css", "statistics", "pandas", "javascript", "python_oop", "probability", "data_structures"],
    "meera": ["git", "html_css", "python_basics", "pandas", "python_oop", "c_programming", "linear_algebra", "react"],
    "rohan": ["design_fundamentals", "python_basics", "sql", "git", "c_programming"],
    "sana": ["statistics", "design_fundamentals", "music_theory"],
    "kavya": ["javascript", "html_css", "statistics", "calculus", "nodejs"],
    "arjun": ["pandas", "git", "python_oop", "digital_electronics", "machine_learning"],
    "vikram": ["linear_algebra", "git", "pandas"],
    "nisha": ["statistics", "linear_algebra"],
}
# unified tests (topics covered, right answers as a share): the skills that have subtopics
UNIFIED = {"aarav": [("python_basics", 1.0), ("sql", 1.0)], "kavya": [("python_basics", 1.0), ("git", 1.0)],
           "meera": [("sql", 0.6), ("python_basics", 0.55)], "arjun": [("sql", 0.7), ("python_basics", 0.6)],
           "vikram": [("python_basics", 1.0)]}
PRACTICE = {"aarav": ["python_basics", "html_css"], "meera": ["statistics", "git"],
            "kavya": ["pandas", "javascript"], "arjun": ["linear_algebra", "git"]}

# (learner, teacher, skill): asked, then accepted. An accept that finds one running the other way makes a swap,
# so each pair lists one direction first and ends with the single request that completes its swap.
ACCEPTED = [
    ("aarav", "meera", "statistics"), ("aarav", "meera", "design_fundamentals"),
    ("meera", "aarav", "python_basics"), ("meera", "aarav", "sql"),
    ("rohan", "aarav", "python_basics"), ("rohan", "aarav", "sql"), ("aarav", "rohan", "html_css"),
    ("sana", "meera", "statistics"), ("sana", "meera", "design_fundamentals"), ("meera", "sana", "git"),
    ("arjun", "kavya", "pandas"), ("kavya", "arjun", "statistics"),
    ("vikram", "kavya", "git"), ("vikram", "kavya", "pandas"), ("kavya", "vikram", "html_css"),
    ("arjun", "nisha", "git"), ("nisha", "arjun", "statistics"), ("nisha", "arjun", "linear_algebra"),
    ("vikram", "arjun", "linear_algebra"),
    ("aarav", "kavya", "pandas"), ("meera", "kavya", "pandas"), ("meera", "arjun", "linear_algebra"),
    ("rohan", "meera", "design_fundamentals"), ("meera", "rohan", "html_css"), ("aarav", "vikram", "javascript"), ("rohan", "kavya", "git"),
    # these end in somebody not turning up
    ("sana", "aarav", "python_basics"), ("aarav", "nisha", "digital_electronics"),
    ("meera", "vikram", "javascript"), ("meera", "nisha", "digital_electronics"),
    ("sana", "kavya", "pandas"), ("nisha", "kavya", "pandas"),
    ("sana", "arjun", "calculus"), ("rohan", "arjun", "calculus"),
]
DECLINED = [("aarav", "vikram", "html_css"), ("aarav", "arjun", "calculus"), ("meera", "arjun", "probability"),
            ("meera", "arjun", "calculus"), ("kavya", "vikram", "sql"), ("kavya", "arjun", "linear_algebra"),
            ("arjun", "kavya", "git"), ("nisha", "arjun", "calculus"), ("vikram", "arjun", "calculus")]
CANCELLED = [("aarav", "kavya", "git"), ("aarav", "arjun", "linear_algebra"), ("meera", "aarav", "c_programming"),
             ("meera", "kavya", "git"), ("kavya", "arjun", "probability"), ("kavya", "vikram", "javascript"),
             ("arjun", "kavya", "python_basics"), ("arjun", "nisha", "git")]
PENDING = [("aarav", "kavya", "python_oop"), ("aarav", "arjun", "probability"), ("aarav", "meera", "music_theory"),
           ("meera", "kavya", "python_oop"), ("meera", "aarav", "c_programming"),
           ("rohan", "aarav", "c_programming"), ("sana", "meera", "music_theory"),
           ("kavya", "arjun", "calculus"), ("arjun", "kavya", "python_oop"),
           ("arjun", "nisha", "digital_electronics")]

LIBRARY, LAB = "Central Library, study room 2", "Computer Lab 1"
# (learner, teacher, skill, day, hour, hours, what happens, extras)
# done: target = mastery the learner should reach, stall = hardly any progress (earns a warning later on)
S = []


def session(learner, teacher, skill, d, hour, hours=1.0, kind="done", **extra):
    S.append(dict(learner=learner, teacher=teacher, skill=skill, start=day(d, hour), hours=hours, kind=kind, **extra))


# the topic each showcase account struggles with: two long sessions, then two that go nowhere
for learner, teacher, skill, first in (("aarav", "rohan", "html_css", -34), ("meera", "sana", "git", -33),
                                       ("kavya", "vikram", "html_css", -32), ("arjun", "nisha", "git", -31)):
    at = 9 if learner in ("aarav", "kavya") else 14
    session(learner, teacher, skill, first, at, 4.0, target=0.42, rating=4,
            comment="Good start, we covered the basics.")
    session(learner, teacher, skill, first + 8, at, 4.0, stall=True, rating=3,
            comment="Long session, I still need more practice.")
    session(learner, teacher, skill, first + 15, at, 1.0, stall=True, rating=3, comment="Revised the same ideas.")
    session(learner, teacher, skill, first + 22, at, 1.0, stall=True, rating=2,
            comment="I am not getting this yet. Will try a different approach.")

# swap hours given first: a swap stays free only while neither side is far ahead of what they gave back
session("rohan", "aarav", "python_basics", -37, 17, 2.0, target=0.25, rating=4, comment="Helpful walkthrough of loops.")
session("rohan", "aarav", "python_basics", -30, 17, 2.0, target=0.4, rating=5, comment="Lists and dicts are clear now.", exam=True)
session("rohan", "aarav", "python_basics", -22, 17, 2.0, target=0.55, rating=5, comment="Good exercises on functions.")
session("sana", "meera", "statistics", -37, 19, 2.0, target=0.2, rating=4, comment="Took time on my doubts.")
session("sana", "meera", "statistics", -29, 19, 2.0, target=0.3, rating=5, comment="Probability examples helped.", exam=True)
session("sana", "meera", "statistics", -21, 19, 2.0, target=0.4, rating=4, comment="Good revision of sampling.")
session("vikram", "kavya", "git", -36, 20, 2.0, target=0.25, rating=5, comment="Branching explained properly.")
session("vikram", "kavya", "git", -28, 20, 2.0, target=0.35, rating=4, comment="Good on merge conflicts.", exam=True)
session("vikram", "kavya", "git", -20, 20, 2.0, target=0.45, rating=5, comment="Remotes finally make sense.")
session("nisha", "arjun", "statistics", -35, 11, 2.0, target=0.25, rating=4, comment="Well structured.")
session("nisha", "arjun", "statistics", -27, 11, 2.0, target=0.35, rating=5, comment="Great worked problems.", exam=True)
session("nisha", "arjun", "statistics", -19, 11, 2.0, target=0.5, rating=5, comment="Distributions are clear now.")
session("sana", "meera", "statistics", -7, 19, 2.0, target=0.45, rating=5, comment="Ready for hypothesis tests.")
# aarav teaches
session("meera", "aarav", "python_basics", -36, 17, 2.0, target=0.3, rating=5, comment="Clear examples, very patient.", exam=True)
session("meera", "aarav", "python_basics", -15, 17, 1.5, target=0.55, rating=5, comment="Functions finally make sense.", exam=True)
session("meera", "aarav", "sql", -26, 18, 1.0, target=0.35, rating=4, comment="Good practice queries.", mode=LIBRARY)
session("rohan", "aarav", "sql", -17, 18, 1.0, target=0.45, rating=5, comment="Joins explained with real tables.")
session("rohan", "aarav", "sql", -9, 18, 1.0, target=0.6, rating=4, comment="Solid session on grouping.")
# meera teaches
session("aarav", "meera", "statistics", -35, 19, 2.0, target=0.3, rating=5, comment="Great intuition for variance.", exam=True)
session("aarav", "meera", "statistics", -16, 19, 1.0, target=0.55, rating=4, comment="Hypothesis testing made simple.")
session("aarav", "meera", "design_fundamentals", -24, 17, 1.0, target=0.35, rating=5, comment="Loved the colour theory part.", mode=LAB, exam=True)
session("rohan", "meera", "design_fundamentals", -13, 17, 2.0, target=0.4, rating=4, comment="Useful feedback on my layout.")
session("rohan", "meera", "design_fundamentals", -6, 17, 1.0, target=0.55, rating=5, comment="Much more confident now.")
# kavya teaches
session("arjun", "kavya", "pandas", -34, 16, 1.5, target=0.3, rating=5, comment="Very well prepared.", exam=True)
session("aarav", "kavya", "pandas", -18, 20, 1.0, target=0.35, rating=5, comment="Groupby is clear now.", exam=True)
session("meera", "kavya", "pandas", -12, 16, 1.0, target=0.25, rating=4, comment="Nice datasets to practise on.", mode=LIBRARY)
session("vikram", "kavya", "git", -8, 11, 1.0, target=0.6, rating=5, comment="Rebasing is not scary any more.")
session("vikram", "kavya", "pandas", -5, 11, 1.0, target=0.45, rating=4, comment="Clear and to the point.")
# arjun teaches
session("kavya", "arjun", "statistics", -33, 11, 1.5, target=0.35, rating=5, comment="Excellent teacher.", exam=True)
session("meera", "arjun", "linear_algebra", -17, 16, 1.0, target=0.3, rating=5, comment="Vectors made visual.", mode=LAB)
session("nisha", "arjun", "linear_algebra", -13, 11, 1.0, target=0.35, rating=4, comment="Good pace.")
session("vikram", "arjun", "linear_algebra", -11, 11, 2.0, target=0.45, rating=5, comment="Eigenvalues finally clicked.")
# other sessions, so showcase credits show spending too
session("aarav", "vikram", "javascript", -10, 20, 1.0, target=0.3, rating=4, comment="Good intro to the DOM.")
session("kavya", "arjun", "statistics", -4, 11, 1.0, target=0.6, rating=5, comment="Regression was crystal clear.")

# nobody turns up: each showcase account has two, then a ticket and a block
NO_SHOWS = [("sana", "aarav", "python_basics", -24, 12, "noshow_l"), ("aarav", "nisha", "digital_electronics", -23, 12, "noshow_t"),
            ("meera", "vikram", "javascript", -24, 20, "noshow_t"), ("meera", "nisha", "digital_electronics", -14, 12, "noshow_t"),
            ("sana", "kavya", "pandas", -14, 20, "noshow_l"), ("nisha", "kavya", "pandas", -11, 20, "noshow_l"),
            ("sana", "arjun", "calculus", -10, 16, "noshow_l"), ("rohan", "arjun", "calculus", -9, 16, "noshow_l")]
for learner, teacher, skill, d, hour, kind in NO_SHOWS:
    session(learner, teacher, skill, d, hour, 1.0, kind)

# one day ago: things left for the demo to finish
session("aarav", "meera", "statistics", -1, 9, 1.0, "await_learner", exam=True)
session("meera", "sana", "git", -1, 12, 1.0, "await_learner")
session("kavya", "vikram", "html_css", -1, 14, 1.0, "await_learner")
session("arjun", "kavya", "pandas", -1, 16, 1.0, "await_learner")
session("meera", "aarav", "python_basics", -1, 18, 1.0, "await_teacher", target=0.7, rating=5, comment="Ready to try classes.")
session("sana", "meera", "statistics", -1, 20, 1.0, "await_teacher", target=0.45, rating=4, comment="Good session.")
session("vikram", "kavya", "git", -1, 11, 1.0, "await_teacher", target=0.7, rating=5, comment="Very practical.")
session("nisha", "arjun", "linear_algebra", -2, 19, 1.0, "await_teacher", target=0.5, rating=4, comment="Helpful.")

# still to come
session("meera", "aarav", "python_basics", 2, 17, 1.0, "upcoming", pre=True, exam=True)
session("aarav", "meera", "statistics", 3, 19, 1.0, "upcoming", pre=True)
session("aarav", "kavya", "pandas", 5, 16, 1.0, "upcoming", mode=LIBRARY)
session("rohan", "aarav", "python_basics", 7, 18, 1.5, "upcoming")
session("sana", "meera", "statistics", 4, 17, 1.0, "upcoming", exam=True)
session("meera", "arjun", "linear_algebra", 6, 16, 1.0, "upcoming", mode=LAB)
session("arjun", "kavya", "pandas", 8, 11, 1.0, "upcoming", pre=True, exam=True)
session("kavya", "arjun", "statistics", 9, 11, 1.0, "upcoming")
session("vikram", "kavya", "git", 10, 11, 1.0, "upcoming")
session("kavya", "vikram", "javascript", 11, 14, 1.0, "upcoming")  # free: part of the teachers' swap
session("arjun", "nisha", "git", 12, 19, 1.0, "upcoming")
# called off
session("meera", "aarav", "python_basics", -3, 9, 1.0, "cancel")
session("aarav", "meera", "statistics", 8, 19, 1.0, "cancel")
session("vikram", "kavya", "git", 6, 20, 1.0, "cancel")
session("arjun", "kavya", "pandas", 13, 11, 1.0, "cancel")
session("vikram", "arjun", "linear_algebra", -2, 9, 1.0, "cancel")
session("sana", "meera", "statistics", 9, 16, 1.0, "cancel")

TICKETS = [  # (by, about, reason, the teacher advises blocking the topic)
    ("aarav", "sana", "Did not join the Python session and sent no message.", False),
    ("aarav", "nisha", "I waited 20 minutes for the Digital Electronics session; nobody joined.", False),
    ("meera", "vikram", "The JavaScript session did not happen; I was not told beforehand.", False),
    ("meera", "nisha", "Missed our session without cancelling it.", False),
    ("kavya", "sana", "Booked a Pandas slot and did not attend.", True),
    ("kavya", "nisha", "Did not attend and did not cancel, so the slot was wasted.", False),
    ("arjun", "sana", "No-show for the Calculus session.", True),
    ("arjun", "rohan", "Did not turn up for the booked hour.", False),
]
BLOCKS = [("aarav", "sana"), ("aarav", "nisha"), ("meera", "vikram"), ("meera", "nisha"),
          ("kavya", "sana"), ("kavya", "nisha"), ("arjun", "sana"), ("arjun", "rohan")]

PLANS = {"aarav": ["javascript", "data_structures"], "meera": ["react", "data_visualization"],
         "kavya": ["react", "machine_learning"], "arjun": ["machine_learning", "flask"]}
NOTES = {"aarav": ("Build one page from scratch each evening.", "Redo the box model and flexbox exercises."),
         "meera": ("Finish one small component a week.", "Revisit selectors before each session."),
         "kavya": ("Rebuild the college club page with semantic HTML.", "Layout drills on Sundays."),
         "arjun": ("Keep a branch per experiment and merge weekly.", "Review reset versus revert.")}


def seed(app, password):
    with app.app_context():
        if models.User.query.filter_by(email="aarav@demo.test").first():
            sys.exit("the demo accounts are already there: restore the backup to seed again")
    clients, ids = {}, {}

    def call(who, method, path, body=None):
        response = clients[who].open("/api" + path, method=method, json=body)
        if response.status_code >= 300:
            raise RuntimeError(f"{who} {method} {path} {body}: {response.status_code} {response.json}")
        return response.json

    # ---- accounts ------------------------------------------------------------------------------
    Clock.at = day(-45, 9)
    for who, (name, detail, language) in {**STUDENTS, **TEACHERS}.items():
        teacher = who in TEACHERS
        clients[who] = app.test_client()
        body = dict(email=f"{who}@demo.test", password=password, name=name, consent=True)
        if teacher:
            body.update(teacher=True, qualification=detail, institution=INSTITUTION)
        ids[who] = call(who, "POST", "/auth/signup", body)["id"]
        with app.app_context():  # really given on college verification, which demo accounts skip
            give_starter_credits(ids[who])
            models.db.session.commit()
        everyone = [[d, h] for d in range(7) for h in (9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21)]
        extra = [[d, h] for d in (5, 6) for h in (7, 8)] if who in SHOWCASE else []
        profile = dict(name=name, education_level="" if teacher else detail, availability=everyone + extra,
                       languages=[dict(language="english"), dict(language=language)], show_streak=who in SHOWCASE)
        if teacher:
            profile["teacher"] = dict(qualification=detail, institution=INSTITUTION,
                                      offers_discount=who in SHOWCASE)
        call(who, "PUT", "/profile", profile)

    # ---- quizzes -------------------------------------------------------------------------------
    def answers(quiz, right):
        """Option numbers that get the first `right` questions correct and the rest wrong."""
        chosen = []
        with app.app_context():
            for n, item in enumerate(quiz["questions"]):
                q = models.db.session.get(models.Question, item["id"])
                correct = option_order(quiz["id"], q).index(q.answer_index)
                chosen.append(correct if n < right else (correct + 1) % len(q.options))
        return chosen

    def take(who, body, share=1.0, right=None):
        quiz = call(who, "POST", "/quizzes", body)
        if quiz["exam"]:
            call(who, "POST", f"/quizzes/{quiz['id']}/exam", {"event": "start"})
        right = round(share * len(quiz["questions"])) if right is None else right
        return call(who, "POST", f"/quizzes/{quiz['id']}/answers", {"answers": answers(quiz, right)})

    subtopics = json.loads((ROOT / "synthetic" / "subtopics.json").read_text("utf-8"))
    Clock.at = day(-44, 10)
    for who, wanted in UNIFIED.items():
        for skill, share in wanted:
            take(who, dict(kind="unified", skill=skill, subtopics=[t["id"] for t in subtopics[skill]]), share)
    Clock.at = day(-43, 10)
    for who, skills in TEACHES.items():
        for skill in skills:
            take(who, dict(kind="placement", skill=skill))
            take(who, dict(kind="teach", skill=skill))

    def set_skills(who, goals):
        call(who, "PUT", "/profile/skills", dict(
            offered=[dict(skill=k, reported_level=4 + (n % 2 == 0)) for n, k in enumerate(TEACHES[who])],
            goals=[dict(skill=k, target_level=4) for k in goals]))

    # ---- the two three-person swaps, before anyone is in a two-person one ------------------------
    Clock.at = day(-42, 10)
    for who in TEACHES:
        set_skills(who, CYCLE_GOALS.get(who, []))
    with app.app_context():
        assert form_cycles() == 2, "expected one student and one teacher cycle"
    for who in ("kavya", "arjun", "vikram", "meera", "rohan"):  # aarav's invitation stays open for the demo
        for cycle in call(who, "GET", "/cycles"):
            call(who, "POST", f"/cycles/{cycle['id']}/accept")
    with app.app_context():
        proposed = models.ExchangeCycle.query.filter_by(status="proposed").one()
        # a real proposal lapses after 48 hours, which would empty it before the demo
        proposed.expires_at = (REAL_NOW + timedelta(days=14)).astimezone(timezone.utc).replace(tzinfo=None)
        models.db.session.commit()

    # ---- requests ------------------------------------------------------------------------------
    for who in TEACHES:
        set_skills(who, GOALS[who])

    def ask(learner, teacher, skill):
        return call(learner, "POST", "/match-requests", dict(teacher_id=ids[teacher], skill=skill))["id"]

    Clock.at = day(-41, 10)
    for learner, teacher, skill in DECLINED:
        call(teacher, "POST", f"/match-requests/{ask(learner, teacher, skill)}/decline")
    for learner, teacher, skill in CANCELLED:
        call(learner, "POST", f"/match-requests/{ask(learner, teacher, skill)}/cancel")
    Clock.at = day(-40, 10)
    for learner, teacher, skill in ACCEPTED:
        call(teacher, "POST", f"/match-requests/{ask(learner, teacher, skill)}/accept")

    # ---- sessions, replayed in time order ------------------------------------------------------
    events = []

    def at(moment, action):
        events.append((moment, len(events), action))

    def scores(s):
        """Right answers in the 3-question pre-quiz and 5-question post-quiz that best reach the target."""
        with app.app_context():
            row = models.db.session.get(models.Mastery, (ids[s["learner"]], s["skill"]))
            start = row.p_known if row else None

        def after(pre, post):
            return grade(grade(start, "pre", [n < pre for n in range(3)]), "post", [n < post for n in range(5)])

        # short of mastered, or the learner could not book the topic again
        combos = [c for c in product(range(4), range(6)) if after(*c) < 0.8]
        if s.get("stall"):
            flat = [c for c in combos if after(*c) - (start or 0) < 0.08]
            return max(flat, key=lambda c: after(*c))
        rising = sorted((c for c in combos if c[1] / 5 > c[0] / 3), key=lambda c: abs(after(*c) - s["target"]))
        near = [c for c in rising if abs(after(*c) - s["target"]) < 0.3] or rising[:1]
        return near[s["id"] % len(near)]  # or every session would show the same gain

    def plan_session(s):
        learner, teacher, kind = s["learner"], s["teacher"], s["kind"]
        start, end = s["start"], s["start"] + timedelta(hours=s["hours"])
        booked = min(start - timedelta(days=2), REAL_NOW - timedelta(hours=6))

        def book():
            if teacher in TEACHERS:  # a teacher account costs more than the starter credits
                price = next(o for o in call(learner, "GET", "/booking-options")["options"]
                             if (o["teacher_id"], o["skill"]) == (ids[teacher], s["skill"]))["price"]
                call(learner, "POST", "/shop/buy", dict(credits=ceil(price["per_hour"] * s["hours"])))
            s["id"] = call(learner, "POST", "/sessions", dict(
                teacher_id=ids[teacher], skill=s["skill"], hours=s["hours"], starts_at=start.isoformat(),
                mode="in_person" if "mode" in s else "online", location=s.get("mode", "")))["id"]
            if s.get("exam"):
                call(teacher, "PUT", f"/sessions/{s['id']}/exam", {"on": True})

        at(booked, book)
        if kind == "cancel":
            at(min(booked + timedelta(hours=3), REAL_NOW - timedelta(hours=1)),
               lambda: call(teacher, "POST", f"/sessions/{s['id']}/cancel"))
            return
        if kind == "upcoming":
            if s.get("pre"):
                at(REAL_NOW - timedelta(hours=2), lambda: take(learner, dict(kind="pre", session_id=s["id"]), right=1))
            return
        if kind.startswith("noshow"):
            outcome = "no_show_learner" if kind == "noshow_l" else "no_show_teacher"
            at(end + timedelta(minutes=30), lambda: call(learner, "POST", f"/sessions/{s['id']}/confirm", {"outcome": outcome}))
            at(end + timedelta(minutes=40), lambda: call(teacher, "POST", f"/sessions/{s['id']}/confirm", {"outcome": outcome}))
            return

        def pre():
            s["right"] = scores(s) if kind != "await_learner" else (1, 0)
            take(learner, dict(kind="pre", session_id=s["id"]), right=s["right"][0])

        at(start - timedelta(hours=1), pre)
        if kind == "await_learner":
            return
        at(end + timedelta(minutes=15), lambda: take(learner, dict(kind="post", session_id=s["id"]), right=s["right"][1]))
        at(end + timedelta(minutes=30), lambda: call(learner, "POST", f"/sessions/{s['id']}/confirm", dict(
            outcome="completed", rating=s["rating"], comment=s["comment"])))
        if kind == "done":
            at(end + timedelta(minutes=45), lambda: call(teacher, "POST", f"/sessions/{s['id']}/confirm",
                                                         {"outcome": "completed"}))

    for s in S:
        plan_session(s)

    for by, about, reason, advised in TICKETS:
        missed = next(s for s in S if s["kind"].startswith("noshow") and {s["learner"], s["teacher"]} == {by, about})

        def report(by=by, about=about, reason=reason, advised=advised, missed=missed):
            call(by, "POST", "/reports", dict(user_id=ids[about], reason=reason, session_id=missed["id"],
                                              block_advised=advised))

        at(missed["start"] + timedelta(hours=3), report)
    for by, about in BLOCKS:
        last = max(s["start"] for s in S if s["kind"].startswith("noshow") and {s["learner"], s["teacher"]} == {by, about})
        at(last + timedelta(hours=4), lambda by=by, about=about: call(by, "POST", "/blocks", {"user_id": ids[about]}))
    for who in (*SHOWCASE, "rohan", "sana", "vikram", "nisha"):
        at(day(-4, 22), lambda who=who: call(who, "POST", "/notifications/read"))
    for learner, teacher, skill in PENDING:
        at(day(-1, 21), lambda x=(learner, teacher, skill): ask(*x))

    for moment, _, action in sorted(events, key=lambda e: e[:2]):
        Clock.at = min(moment, REAL_NOW)
        action()

    # ---- today: practice, study plans, tidy goals, reminders -----------------------------------
    Clock.at = REAL_NOW
    for who, skills in PRACTICE.items():
        for skill in skills:
            take(who, dict(kind="practice", skill=skill), 0.8)
    for who, goals in PLANS.items():
        for goal in goals:
            plan = call(who, "POST", "/study-plans", dict(goal=goal, hours_per_week=6,
                                                          target_date=day(90).date().isoformat()))
        step = plan["steps"][-1]["skill"]
        call(who, "PUT", f"/study-plans/{plan['id']}/steps/{step}", dict(zip(("activities", "revision"), NOTES[who])))
    for who in TEACHES:
        set_skills(who, FINAL_GOALS[who])
    run_due(app)
    return ids


def practise(app):
    """Fill the eight activity calendars with practice quizzes around the lessons these accounts had together: both
    people go over the topic the day before, and the learner again two days after. Practice isn't scored, so mastery,
    credits and ratings stay as they are. A day already practised is skipped, so this can run again. Returns how many."""
    emails = [f"{who}@demo.test" for who in (*STUDENTS, *TEACHERS)]
    with app.app_context():
        marks = {u.id: password_mark(u) for u in models.User.query.filter(models.User.email.in_(emails))}
        people = set(marks)
        lessons = [s for s in models.LearningSession.query.filter_by(
            status="completed", learner_confirmed=True, teacher_confirmed=True) if {s.learner_id, s.teacher_id} <= people]
        wanted = {(s.starts_at.replace(tzinfo=timezone.utc).astimezone(IST) + timedelta(days=days), user, s.skill_id)
                  for s in lessons for user, days in ((s.learner_id, -1), (s.teacher_id, -1), (s.learner_id, 2))}
        done = {(q.submitted_at.replace(tzinfo=timezone.utc).astimezone(IST).date(), q.user_id, q.skill_id)
                for q in models.Quiz.query.filter_by(kind="practice") if q.submitted_at}
    added = 0
    for moment, user, skill in sorted(wanted):
        if moment > REAL_NOW or (moment.date(), user, skill) in done:
            continue
        Clock.at = moment
        client = app.test_client()
        with client.session_transaction() as login:
            login["user_id"], login["mark"] = user, marks[user]
        quiz = client.post("/api/quizzes", json=dict(kind="practice", skill=skill))
        if quiz.status_code == 409:  # an open quiz of theirs uses the practice questions
            continue
        answers = dict(answers=[0] * len(quiz.json["questions"]))
        if client.post(f"/api/quizzes/{quiz.json['id']}/answers", json=answers).status_code != 200:
            raise RuntimeError(f"practice quiz {quiz.json['id']} was not accepted")
        done.add((moment.date(), user, skill))
        added += 1
    Clock.at = REAL_NOW
    return added


def tag_subtopics(app):
    """Tag banked questions with the part of the skill they test, which the unified test needs."""
    path = ROOT / "instance" / "questions.json"
    items = json.loads(path.read_text("utf-8")) if path.exists() else []
    with app.app_context():
        banked = {(q.skill_id, q.prompt): q.id for q in models.Question.query.all()}
        for item in items:
            key = (item["skill"], item["prompt"].strip())
            if "subtopic" in item and key in banked:
                models.db.session.merge(models.QuestionSubtopic(question_id=banked[key], subtopic=item["subtopic"]))
        models.db.session.commit()
        return models.QuestionSubtopic.query.count()


if __name__ == "__main__":
    app = create_app()
    app.testing = True  # no background upkeep: it would see the simulated clock
    if "--practice" in sys.argv:
        sys.exit(print("practice quizzes added:", practise(app)))
    app.config["SHOP_TEST_MODE"] = True  # the history buys credits, which takes no payment
    note = Path(os.environ.get("DEMO_ACCOUNTS_FILE", ROOT / "instance" / "demo_accounts.txt"))
    print("questions tagged with a subtopic:", tag_subtopics(app))
    password = secrets.token_urlsafe(9)
    seed(app, password)
    print("practice quizzes added:", practise(app))
    note.write_text("".join(f"{who}@demo.test ({'teacher' if who in TEACHERS else 'student'} log in page)\n"
                            for who in (*STUDENTS, *TEACHERS)) + f"password for all: {password}\n", "utf-8")
    print("done; logins are in", note)
