# SkillCircle — Learn by Teaching

A peer-to-peer learning platform for college students: teach what you know, learn what you don't, and pay
for learning with credits earned by teaching.

[Rules and numbers](docs/RULES.md) · [Setup and deployment](CONTRIBUTING.md) · [Demo](DEMO.md) ·
[Synthetic data](synthetic/DATA_CARD.md)

## Problem

- Subject-only matching ignores skill level, language, availability and prerequisites.
- Self-reported levels are unreliable, and star ratings show likeability as well as learning.
- A strong student who gets nothing back stops teaching.
- Direct swaps rarely line up: A wants what B has, but B rarely wants what A has.

## What it does

- **Assessment:** quizzes from a reviewed question bank update a mastery estimate over a prerequisite graph
  of skills. Teaching a skill needs mastery and a teaching test.
- **Matching:** hard filters (mastery, level gap, shared language), then a weighted score with its reasons.
- **Exchange:** 2- and 3-person cycles, so nobody needs a direct swap.
- **Credits:** earned by teaching, spent on learning, paid out when both people confirm the session.
- **Study plans:** the path through the skill graph to a goal, with a recommended peer for each step.
- **Teacher accounts:** tiered prices in credits, group sessions and cash-outs.
- **Trust and safety:** college verification, help tickets with refunds, blocking, suspension, account deletion.
- **Progress:** dashboard with a streak and an activity calendar, and in-app notifications.
- **Languages:** the interface is in English, Hindi or Tamil; quiz questions, skill names and the privacy page
  are in English.

The rules are explicit, so every decision can be traced by hand. They have automated tests, but **no real
students have used the app**: the [classmate pilot](DEMO.md) has not been run.

## Results so far

All on a [synthetic campus](synthetic/DATA_CARD.md) of 600 students over 12 weeks, seeds 42, 1 and 2. The
generator assumes what the rules rely on, so these test the rules against an invented world.

**Mastery estimates** against the hidden truth at the end of the semester:

| Estimator | Correlation | Mean error | "Mastered" calls that are right | True masters found |
|---|---|---|---|---|
| App, with prerequisite cap | 0.77–0.78 | 0.15 | 45–52% | 40–43% |
| Share of correct answers (baseline) | 0.72–0.74 | 0.18 | 43–49% | 45–48% |

The app beats the baseline on correlation and error, but **about half of its "mastered" labels are wrong** and
it finds fewer true masters. The synthetic placement quiz has 4 questions; the app's usually has 10.

**Matching** against subject-only matching (seed 42, 619 searches):

| | Subject only | Rules |
|---|---|---|
| Searches with a teacher | 100% | 72% |
| Acceptance | 63% | 50% |
| Completion of booked sessions | 72% | 73% |
| Learning gain per completed session | 0.124 | 0.174 |
| Total gain per 100 searches | 5.6 | 6.3 |

The hard filters leave 28–37% of searches with no teacher, depending on the seed.

- **Teaching score:** its correlation with true teaching quality is 0.11–0.24, against 0.35–0.43 for star
  ratings, so **the target of beating star ratings is not met**. Ratings carry more weight in matching.
- **Exchange:** greedy selection chooses 32–35 cycles, leaves out 47–48% of students who could be in one, and
  10 of its choices block two better ones.
- **Credits:** with 3 starter credits, 20–22% of sessions are blocked for lack of credits and 28–34% of
  students end at zero or below. With 6, 4% are blocked (seed 42). To be decided before the pilot.

To reproduce, see the [data card](synthetic/DATA_CARD.md): generate the data, then run the `evaluate_*.py`
scripts and `replay_credits.py` in `synthetic/`.

## Architecture

```mermaid
flowchart LR
    FE[React app<br/>Vite] --> API[Flask API<br/>backend/]
    API --> CORE[Rules<br/>core/]
    API --> DB[(SQLite<br/>SQLAlchemy)]
    API --> LLM[[Ollama, then<br/>Groq, then Gemini]]
```

`core/` holds the rules as pure Python (no Flask, no database); folders are listed in
[CONTRIBUTING.md](CONTRIBUTING.md#layout).

## Limitations

- Mastery from short quizzes is a rough estimate.
- Skills like guitar or public speaking are hard to quiz.
- A small campus means few teachers for niche skills.
- LLM-written questions and plans can contain errors; questions are reviewed before use.
- Exam mode deters casual cheating only.
- Credit values and thresholds are untested starting points.

## References

- Roth, Sönmez, Ünver. *Kidney Exchange.* Quarterly Journal of Economics, 2004.
- Abraham, Blum, Sandholm. *Clearing Algorithms for Barter Exchange Markets.* ACM EC, 2007.
- Corbett, Anderson. *Knowledge Tracing.* User Modeling and User-Adapted Interaction, 1994.
- Piech et al. *Deep Knowledge Tracing.* NeurIPS, 2015.
- Vygotsky. *Mind in Society* (zone of proximal development), 1978.
- Hamilton, Ying, Leskovec. *GraphSAGE.* NeurIPS, 2017.
- He et al. *LightGCN.* SIGIR, 2020.

## Future scope

None of this is built. Each upgrade to an existing rule has to beat it.

| Upgrade | Replaces | Why |
|---|---|---|
| ILP exchange clearing with fairness terms (PuLP) | Greedy selection | Greedy can block two better cycles with one |
| BKT parameters fitted with `pyBKT`, compared with DKT on ASSISTments | Running average | Half of "mastered" labels are wrong |
| Teaching score shrinkage | Plain average | Short quizzes make scores noisy |
| Learning gain in the credit multiplier | Rating only | Ratings can be traded |
| LLM prerequisite extraction, embedding dedup | Hand-kept skill graph | New skills |
| Re-planning when mastery changes | Re-planning only when stuck | Plans go stale |

- **Real payments** (buying credits works only in test mode; needs legal advice first), **qualification
  checks** for teacher accounts, and **tutor search**.
- **GNN retrieval** (GraphSAGE, LightGCN): worth it only across many campuses.
- **Session intelligence:** transcription, topic segmentation, misconception detection.
- **Doubt assistant** over a learner's session notes, handing off to a peer when unsure.

## Running and deployment

Needs Python 3.10+ and Node 24.15+ (or 22.22+). From the repository root:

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
git; see [CONTRIBUTING.md](CONTRIBUTING.md#running), which also covers tests and database upgrades.

`.\start` is for development only. To put the site online, follow
[CONTRIBUTING.md](CONTRIBUTING.md#deploying): build the frontend, then serve it with `.\serve` behind a
Cloudflare Tunnel.
