# Data card: SkillCircle synthetic campus

**What it is:** one simulated semester of a campus using SkillCircle, produced by
[generate.py](generate.py), with the credit ledger added by [replay_credits.py](replay_credits.py).

**Why it exists:** a new app has no history, but matching, knowledge tracing, teaching scores and
the credit economy all need some. Because the generator knows the hidden truth, every model can be
scored on whether it recovers that truth.

**What it can't do:** prove real-world accuracy. Every pattern in it was put there by the
assumptions below. Use it to test pipelines and compare methods, then confirm with ASSISTments
(knowledge tracing) and a classmate pilot.

```powershell
python synthetic/generate.py --students 600 --weeks 12 --seed 42
python synthetic/replay_credits.py
```

Same seed and arguments → identical files.

## Folders

| Folder | Contents | Use |
|---|---|---|
| `out/observed/` | Only what the app could log | Train models, run app rules |
| `out/truth/` | Hidden variables the app never sees | Evaluate models only. **Never** use as a feature. |

## Size (default run: 600 students, 12 weeks, seed 42)

| File | Rows |
|---|---|
| students | 600 |
| skills | 35 |
| teaches | 1,258 |
| wants | 2,069 |
| quiz_attempts | 25,352 |
| interactions | 37,530 |
| sessions | 2,178 |
| credit_ledger | 3,252 |

## Columns: `out/observed/`

**students.csv**

| Column | Meaning |
|---|---|
| student | ID |
| year | 1–4 |
| branch | CSE, ECE, ME, Design |
| joined_week | 1 for most; first-years join between weeks 1 and 8 (cold start) |
| preferred_language | hindi, english or tamil |
| languages | All languages spoken, `;`-separated (includes the preferred one) |
| availability | 168 characters, 1 = free: one per hour, Monday 00:00 to Sunday 23:00 (day × 24 + hour). Students are free in whole blocks: 06:00–12:00, 12:00–16:00 or 16:00–22:00, never at night |

**skills.csv** — copy of [skills.json](skills.json): id, name, domain, difficulty (0–1), prereqs (`;`-separated ids).

**teaches.csv** — skills a student lists to teach.

| Column | Meaning |
|---|---|
| student, skill | Who teaches what |
| reported_level | Self-reported 1–5 (inflated by over-claiming) |
| listed_week | Week the listing appears |
| source | `profile` (known on joining) or `learned_here` (learned in a session, then listed; earns the loop bonus) |

**wants.csv** — student, skill, target_level (3–5).

**quiz_attempts.csv** — one row per question answered.

| Column | Meaning |
|---|---|
| student, skill, week | Who, what, when |
| kind | `placement` (4 Q on joining, per listed or wanted skill), `pre` (3 Q), `post` (5 Q) |
| question | 0-based index within that quiz |
| correct | 0 / 1 |
| split | train / val / test |

**interactions.csv** — one row per teacher shown in a search result (for ranking).

| Column | Meaning |
|---|---|
| request_id, week, learner, skill | The search |
| teacher, position | Who was shown, at which rank (1 = top) |
| label | 0 not booked · 1 booked, not completed · 2 completed · 3 completed with gain ≥ 0.1 |
| split | train / val / test |

**sessions.csv** — one row per booking.

| Column | Meaning |
|---|---|
| session_id, request_id | IDs |
| week, day | When (day 0 = Monday of week 1) |
| learner, teacher, skill | Who, what |
| hours | Booked length: 1, 1.5 or 2 |
| status | `completed`, `no_show_learner`, `no_show_teacher`, `no_show_both`, `unscheduled` (no common slot) |
| confirmed | 1 if both confirmed the hours (completed sessions only) |
| pre_score, post_score | Quiz score 0–1 (completed sessions only) |
| rating | 1–5 from the learner (completed sessions only) |
| split | train / val / test |

**credit_ledger.csv** (from replay_credits.py) — day, student, amount (+/−), reason
(`starter`, `learn`, `teach`, `no_show`).

## Columns: `out/truth/`

| File | Columns | Meaning |
|---|---|---|
| student_latent | ability, teaching_quality, reliability, likeability, overclaim | Hidden traits (see assumptions) |
| mastery | student, skill, initial, at_test, final | True mastery 0–1 at semester start, at the start of the test weeks, and at the end |
| skill_params | skill, guess, slip | Per-skill quiz guess and slip probabilities |

## Splits

By week, so models never train on the future: weeks 1–8 train, 9–10 validation, 11–12 test
(two-thirds / one-sixth / one-sixth for other lengths). Static tables (students, skills, teaches,
wants) have no split.

## Generative assumptions

**Students**
- Branch shares: CSE 40%, ECE 25%, ME 20%, Design 15%. Years 1–4: 30/30/20/20%.
- Hidden traits: ability ~ Normal(0, 1); teaching quality ~ Beta(2, 2); reliability ~ Beta(8, 1.5)
  (mean ≈ 0.84 chance of attending); likeability ~ Beta(2, 2); over-claiming ~ Normal(0.08, 0.10).
- Availability: evenings and weekends are more likely free.
- Languages: preferred Hindi 45%, English 30%, Tamil 25%. Others added with fixed probabilities;
  English is spoken by ~90% of Hindi and Tamil speakers.

**Mastery**
- A student touches a skill with probability set by branch affinity for its domain and by year.
- Touched skills: mastery = sigmoid(ability + year effect − difficulty effect + noise); untouched: 0–0.1.
- A skill's mastery is capped at its weakest prerequisite + 0.15.

**Profiles**
- Self-reported level = mastery + over-claiming + noise. Students list a skill to teach when it
  reaches 0.6, 70% of the time.
- Wants: 2–5 skills with mastery < 0.4, chosen by popularity (Zipf, with hot skills ×3) and branch interest.

**Quizzes**
- Each question: the student knows it with probability = mastery; correct with 1 − slip if known,
  guess if not (BKT emission). Guess 0.1–0.3 and slip 0.05–0.15 per skill.

**Searches and bookings**
- Each week, each joined student searches with probability 0.5 for one unmastered wanted skill.
- Up to 15 listed teachers are shown, sorted by self-reported level (a naive app), so the top
  positions get more bookings (**position bias**).
- Booking choice depends on hidden utility: teacher mastery, teaching quality, availability
  overlap, learner readiness, same branch, same preferred language, and a large penalty for no
  common language. About a third of searches book nobody.

**Sessions**
- No common free slot → `unscheduled`. Otherwise learner and teacher each attend with their reliability.
- Learning gain = teaching quality × teacher mastery × learner readiness × (1 − learner mastery) × 0.6 + noise.
- The teacher's mastery rises by 0.02 (teaching reinforces).
- Rating depends on teacher likeability **and** gain, so ratings are biased by likeability.
- 50% of learners who become good enough list the skill to teach (`source = learned_here`).
- 95% of completed sessions are confirmed by both.

## Known limitations

- Quizzes have the guess and slip that the app's mastery estimate corrects for (BKT assumes them too), so both
  look better here than on real data.
  Compare BKT and DKT on ASSISTments only.
- Booking behaviour ignores credits. The replay reports sessions that credits would have blocked
  instead of simulating learners changing behaviour.
- No exchange cycles are simulated; `evaluate_exchange.py` builds them from teaches and wants.
- Skill popularity, branch affinities and trait distributions are plausible guesses, not measured.

## Credit replay: first results (seed 42, MVP rule values)

| Starter credits | No-show penalty | Sessions blocked | Students at ≤ 0 | Gini |
|---|---|---|---|---|
| **3 (current)** | **1** | **22.4%** | **33.0%** | **0.75** |
| 3 | 0.5 | 20.2% | 23.8% | 0.73 |
| 6 | 1 | 4.4% | 9.8% | 0.57 |
| 6 | 0.5 | 3.5% | 7.3% | 0.56 |

With 3 starter credits, a fifth of bookings would be refused and a third of students end at zero,
because most students learn more than they teach. Raising starter credits to 6 fixes most of it.
M5 was built with 3; to be decided before the pilot.
