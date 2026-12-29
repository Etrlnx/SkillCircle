"""Synthetic SkillCircle campus generator.

Simulates one semester of a campus on SkillCircle: students with hidden skill
mastery, the noisy profiles they self-report, quizzes, search requests,
bookings and sessions. Learning in a session raises the learner's mastery, and
a learner who gets good enough may start listing the skill to teach, so the
learn -> teach loop is in the data.

Output (CSV) goes to two folders on purpose:
  out/observed/  only what the app could log   -> TRAIN models on this
  out/truth/     hidden variables the app never sees -> EVALUATE models on this

Run:  python synthetic/generate.py [--students 600] [--weeks 12] [--seed 42]
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent

BRANCH_SHARE = {"CSE": 0.40, "ECE": 0.25, "ME": 0.20, "Design": 0.15}
# How likely a student of each branch is to have touched a domain at all.
BRANCH_AFFINITY = {
    "CSE":    {"programming": 1.0, "data_ml": 0.8, "web": 0.8, "math": 0.6, "design": 0.3, "electronics": 0.2, "hobby": 0.4},
    "ECE":    {"programming": 0.7, "data_ml": 0.5, "web": 0.4, "math": 0.6, "design": 0.2, "electronics": 1.0, "hobby": 0.4},
    "ME":     {"programming": 0.4, "data_ml": 0.3, "web": 0.2, "math": 0.6, "design": 0.3, "electronics": 0.4, "hobby": 0.5},
    "Design": {"programming": 0.2, "data_ml": 0.1, "web": 0.5, "math": 0.1, "design": 1.0, "electronics": 0.1, "hobby": 0.6},
}
HOT_SKILLS = {"python_basics", "machine_learning", "react", "deep_learning", "ui_ux", "guitar", "sql"}
SLOTS = 21               # 7 days x (morning, afternoon, evening): people are free in blocks
BLOCK_HOURS = (range(6, 12), range(12, 16), range(16, 22))  # the app's one-hour slots in each block
TEACH_THRESHOLD = 0.6    # self-reported level at which people list a skill to teach
MAX_CANDIDATES = 15      # how many teachers one search result page shows
NO_BOOK_UTILITY = 4.0    # utility of "book nobody"; tunes the booking rate
PREFERRED_LANGUAGE = {"hindi": 0.45, "english": 0.30, "tamil": 0.25}
# P(also speaks language L | preferred language P): English is near-universal on campus
ALSO_SPEAKS = {
    "hindi":   {"english": 0.90, "tamil": 0.05},
    "english": {"hindi": 0.50, "tamil": 0.20},
    "tamil":   {"english": 0.90, "hindi": 0.25},
}
SESSION_HOURS = ([1.0, 1.5, 2.0], [0.5, 0.3, 0.2])
CONFIRM_RATE = 0.95      # share of completed sessions both people confirm


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def booking_utility(teacher_mastery, quality, overlap, readiness, same_branch, same_pref, no_common):
    """How much a learner wants to book a teacher, before noise (evaluate_matching.py reuses it)."""
    return (2.0 * teacher_mastery + 1.5 * quality + 1.0 * overlap + 0.8 * readiness + 0.3 * same_branch
            + 0.3 * same_pref - 3.0 * no_common)


def true_gain(quality, teacher_mastery, readiness, learner_mastery):
    """Mastery a learner gains in one session, before noise."""
    return quality * teacher_mastery * readiness * (1 - learner_mastery) * 0.6


def load_skills():
    skills = json.loads((HERE / "skills.json").read_text())
    seen = set()
    for s in skills:  # mastery is built in file order, so prereqs must come first
        assert set(s["prereqs"]) <= seen, f"{s['id']} is listed before its prerequisites"
        seen.add(s["id"])
    return skills


def add_split(df, weeks):
    """Tag rows train / val / test by week, so models never train on the future.

    First two-thirds of the weeks train, the next sixth validate, the rest test
    (12 weeks -> 1-8, 9-10, 11-12).
    """
    train_end, val_end = round(weeks * 2 / 3), round(weeks * 5 / 6)
    df["split"] = np.select([df["week"] <= train_end, df["week"] <= val_end], ["train", "val"], "test")
    return df


def hourly(row):
    """One student's blocks as 7 days x 24 hours, "1" = free."""
    free = {day * 24 + h for day in range(7) for block, hours in enumerate(BLOCK_HOURS) if row[day * 3 + block]
            for h in hours}
    return "".join("1" if i in free else "0" for i in range(7 * 24))


def simulate(n, weeks, seed):
    rng = np.random.default_rng(seed)
    skills = load_skills()
    K = len(skills)
    idx = {s["id"]: k for k, s in enumerate(skills)}
    prereq_idx = [[idx[p] for p in s["prereqs"]] for s in skills]
    difficulty = np.array([s["difficulty"] for s in skills])

    # ---- students: observable profile + hidden traits -------------------------
    branch = rng.choice(list(BRANCH_SHARE), n, p=list(BRANCH_SHARE.values()))
    year = rng.choice([1, 2, 3, 4], n, p=[0.3, 0.3, 0.2, 0.2])
    # first-years join mid-semester -> cold-start users with little history
    joined = np.where(year == 1, rng.integers(1, weeks * 2 // 3 + 1, n), 1)
    ability = rng.normal(0, 1, n)
    teaching_quality = rng.beta(2, 2, n)    # how much learners actually gain
    reliability = rng.beta(8, 1.5, n)       # chance of showing up to a session
    likeability = rng.beta(2, 2, n)         # inflates ratings, NOT learning
    overclaim = rng.normal(0.08, 0.10, n)   # self-report bias, mostly upward
    slot_p = np.tile([0.25, 0.35, 0.60], 7)
    slot_p[15:] += 0.2                      # weekends are freer
    avail = rng.random((n, SLOTS)) < slot_p
    preferred = rng.choice(list(PREFERRED_LANGUAGE), n, p=list(PREFERRED_LANGUAGE.values()))
    languages = [{p} | {lang for lang, q in ALSO_SPEAKS[p].items() if rng.random() < q} for p in preferred]

    # ---- hidden mastery, respecting the prerequisite tree ---------------------
    aff = np.array([[BRANCH_AFFINITY[b][s["domain"]] for s in skills] for b in branch])
    M = np.zeros((n, K))
    for k in range(K):
        exposed = rng.random(n) < aff[:, k] * (0.25 + 0.12 * year)
        level = sigmoid(ability + 0.4 * (year - 2.5) - 4 * (difficulty[k] - 0.4) + rng.normal(0, 0.5, n))
        if prereq_idx[k]:  # can't know a skill much better than its weakest prerequisite
            level = np.minimum(level, M[:, prereq_idx[k]].min(axis=1) + 0.15)
        M[:, k] = np.where(exposed, level, rng.uniform(0, 0.1, n))
    M0 = M.copy()

    guess = rng.uniform(0.10, 0.30, K)
    slip = rng.uniform(0.05, 0.15, K)

    def reported(s, k):
        return float(np.clip(M[s, k] + overclaim[s] + rng.normal(0, 0.08), 0, 1))

    def level_1_to_5(r):
        return int(1 + min(4, r * 5))

    # ---- self-reported profiles -----------------------------------------------
    # (student, skill) -> row. listed_week lets later code replay history; source says whether the
    # skill was known on joining ("profile") or learned on the platform ("learned_here", loop bonus).
    teaches = {}
    for s in range(n):
        for k in range(K):
            r = reported(s, k)
            if r >= TEACH_THRESHOLD and rng.random() < 0.7:  # not everyone lists everything
                teaches[(s, k)] = dict(student=s, skill=skills[k]["id"], reported_level=level_1_to_5(r),
                                       listed_week=joined[s], source="profile")

    popularity = 1 / (rng.permutation(K) + 1) ** 0.8
    popularity[[idx[h] for h in HOT_SKILLS]] *= 3
    wants = []
    want_sets = []
    for s in range(n):
        open_k = np.flatnonzero(M[s] < 0.4)
        w = popularity[open_k] * (0.3 + aff[s, open_k])
        pick = rng.choice(open_k, min(len(open_k), rng.integers(2, 6)), replace=False, p=w / w.sum())
        want_sets.append(list(pick))
        wants += [dict(student=s, skill=skills[k]["id"], target_level=int(rng.integers(3, 6))) for k in pick]

    # ---- quizzes: BKT-style emission from hidden mastery ----------------------
    quiz_rows = []

    def quiz(s, k, questions, week, kind):
        known = rng.random(questions) < M[s, k]
        correct = np.where(known, rng.random(questions) > slip[k], rng.random(questions) < guess[k])
        for q, c in enumerate(correct):
            quiz_rows.append(dict(student=s, skill=skills[k]["id"], week=week, kind=kind, question=q, correct=int(c)))
        return float(correct.mean())

    for s in range(n):
        for k in {k for (t, k) in teaches if t == s} | set(want_sets[s]):
            quiz(s, k, 4, joined[s], "placement")

    # ---- the semester: searches, bookings, sessions ---------------------------
    interactions, sessions = [], []
    unserved = 0
    req_id = 0
    test_week = round(weeks * 5 / 6) + 1  # first week of the test split (add_split)
    for week in range(1, weeks + 1):
        if week == test_week:
            M_test = M.copy()
        listed = {}
        for (t, k), row in teaches.items():
            if row["listed_week"] <= week and joined[t] <= week:
                listed.setdefault(k, []).append(t)
        for l in rng.permutation(n):
            if joined[l] > week or rng.random() > 0.5:
                continue
            open_wants = [k for k in want_sets[l] if M[l, k] < 0.75]
            if not open_wants:
                continue
            k = open_wants[rng.integers(len(open_wants))]
            cands = [t for t in listed.get(k, []) if t != l]
            req_id += 1
            if not cands:
                unserved += 1
                continue
            cands = rng.permutation(cands)[:MAX_CANDIDATES]
            # what a naive app shows: sorted by self-reported level, so position bias is real
            shown = sorted(cands, key=lambda t: -teaches[(t, k)]["reported_level"] - rng.random())

            readiness = M[l, prereq_idx[k]].min() if prereq_idx[k] else 1.0
            overlap = np.array([(avail[l] & avail[t]).sum() / max(1, avail[l].sum()) for t in shown])
            # a teacher with no common language is useless; a shared preferred language is a plus
            no_common = np.array([not (languages[l] & languages[t]) for t in shown])
            same_pref = preferred[shown] == preferred[l]
            utility = (booking_utility(M[shown, k], teaching_quality[shown], overlap, readiness,
                                       branch[shown] == branch[l], same_pref, no_common)
                       + rng.normal(0, 0.3, len(shown)))
            bias = 1 / np.log2(np.arange(len(shown)) + 2)
            weight = np.append(np.exp(1.5 * utility) * bias, np.exp(1.5 * NO_BOOK_UTILITY))
            choice = rng.choice(len(weight), p=weight / weight.sum())

            labels = np.zeros(len(shown), dtype=int)
            if choice < len(shown):
                t = shown[choice]
                if overlap[choice] == 0:
                    status = "unscheduled"  # no common free slot: never happened, nobody penalised
                else:
                    shows = (rng.random() < reliability[l], rng.random() < reliability[t])
                    status = {(True, True): "completed", (False, True): "no_show_learner",
                              (True, False): "no_show_teacher", (False, False): "no_show_both"}[shows]
                completed = status == "completed"
                labels[choice] = 1
                row = dict(session_id=len(sessions), request_id=req_id, week=week,
                           day=(week - 1) * 7 + int(rng.integers(7)), learner=l, teacher=t, skill=skills[k]["id"],
                           hours=float(rng.choice(SESSION_HOURS[0], p=SESSION_HOURS[1])), status=status,
                           confirmed=int(completed and rng.random() < CONFIRM_RATE),
                           pre_score=None, post_score=None, rating=None)
                if completed:
                    row["pre_score"] = quiz(l, k, 3, week, "pre")
                    gain = max(0.0, true_gain(teaching_quality[t], M[t, k], readiness, M[l, k]) + rng.normal(0, 0.03))
                    M[l, k] = min(1.0, M[l, k] + gain)
                    M[t, k] = min(1.0, M[t, k] + 0.02)  # teaching reinforces the teacher too
                    row["post_score"] = quiz(l, k, 5, week, "post")
                    r = 1 + 4 * sigmoid(3 * (likeability[t] - 0.5) + 8 * (gain - 0.08) + rng.normal(0, 0.5))
                    row["rating"] = int(np.clip(np.rint(r), 1, 5))
                    labels[choice] = 3 if gain >= 0.1 else 2
                    # learn -> teach loop: good learners start listing the skill
                    rep = reported(l, k)
                    if (l, k) not in teaches and rep >= TEACH_THRESHOLD and rng.random() < 0.5:
                        teaches[(l, k)] = dict(student=l, skill=skills[k]["id"], reported_level=level_1_to_5(rep),
                                               listed_week=week + 1, source="learned_here")
                sessions.append(row)
            for pos, (t, lab) in enumerate(zip(shown, labels)):
                interactions.append(dict(request_id=req_id, week=week, learner=l, skill=skills[k]["id"],
                                         teacher=t, position=pos + 1, label=int(lab)))

    observed = {
        "skills": pd.DataFrame([{**s, "prereqs": ";".join(s["prereqs"])} for s in skills]),
        "students": pd.DataFrame(dict(student=range(n), year=year, branch=branch, joined_week=joined,
                                      preferred_language=preferred,
                                      languages=[";".join(sorted(ls)) for ls in languages],
                                      availability=[hourly(row) for row in avail])),
        "teaches": pd.DataFrame(teaches.values()),
        "wants": pd.DataFrame(wants),
        "quiz_attempts": add_split(pd.DataFrame(quiz_rows), weeks),
        "interactions": add_split(pd.DataFrame(interactions), weeks),
        "sessions": add_split(pd.DataFrame(sessions), weeks),
    }
    truth = {
        "student_latent": pd.DataFrame(dict(student=range(n), ability=ability, teaching_quality=teaching_quality,
                                            reliability=reliability, likeability=likeability, overclaim=overclaim)),
        "mastery": pd.DataFrame([dict(student=s, skill=skills[k]["id"], initial=M0[s, k], at_test=M_test[s, k],
                                      final=M[s, k])
                                 for s in range(n) for k in range(K)]),
        "skill_params": pd.DataFrame(dict(skill=[s["id"] for s in skills], guess=guess, slip=slip)),
    }
    return observed, truth, dict(requests=req_id, unserved=unserved), (M0, prereq_idx)


def check(observed, truth, stats, M0, prereq_idx):
    """Fails loudly if the simulation stops behaving like the world it claims to model."""
    for k, pre in enumerate(prereq_idx):
        if pre:
            assert (M0[:, k] <= M0[:, pre].min(axis=1) + 0.15 + 1e-9).all(), "prerequisite cap violated"
    inter, sess = observed["interactions"], observed["sessions"]
    lat = truth["student_latent"].set_index("student")
    tq = lat.loc[inter["teacher"], "teaching_quality"].to_numpy()
    assert tq[inter["label"] > 0].mean() > tq[inter["label"] == 0].mean(), "bookings ignore teaching quality"
    done = sess[sess["status"] == "completed"]
    assert (done["post_score"] - done["pre_score"]).mean() > 0, "sessions do not teach anything"
    like = lat.loc[done["teacher"], "likeability"].to_numpy()
    assert np.corrcoef(done["rating"], like)[0, 1] > 0, "ratings ignore likeability"
    assert not sess.loc[sess["status"] != "completed", "confirmed"].any(), "only completed sessions can be confirmed"
    langs = observed["students"].set_index("student")["languages"].str.split(";").apply(set)
    no_common = [not (langs[a] & langs[b]) for a, b in zip(sess["learner"], sess["teacher"])]
    assert np.mean(no_common) < 0.02, "bookings ignore language"
    assert set(sess["split"]) == {"train", "val", "test"}, "split is missing a part"

    per_skill = observed["teaches"].groupby("skill").size()
    print(f"students            {len(observed['students'])}")
    print(f"requests            {stats['requests']}  (unserved: {stats['unserved']})")
    print(f"interaction rows    {len(inter)}")
    print(f"booking rate        {inter.groupby('request_id')['label'].max().gt(0).mean():.2f}")
    print(f"session status      {sess['status'].value_counts(normalize=True).round(2).to_dict()}")
    print(f"preferred language  {observed['students']['preferred_language'].value_counts(normalize=True).round(2).to_dict()}")
    print(f"mean learning gain  {(done['post_score'] - done['pre_score']).mean():.3f} (quiz score)")
    print(f"teachers per skill  min {per_skill.min()}, median {int(per_skill.median())}")
    print(f"quiz attempts       {len(observed['quiz_attempts'])}")
    print("self-check passed")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--students", type=int, default=600)
    ap.add_argument("--weeks", type=int, default=12)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=HERE / "out")
    a = ap.parse_args()

    observed, truth, stats, (M0, prereq_idx) = simulate(a.students, a.weeks, a.seed)
    for folder, tables in (("observed", observed), ("truth", truth)):
        (a.out / folder).mkdir(parents=True, exist_ok=True)
        for name, df in tables.items():
            df.to_csv(a.out / folder / f"{name}.csv", index=False)
    check(observed, truth, stats, M0, prereq_idx)
    print(f"written to {a.out}")


if __name__ == "__main__":
    main()
