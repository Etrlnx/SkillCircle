"""Does rule-based matching beat subject-only matching? (M7)

For every search in the test weeks (11-12) each matcher builds its list of up to 15 teachers from
what the app could know (out/observed/, earlier weeks only). The hidden truth (out/truth/) and the
generator's own booking and learning formulas then give the expected acceptance, completion and
learning gain of that list. So this shows how the rules behave in the generator's world, not on a
real campus: the generator already assumes that mastery, overlap and language matter.

Differences from the app: the synthetic data has no prerequisite quizzes, so the prerequisite
mastery cap and the stuck rule are not applied; true mastery is as of the start of week 11.

Run:  python synthetic/generate.py && python synthetic/evaluate_matching.py
"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from anywhere
from core.mastery import grade  # noqa: E402
from core.matching import (availability_overlap, eligible, goal_fit, is_beginner, level_fit,  # noqa: E402
                           match_score, rating_factor, reliability, teaching_factor)
from core.skill_tree import MASTERED  # noqa: E402
from core.teaching import MIN_SESSIONS, teaching_score  # noqa: E402
from synthetic.generate import MAX_CANDIDATES, NO_BOOK_UTILITY, booking_utility, true_gain  # noqa: E402

HERE = Path(__file__).parent
MATCHERS = ("subject only", "rules", "rules, no teaching score", "rules, no rating")


class Week:
    """What the app would know at the start of one week."""

    def __init__(self, observed, week):
        self.mastery = {}
        q = observed["quiz_attempts"]
        for (s, k, _, kind), quiz in q[q["week"] < week].groupby(["student", "skill", "week", "kind"], sort=False):
            self.mastery[s, k] = grade(self.mastery.get((s, k)), kind, quiz["correct"].astype(bool))
        self.gains, self.hours, self.attendance = defaultdict(list), defaultdict(float), defaultdict(list)
        self.ratings = defaultdict(list)
        past = observed["sessions"]
        for r in past[(past["week"] < week) & (past["status"] != "unscheduled")].itertuples(index=False):
            self.attendance[r.teacher].append(r.status in ("completed", "no_show_learner"))
            if r.status == "completed" and r.confirmed:
                if pd.notna(r.rating):
                    self.ratings[r.teacher].append(r.rating)
                self.gains[r.teacher, r.skill].append(r.post_score - r.pre_score)
                self.hours[r.learner, r.skill] += r.hours
        t = observed["teaches"]
        self.listed = t[t["listed_week"] <= week].groupby("skill")["student"].apply(list).to_dict()


def run(observed, truth, seed=0):
    """Totals per matcher over the test-week searches."""
    rng = np.random.default_rng(seed)
    students = observed["students"].set_index("student")
    languages = students["languages"].str.split(";").apply(set).to_dict()
    slots = students["availability"].apply(lambda a: {i for i, c in enumerate(a) if c == "1"}).to_dict()
    branch, preferred = students["branch"].to_dict(), students["preferred_language"].to_dict()
    skills = observed["skills"].set_index("id")
    difficulty = skills["difficulty"].to_dict()
    prereqs = skills["prereqs"].fillna("").apply(lambda p: [x for x in p.split(";") if x]).to_dict()
    target = observed["wants"].set_index(["student", "skill"])["target_level"].to_dict()
    hidden = truth["student_latent"].set_index("student")
    quality, shows_up = hidden["teaching_quality"].to_dict(), hidden["reliability"].to_dict()
    true_mastery = truth["mastery"].set_index(["student", "skill"])["at_test"].to_dict()

    def ranked(seen, learner, skill, teachers, use_teaching=True, use_rating=True):
        """The app's rules (core/matching.py): hard filters, then best score first."""
        mine = seen.mastery.get((learner, skill), 0.0)
        beginner = is_beginner(seen.hours.get((learner, skill), 0.0), difficulty[skill])
        scored = []
        for t in teachers:
            theirs = seen.mastery.get((t, skill), 0.0)
            if not eligible(theirs, mine, languages[t], languages[learner]):
                continue
            history = seen.attendance.get(t, [])
            factors = dict(level_fit=level_fit(theirs, mine), reliability=reliability(sum(history), len(history)),
                           availability=availability_overlap(slots[learner], slots[t]),
                           goal_fit=goal_fit(theirs, target[learner, skill]))
            if use_rating:
                factors["rating"] = rating_factor(seen.ratings.get(t, []))
            if use_teaching:
                gains = seen.gains.get((t, skill), [])
                factors["teaching"] = teaching_factor(teaching_score(gains), len(gains) >= MIN_SESSIONS)
            scored.append((-match_score(factors, beginner), t))
        return [t for _, t in sorted(scored)][:MAX_CANDIDATES]

    def expected(learner, skill, shown):
        """(chance of booking, of a completed session, gain summed over completed) for one list."""
        if not shown:
            return 0.0, 0.0, 0.0
        readiness = min((true_mastery[learner, p] for p in prereqs[skill]), default=1.0)
        utility, completes, gain = [], [], []
        for t in shown:
            overlap = availability_overlap(slots[learner], slots[t])
            utility.append(booking_utility(true_mastery[t, skill], quality[t], overlap, readiness,
                                           branch[t] == branch[learner], preferred[t] == preferred[learner],
                                           not languages[t] & languages[learner]))
            completes.append((overlap > 0) * shows_up[learner] * shows_up[t])
            gain.append(true_gain(quality[t], true_mastery[t, skill], readiness, true_mastery[learner, skill]))
        weight = np.exp(1.5 * np.array(utility)) / np.log2(np.arange(len(shown)) + 2)  # position bias
        books = weight / (weight.sum() + np.exp(1.5 * NO_BOOK_UTILITY))
        done = books * completes
        return books.sum(), done.sum(), (done * gain).sum()

    totals = {name: dict(searches=0, listed=0, booked=0.0, completed=0.0, gain=0.0) for name in MATCHERS}
    searches = observed["interactions"]
    searches = searches[searches["split"] == "test"].drop_duplicates("request_id")
    for week, rows in searches.groupby("week"):
        seen = Week(observed, week)
        for r in rows.itertuples(index=False):
            if seen.mastery.get((r.learner, r.skill), 0.0) >= MASTERED:
                continue  # graduated: the app would not let them search
            teachers = [t for t in seen.listed.get(r.skill, []) if t != r.learner]
            lists = {
                "subject only": list(rng.permutation(teachers)[:MAX_CANDIDATES]),
                "rules": ranked(seen, r.learner, r.skill, teachers),
                "rules, no teaching score": ranked(seen, r.learner, r.skill, teachers, use_teaching=False),
                "rules, no rating": ranked(seen, r.learner, r.skill, teachers, use_rating=False),
            }
            for name, shown in lists.items():
                booked, completed, gain = expected(r.learner, r.skill, shown)
                total = totals[name]
                total["searches"] += 1
                total["listed"] += bool(shown)
                total["booked"] += booked
                total["completed"] += completed
                total["gain"] += gain
    return totals


def summary(total):
    n = total["searches"]
    return {"searches with a teacher": total["listed"] / n, "acceptance": total["booked"] / n,
            "completion (of booked)": total["completed"] / total["booked"],
            "gain per completed session": total["gain"] / total["completed"],
            "completed per 100 searches": 100 * total["completed"] / n,
            "total gain per 100 searches": 100 * total["gain"] / n}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "out")
    out = ap.parse_args().out
    observed = {name: pd.read_csv(out / "observed" / f"{name}.csv", dtype={"availability": str})
                for name in ("students", "skills", "teaches", "wants", "quiz_attempts", "interactions", "sessions")}
    truth = {name: pd.read_csv(out / "truth" / f"{name}.csv") for name in ("student_latent", "mastery")}
    totals = run(observed, truth)
    print(f"test-week searches: {totals['rules']['searches']}")
    print(pd.DataFrame({name: summary(t) for name, t in totals.items()}).round(3).to_string())


if __name__ == "__main__":
    main()
