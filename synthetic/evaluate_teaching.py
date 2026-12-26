"""Does average learning gain find good teachers better than star ratings do? (M6)

Scores every (teacher, topic) with enough sessions both ways, from out/observed/, and compares each
with the hidden teaching quality in out/truth/. Only sessions the app would settle are used:
completed and confirmed (the generator gives each of those a pre-quiz, a post-quiz and a rating).

Run:  python synthetic/generate.py && python synthetic/evaluate_teaching.py
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from anywhere
from core.teaching import MIN_SESSIONS, teaching_score  # noqa: E402

HERE = Path(__file__).parent


def evaluate(sessions, latent):
    """One row per (teacher, topic) with MIN_SESSIONS+ sessions: score, rating and true quality."""
    done = sessions[(sessions["status"] == "completed") & (sessions["confirmed"] == 1)]
    done = done.assign(gain=done["post_score"] - done["pre_score"])
    topics = done.groupby(["teacher", "skill"]).agg(
        sessions=("gain", "size"), score=("gain", lambda g: teaching_score(list(g))), rating=("rating", "mean"))
    topics = topics[topics["sessions"] >= MIN_SESSIONS].reset_index()
    return topics.join(latent.set_index("student")["teaching_quality"], on="teacher")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "out")
    out = ap.parse_args().out
    topics = evaluate(pd.read_csv(out / "observed" / "sessions.csv"),
                      pd.read_csv(out / "truth" / "student_latent.csv"))

    print(f"teacher-topics with {MIN_SESSIONS}+ sessions: {len(topics)} ({topics['teacher'].nunique()} teachers)")
    print("correlation with true teaching quality (1 = ranks teachers perfectly, 0 = no signal)")
    for name, column in (("average learning gain", "score"), ("average star rating", "rating")):
        print(f"  {name:22} {topics[column].corr(topics['teaching_quality']):.3f}")


if __name__ == "__main__":
    main()
