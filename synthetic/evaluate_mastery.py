"""How close are the app's mastery estimates to the hidden truth? (M4)

Replays every quiz in out/observed/ through the app's estimate (core/mastery.py) and compares the
result with the true mastery in out/truth/. The share of correct answers is the baseline to beat.

The generator emits quizzes with the guess and slip the estimate corrects for, so this is a best case. Its placement quiz has 4
questions; the app's has 10.

Run:  python synthetic/generate.py && python synthetic/evaluate_mastery.py
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from anywhere
from core.mastery import apply_cap, grade  # noqa: E402
from core.skill_tree import MASTERED, SkillTree  # noqa: E402

HERE = Path(__file__).parent
PAIR = ["student", "skill"]


def replay(attempts):
    """{(student, skill): estimate} after every quiz, oldest first (the file is in that order)."""
    p = {}
    for (student, skill, _, kind), quiz in attempts.groupby(["student", "skill", "week", "kind"], sort=False):
        p[student, skill] = grade(p.get((student, skill)), kind, quiz["correct"].astype(bool))
    return p


def capped(estimates, tree):
    """What the app shows: each skill limited by the student's estimates in its prerequisites."""
    students = {}
    for (student, skill), value in estimates.items():
        students.setdefault(student, {})[skill] = value
    return {(student, skill): v for student, raw in students.items() for skill, v in apply_cap(raw, tree).items()}


def score(estimates, truth):
    """Error of one set of estimates, and how often its "mastered" is right."""
    estimate = pd.Series(estimates).sort_index()
    true = truth.loc[estimate.index]
    said, is_ = estimate >= MASTERED, true >= MASTERED
    return {"pairs": len(estimate), "correlation": estimate.corr(true), "mean error": (estimate - true).abs().mean(),
            "bias": (estimate - true).mean(), "says mastered": int(said.sum()),
            "of those, true": is_[said].mean(), "true masters found": said[is_].mean()}


def evaluate(attempts, truth, tree):
    """One row per estimator. truth: the columns of truth/mastery.csv, indexed by (student, skill)."""
    rows = {}
    for when, quizzes, column in (("after placement", attempts[attempts["kind"] == "placement"], "initial"),
                                  ("end of semester", attempts, "final")):
        estimates = replay(quizzes)
        rows[f"{when}: app"] = score(estimates, truth[column])
        rows[f"{when}: app, prerequisite cap"] = score(capped(estimates, tree), truth[column])
        rows[f"{when}: share correct"] = score(quizzes.groupby(PAIR)["correct"].mean().to_dict(), truth[column])
    return pd.DataFrame.from_dict(rows, orient="index")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "out")
    out = ap.parse_args().out
    tree = SkillTree({s["id"]: s["prereqs"] for s in json.loads((HERE / "skills.json").read_text())})
    result = evaluate(pd.read_csv(out / "observed" / "quiz_attempts.csv"),
                      pd.read_csv(out / "truth" / "mastery.csv").set_index(PAIR), tree)
    print(f'"mastered" = {MASTERED} or more; bias above 0 = the estimate is too high')
    print(result.to_string(float_format="{:.3f}".format))


if __name__ == "__main__":
    main()
