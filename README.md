# SkillCircle — Learn by Teaching

An AI-driven peer-to-peer learning platform where **every student is both a learner and a teacher**.
Students exchange skills instead of paying for classes. The AI decides *who should learn from whom*,
*whether a learner is ready*, *who is actually good at teaching*, and *how to arrange exchanges so
everyone gives and gets fairly*.

## Problem statement

Students have skills others want, and want skills others have, but:

- **Finding the right peer is hard.** Keyword matching ("Python" = "Python") ignores real skill level,
  availability and whether the teacher actually knows the prerequisites the learner is missing.
- **Self-reported skill levels are unreliable.** People over-claim, and star ratings measure likeability more than teaching.
- **Direct swaps rarely line up.** A wants what B has, but B rarely wants what A has.
- **Learners jump ahead.** Without prerequisites, a session on Machine Learning fails if the learner doesn't know Statistics.

## Proposed solution

SkillCircle builds a personal model of what each student knows, and uses it to recommend peers,
gate learning by prerequisites, measure real teaching effectiveness, and clear reciprocal exchanges
across the whole campus.

```
learn → quiz → mastery update → unlocks teaching → better exchange matches → learn more
```

## The five core modules

| # | Module | Technique | What it produces |
|---|--------|-----------|------------------|
| 1 | **Skill graph** | Seed tree + LLM-extracted prerequisites, embedding-based dedup | Prerequisite DAG of skills ([synthetic/skills.json](synthetic/skills.json) is the seed) |
| 2 | **Knowledge tracing** | Bayesian Knowledge Tracing (`pyBKT`) in the app; Deep Knowledge Tracing offline for comparison | P(student knows skill) for every student × skill |
| 3 | **Search & ranking** | Stage 1: GraphSAGE retrieval (LightGCN baseline). Stage 2: LightGBM LambdaRank re-ranker | Ranked list of teachers for a learner's request |
| 4 | **Reciprocal exchange matching** | Exchange cycles (≤ 3) on a directed graph, ILP clearing (greedy baseline), time credits for chains | Weekly set of fair exchange sessions |
| 5 | **Teaching effectiveness** | Learning gain = post-quiz − pre-quiz, aggregated per teacher | Score that replaces star ratings in ranking |

### How they connect

```
              ┌────────────── Skill graph (1) ───────────────┐
              │ prerequisites                    core skills │
              ▼                                              ▼
 quizzes → Knowledge tracing (2) ── mastery ──▶ Search & ranking (3)
              ▲                                      │ match scores
              │ post-quiz                            ▼
       sessions ◀──────────────────── Reciprocal exchange matching (4)
              │
              └─▶ Teaching effectiveness (5) ── learning gain ──▶ Search & ranking (3)
```

### Search pipeline (module 3)

1. **Retrieval** — GraphSAGE learns embeddings for users and skills from the graph
   (user–teaches→skill, user–wants→skill, user–session→user). It is *inductive*, so new students
   get an embedding from their profile immediately (cold start). LightGCN is the comparison baseline.
   Top ~100 candidates by embedding similarity.
2. **Re-ranking** — LightGBM `LGBMRanker(objective="lambdarank")` scores each (learner, candidate) pair on:
   core-skill coverage, teacher mastery, learner readiness, availability overlap, GNN similarity,
   teaching-effectiveness score. Labels come from outcomes: 0 ignored · 1 booked · 2 completed · 3 completed with good learning gain.
3. **Baseline** — the hand-weighted score, so every model has something to beat.

### Exchange matching (module 4)

Modelled on **kidney exchange** (Roth, Sönmez & Ünver 2004; Abraham, Blum & Sandholm 2007):
edge A→B if A can teach something B wants, weighted by the ranker's score. Find all cycles of
length ≤ 3, then choose disjoint cycles maximising total score (ILP with PuLP). Fairness terms
boost students who have taught more than they learned. Leftover students are served by
time-credit chains. A greedy solver is the baseline.

### Knowledge tracing (module 2)

BKT in production: four interpretable parameters per skill (prior, learn, guess, slip), works with
little data. Its weakness (skills treated independently) is covered by the skill graph: a child
skill's mastery is capped by its prerequisites. DKT (LSTM) is trained offline on the public
ASSISTments dataset and on the synthetic data to compare AUC.

## Data strategy: synthetic campus

A new app has no history, and modules 2–5 need it. [synthetic/generate.py](synthetic/generate.py)
simulates a semester on a campus with a **known hidden truth**:

- Hidden traits per student: ability, teaching quality, reliability, likeability, over-claiming bias.
- Hidden mastery per skill, capped by prerequisites; self-reported levels are noisy and inflated.
- Quizzes emitted BKT-style (guess/slip per skill) from the hidden mastery.
- Searches shown in a naive order (so **position bias** exists), bookings driven by hidden utility,
  no-shows, learning gain that depends on teacher quality and learner readiness.
- Ratings driven partly by likeability, so the data can show learning gain beats star ratings.
- First-years join mid-semester (cold start). Good learners start listing skills they learned (learn → teach loop).

Output is split: `out/observed/` (what the app can log — train on this) and `out/truth/`
(hidden variables — evaluate on this). Because the truth is known, every model can be scored on
whether it recovers it, not just on fitting noise.

**Limits, stated honestly:** synthetic data proves the pipeline works and that models recover
signal; it does not prove real-world accuracy. To close the gap: calibrate parameters against
ASSISTments, then run a small pilot with classmates and compare distributions.

```powershell
pip install -r requirements.txt
python synthetic/generate.py --students 600 --weeks 12 --seed 42
```

## Tech stack

| Layer | Choice |
|-------|--------|
| Frontend | React |
| Backend | Python Flask |
| Database | MySQL (skill prerequisites as an adjacency table; graph loaded into NetworkX in memory) |
| ML | LightGBM, PyTorch Geometric (GraphSAGE, LightGCN), pyBKT, PyTorch (DKT) |
| Optimisation | NetworkX (cycle enumeration), PuLP (ILP) |
| LLM | Prerequisite extraction for new skills, quiz question generation |

## Evaluation plan

| Module | Metric | Baseline |
|--------|--------|----------|
| Knowledge tracing | AUC on next-answer prediction; correlation with true mastery | Fraction-correct average |
| Retrieval | Recall@100 | Skill-keyword match |
| Ranking | NDCG@10, Precision@5 | Hand-weighted score |
| Exchange matching | Sessions matched, total score, fairness (give/get balance), runtime | Greedy |
| Teaching effectiveness | Correlation with true teaching quality | Average star rating |

## Deferred deliverables (back pocket)

- **Session intelligence** — Whisper transcription, topic segmentation, auto quiz, misconception detection.
- **RAG doubt assistant** — chatbot over a learner's past session notes, hands off to a peer when unsure.

## Repository layout

```
README.md            this plan
TASKS.md             ordered task list per module
kg.json              knowledge graph of the project's concepts, modules and decisions
index.json           comments and docstrings from the codebase, mapped to files (generated)
tools/build_index.py regenerates index.json
synthetic/
  skills.json        seed skill graph (prerequisite DAG)
  generate.py        synthetic campus generator
  out/               generated data (git-ignored)
```

## References

- Roth, Sönmez, Ünver. *Kidney Exchange.* Quarterly Journal of Economics, 2004.
- Abraham, Blum, Sandholm. *Clearing Algorithms for Barter Exchange Markets.* ACM EC, 2007.
- Corbett, Anderson. *Knowledge Tracing.* User Modeling and User-Adapted Interaction, 1994.
- Piech et al. *Deep Knowledge Tracing.* NeurIPS, 2015.
- Hamilton, Ying, Leskovec. *Inductive Representation Learning on Large Graphs (GraphSAGE).* NeurIPS, 2017.
- He et al. *LightGCN.* SIGIR, 2020.
- Burges. *From RankNet to LambdaRank to LambdaMART.* Microsoft Research Tech Report, 2010.
