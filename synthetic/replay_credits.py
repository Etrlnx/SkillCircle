"""Replay the MVP credit rules (core/credits.py) over a generated semester.

Reads out/observed/ from generate.py, settles every session in day order, writes the ledger to
out/observed/credit_ledger.csv and prints how healthy the credit economy is.

The generator books sessions without knowing about credits, so "blocked" counts sessions the
app would have refused: a high share means starter credits or prices need tuning.

Run:  python synthetic/replay_credits.py [--out synthetic/out]
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from anywhere
from core.credits import Ledger, Session, gini  # noqa: E402

HERE = Path(__file__).parent


def replay(observed):
    students, sessions, teaches = observed["students"], observed["sessions"], observed["teaches"]
    learned_here = set(zip(teaches.loc[teaches["source"] == "learned_here", "student"],
                           teaches.loc[teaches["source"] == "learned_here", "skill"]))
    ledger = Ledger()
    opened = set()
    outcomes = []
    joins = students.assign(day=(students["joined_week"] - 1) * 7).sort_values("day")
    join_iter = iter(joins[["student", "day"]].itertuples(index=False))
    pending = next(join_iter, None)
    for row in sessions.sort_values(["day", "session_id"]).itertuples(index=False):
        while pending is not None and pending.day <= row.day:  # open accounts as students join
            ledger.open_account(pending.student, pending.day)
            opened.add(pending.student)
            pending = next(join_iter, None)
        rating = None if pd.isna(row.rating) else int(row.rating)
        s = Session(day=row.day, learner=row.learner, teacher=row.teacher, hours=row.hours, status=row.status,
                    confirmed=bool(row.confirmed), has_quizzes=not pd.isna(row.post_score), rating=rating,
                    learned_here=(row.teacher, row.skill) in learned_here)
        outcomes.append(ledger.apply(s))
    while pending is not None:
        ledger.open_account(pending.student, pending.day)
        opened.add(pending.student)
        pending = next(join_iter, None)
    return ledger, pd.Series(outcomes, index=sessions.sort_values(["day", "session_id"]).index), opened


def report(ledger, outcomes, opened, weeks):
    entries = pd.DataFrame(ledger.entries)
    balances = pd.Series({s: ledger.balance[s] for s in opened})
    # sum of entries must equal balances: the ledger is the only source of truth
    by_entries = entries.groupby("student")["amount"].sum().reindex(balances.index, fill_value=0)
    assert (by_entries - balances).abs().max() < 1e-9, "ledger and balances disagree"
    weekly_earned = entries[entries["reason"] == "teach"].assign(week=entries["day"] // 7)
    assert weekly_earned.groupby(["student", "week"])["amount"].sum().max() <= 10 + 1e-9, "weekly cap broken"

    earned = entries.loc[entries["reason"] == "teach", "amount"].sum()
    spent = -entries.loc[entries["reason"] == "learn", "amount"].sum()
    print(f"session outcomes    {outcomes.value_counts(normalize=True).round(3).to_dict()}")
    print(f"credits earned      {earned:.0f}   spent {spent:.0f}   (per week: {earned / weeks:.0f} / {spent / weeks:.0f})")
    print(f"balance             mean {balances.mean():.2f}, median {balances.median():.2f}, max {balances.max():.2f}")
    print(f"students at <= 0    {(balances <= 0).mean():.1%}")
    print(f"gini of balances    {gini(balances):.2f}")
    print("credit replay check passed")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "out")
    a = ap.parse_args()
    folder = a.out / "observed"
    observed = {name: pd.read_csv(folder / f"{name}.csv") for name in ("students", "sessions", "teaches")}
    ledger, outcomes, opened = replay(observed)
    pd.DataFrame(ledger.entries).to_csv(folder / "credit_ledger.csv", index=False)
    report(ledger, outcomes, opened, observed["sessions"]["week"].max())
    print(f"written to {folder / 'credit_ledger.csv'}")


if __name__ == "__main__":
    main()
