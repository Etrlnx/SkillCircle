# SkillCircle — Learn by Teaching

A peer-to-peer learning platform for college students, where **every student can be both learner and
teacher**. Students teach what they know, learn what they don't, and pay for learning with credits earned by
teaching.

[Rules and numbers](docs/RULES.md) · [Setup and deployment](CONTRIBUTING.md) · [Demo](DEMO.md) ·
[Synthetic data](synthetic/DATA_CARD.md)

## Problem

- Subject-only matching ignores real skill level, language, availability and prerequisites.
- Self-reported skill levels are unreliable, and star ratings show likeability as well as learning.
- A strong student who teaches and gets nothing back stops teaching.
- Direct swaps rarely line up: A wants what B has, but B rarely wants what A has.

## What it does

- **Assessment:** quizzes from a reviewed question bank update a mastery estimate over a prerequisite graph
  of skills. Teaching a skill needs mastery and a teaching test.
- **Matching:** hard filters (mastery, level gap, shared language), then a weighted score with its reasons shown.
- **Exchange:** 2- and 3-person cycles, so nobody needs a direct swap.
- **Credits:** earned by teaching, spent on learning, moved only when both people confirm the session.
- **Study plans:** the path through the skill graph to a goal, with a recommended peer for each step.
- **Teacher accounts:** tiered prices in credits, group sessions and cash-outs.
- **Trust and safety:** college verification, help tickets with refunds, blocking, suspension, account deletion.
- Every page can be shown in English, Hindi or Tamil; quiz questions, skill names and the privacy page are
  in English.

## Status

The **MVP** is rule-based and explainable, so every decision can be traced by hand. It is built and has
automated tests, but **no real students have used it**: the classmate pilot in [DEMO.md](DEMO.md) has not
been run.

**Not built:** real payments (buying credits works only in test mode), checking a teacher's qualification, and
searching for tutors directly.

**v2 is planned, not built.** Each upgrade has to beat the MVP, its baseline:

| Upgrade | Replaces | Why |
|---|---|---|
| ILP exchange clearing with fairness terms (PuLP) | Greedy selection | Greedy can block two better cycles with one |
| BKT parameters fitted with `pyBKT`, checked on ASSISTments | Running average | Half of "mastered" labels are wrong (below) |
| Teaching score shrinkage | Plain average | Short quizzes make scores noisy |
| Learning gain in the credit multiplier | Rating only | Ratings can be traded |
| LLM prerequisite extraction, embedding dedup | Hand-kept skill graph | New skills |
| Re-planning when mastery changes | Re-planning only when stuck | Plans go stale |

## Results so far

All on a [synthetic campus](synthetic/DATA_CARD.md) of 600 students over 12 weeks, seeds 42, 1 and 2. The
generator already assumes what the rules rely on, so these check the rules against an invented world, not a
real one.

**Mastery estimates** against the hidden truth at the end of the semester
([evaluate_mastery.py](synthetic/evaluate_mastery.py)):

| Estimator | Correlation | Mean error | "Mastered" calls that are right | True masters found |
|---|---|---|---|---|
| App, with prerequisite cap (what it shows) | 0.77–0.78 | 0.15 | 45–52% | 40–43% |
| Share of correct answers (baseline) | 0.72–0.74 | 0.18 | 43–49% | 45–48% |

The app tracks mastery better than counting correct answers, but **about half of its "mastered" labels are
wrong** and it finds fewer true masters. The synthetic placement quiz has 4 questions and the app's has 10.
The estimate replaced Bayesian Knowledge Tracing with fixed parameters, which scored 0.69–0.70.

**Matching** against subject-only matching (seed 42, 619 searches,
[evaluate_matching.py](synthetic/evaluate_matching.py)):

| | Subject only | Rules |
|---|---|---|
| Searches with a teacher | 100% | 72% |
| Acceptance | 63% | 50% |
| Completion of booked sessions | 72% | 73% |
| Learning gain per completed session | 0.124 | 0.174 |
| Total gain per 100 searches | 5.6 | 6.3 |

The gain is higher, but acceptance is lower and the hard filters leave 28–37% of searches, depending on the
seed, with no teacher.

**Teaching score:** its correlation with true teaching quality is 0.11–0.24, against 0.35–0.43 for star
ratings, so **the target of beating star ratings is not met**
([evaluate_teaching.py](synthetic/evaluate_teaching.py)). One session's gain from 3- and 5-question quizzes is
mostly noise, so ratings carry more weight in matching.

**Exchange:** greedy chooses 32–35 cycles, leaves 47–48% of eligible students out, and 10 of its choices block
two better ones ([evaluate_exchange.py](synthetic/evaluate_exchange.py)).

**Credit economy** ([replay_credits.py](synthetic/replay_credits.py)): with 3 starter credits, 20–22% of
sessions are blocked for lack of credits and 28–34% of students end at zero or below. With 6, 4% are blocked
(seed 42). The value is still to be decided before the pilot.

To reproduce (for another seed, give every script the same `--out` folder):

```powershell
python synthetic/generate.py --students 600 --weeks 12 --seed 42
```
```powershell
python synthetic/evaluate_mastery.py
```

Run the other `evaluate_*.py` scripts and `replay_credits.py` the same way. `python -m pytest` covers the
functional behaviour, and `npm test` in `frontend/` the interface.

## Getting started

Needs Python 3.10+ and Node 24.15+ (or 22.22+).

```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\Activate.ps1
```
```powershell
pip install -r requirements.txt
```
```powershell
cd frontend; npm install; cd ..
```
```powershell
.\start
```

Then open http://localhost:5173. For demo accounts, follow [DEMO.md](DEMO.md). The question bank is not in
git; see [CONTRIBUTING.md](CONTRIBUTING.md#running).

**Upgrading an old database**, with the app stopped: `python tools/convert_slots.py` moves three daily slots to
one-hour slots, and `python tools/convert_tickets.py` adds help tickets, refunds and the credit shop. Both
save a backup first. After the change of mastery formula, `python tools/recalculate_mastery.py` shows
what stored estimates would become; add `--apply` to back up and save.

**After a change to the mastery formula**, `python tools/recalculate_mastery.py` replays every past quiz and lists what
would change. With the app stopped, `--apply` backs the database up and saves it; then start the app again.

## Architecture

```mermaid
flowchart LR
    FE[React app<br/>Vite] --> API[Flask API<br/>backend/]
    API --> CORE[Rules<br/>core/]
    API --> DB[(SQLite<br/>SQLAlchemy)]
    API --> LLM[[Ollama, then<br/>Groq, then Gemini]]
```

| Folder | Contents |
|---|---|
| `core/` | The rules as pure Python: no Flask, no database |
| `backend/` | API, database schema ([models.py](backend/models.py)), LLM calls, API tests |
| `frontend/` | React app |
| `synthetic/` | Data generator, evaluation scripts, seed skill graph |
| `tools/` | Database converters and other utilities |
| `docs/` | Rules and numbers |

## Limitations

- Mastery comes from short quizzes and is a rough estimate.
- Skills like guitar or public speaking are hard to quiz.
- A small campus means few teachers for niche skills.
- LLM-written questions and plans can contain errors; questions are reviewed before use.
- Exam mode deters casual cheating only.
- Credit values and thresholds are untested starting points.
- Real payments need legal advice first ([Credit shop](docs/RULES.md#credit-shop)).

## Future scope

- **Real payments and qualification checks** for teacher accounts, and tutor search.
- **GNN retrieval** (GraphSAGE, LightGCN): worth it only across many campuses.
- **Session intelligence:** transcription, topic segmentation, misconception detection.
- **Doubt assistant** over a learner's session notes, handing off to a peer when unsure.

## References

- Roth, Sönmez, Ünver. *Kidney Exchange.* Quarterly Journal of Economics, 2004.
- Abraham, Blum, Sandholm. *Clearing Algorithms for Barter Exchange Markets.* ACM EC, 2007.
- Corbett, Anderson. *Knowledge Tracing.* User Modeling and User-Adapted Interaction, 1994.
- Piech et al. *Deep Knowledge Tracing.* NeurIPS, 2015.
- Vygotsky. *Mind in Society* (zone of proximal development), 1978.
- Hamilton, Ying, Leskovec. *GraphSAGE.* NeurIPS, 2017 (future scope).
- He et al. *LightGCN.* SIGIR, 2020 (future scope).
