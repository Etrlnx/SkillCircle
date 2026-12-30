"""What does greedy cycle selection lose? Evidence for ILP clearing (README "Future scope").

Builds the exchange graph the app would build at the start of week 11 (teaching listings and quizzes so
far, hard filters, a shared free slot per pair), runs core/exchange.py once and reports the two known
issues: blocking (a chosen cycle could give way to two worth more together) and students left out.

Differences from the app: no prerequisite cap or stuck rule, and nobody is already in a cycle.

Run:  python synthetic/generate.py && python synthetic/evaluate_exchange.py
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from anywhere
from core.mastery import PLACEMENT_PRIOR  # noqa: E402
from core.exchange import cycle_edges, find_cycles, select_cycles  # noqa: E402
from core.matching import (availability_overlap, eligible, goal_fit, is_beginner, level_fit,  # noqa: E402
                           match_score, reliability, teaching_factor)
from core.skill_tree import MASTERED  # noqa: E402
from core.teaching import MIN_SESSIONS, teaching_score  # noqa: E402
from synthetic.evaluate_matching import Week  # noqa: E402

HERE = Path(__file__).parent
WEEK = 11


def build_edges(observed):
    """(teacher, learner) -> best match score over the learner's wants."""
    seen = Week(observed, WEEK)
    students = observed["students"].set_index("student")
    languages = students["languages"].str.split(";").apply(set).to_dict()
    slots = students["availability"].apply(lambda a: {i for i, c in enumerate(a) if c == "1"}).to_dict()
    difficulty = observed["skills"].set_index("id")["difficulty"].to_dict()
    edges = {}
    for learner, skill, target in observed["wants"][["student", "skill", "target_level"]].itertuples(index=False):
        mine = seen.mastery.get((learner, skill), PLACEMENT_PRIOR)
        if mine >= MASTERED:
            continue
        beginner = is_beginner(seen.hours.get((learner, skill), 0.0), difficulty[skill])
        for t in seen.listed.get(skill, []):
            theirs = seen.mastery.get((t, skill), 0.0)
            if t == learner or not slots[learner] & slots[t] or not eligible(theirs, mine, languages[t],
                                                                             languages[learner]):
                continue
            history, gains = seen.attendance.get(t, []), seen.gains.get((t, skill), [])
            score = round(match_score(dict(
                level_fit=level_fit(theirs, mine), reliability=reliability(sum(history), len(history)),
                availability=availability_overlap(slots[learner], slots[t]), goal_fit=goal_fit(theirs, target),
                teaching=teaching_factor(teaching_score(gains), len(gains) >= MIN_SESSIONS)), beginner))
            if score > edges.get((t, learner), -1):
                edges[t, learner] = score
    return edges


def blocks(cycle, total, found, matched):
    """Whether dropping this chosen cycle would free room for two disjoint ones worth more together."""
    others = matched - set(cycle)
    options = [(s, set(m)) for s, m in found if m != cycle and set(m) & set(cycle) and not set(m) & others]
    for i, (first, a) in enumerate(options):
        for second, b in options[i + 1:]:
            if first + second <= total:
                break  # options are best first
            if a.isdisjoint(b):
                return True
    return False


def measure(edges):
    found = find_cycles(edges)
    chosen = select_cycles(edges)
    matched = {s for members in chosen for s in members}
    eligible_students = {s for _, members in found for s in members}
    totals = {tuple(members): total for total, members in found}
    return {
        "teaching pairs that pass the filters": len(edges),
        "cycles found (2 / 3)": " / ".join(str(sum(len(m) == n for _, m in found)) for n in (2, 3)),
        "cycles chosen (2 / 3)": " / ".join(str(sum(len(m) == n for m in chosen)) for n in (2, 3)),
        "students who could be in a cycle": len(eligible_students),
        "students left out": len(eligible_students - matched),
        "chosen cycles that block two better ones": sum(
            blocks(members, totals[tuple(members)], found, matched) for members in chosen),
        "match score per teaching pair, chosen": round(
            sum(totals[tuple(m)] for m in chosen) / max(1, sum(len(cycle_edges(m)) for m in chosen)), 1),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "out")
    out = ap.parse_args().out
    # self-check: the 3-cycle (180) is chosen and blocks two swaps (240)
    blocking = {pair: 60 for pair in ((1, 2), (2, 3), (3, 1), (1, 4), (4, 1), (2, 5), (5, 2))}
    assert measure(blocking)["chosen cycles that block two better ones"] == 1
    observed = {name: pd.read_csv(out / "observed" / f"{name}.csv", dtype={"availability": str})
                for name in ("students", "skills", "teaches", "wants", "quiz_attempts", "sessions")}
    for name, value in measure(build_edges(observed)).items():
        print(f"{name:45s} {value}")


if __name__ == "__main__":
    main()
