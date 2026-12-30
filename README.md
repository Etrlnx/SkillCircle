# SkillCircle — Learn by Teaching

A peer-to-peer learning platform where **every student is both a learner and a teacher**.
Students teach what they know, learn what they don't, and pay for learning with credits they earn
by teaching. The platform checks what each student actually knows, matches learners with peers
a step above them, forms 3-person exchange circles, and builds study plans out of real peers.

The project ships in two releases:

- **MVP** — rule-based and explainable. Every decision can be traced by hand, so the whole team
  understands the system before the ML arrives.
- **v2** — a learned model (fitted BKT) and optimal exchange clearing (ILP), each
  measured against the MVP's rule-based version as its baseline.

**Contents:** [Problem](#problem-statement) · [Releases](#releases-at-a-glance) · [Getting started](#getting-started) · [Architecture](#architecture) · [MVP modules](#mvp-modules) · [v2](#v2-release) · [Evaluation](#evaluation)

## Problem statement

- **Finding the right peer is hard.** Subject-only matching ignores real skill level, language,
  availability and whether the learner has the prerequisites.
- **Self-reported skill levels are unreliable**, and star ratings show likeability more than learning.
- **One-way teaching has no reward.** If a strong student teaches and gets nothing back, they leave.
- **Direct swaps rarely line up.** A wants what B has, but B rarely wants what A has.
- **Tutor time gets wasted** on learners who have already mastered a topic or are stuck because of
  a missing prerequisite.

## Releases at a glance

| Part | MVP (rule-based) | v2 (learned / optimised) |
|---|---|---|
| Skill tree | Prerequisite DAG from [synthetic/skills.json](synthetic/skills.json), readiness checks | LLM extraction of prerequisites for new skills, embedding dedup |
| Assessment | LLM quiz generator → reviewed question bank; BKT with fixed parameters | BKT parameters fitted with `pyBKT`, validated on ASSISTments |
| Matching | Weighted rule-based score with hard filters and shown reasons | No change planned |
| Exchange | Mutual (2-person) and 3-person cycles, greedy selection | ILP clearing with fairness terms |
| Credits & hours | Ledger, confirmed learning hours, capped rating multiplier, graduation and stall rules | Learning gain in the multiplier; balances in the ILP fairness objective |
| Teaching effectiveness | Average learning gain per teacher per topic | Shrinkage for teachers with few sessions |
| AI tools | Quiz generator; study plan generator that walks the skill tree and names a peer per step | Study plan re-plans as mastery changes |

## Getting started

Setup, layout and coding conventions are in [CONTRIBUTING.md](CONTRIBUTING.md). To see the MVP working with
demo accounts, follow [DEMO.md](DEMO.md).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
flask --app backend import-questions
python -m pytest
```

Questions load as pending: approve them on the Review page. For local testing only, add `--approve`.

Run the app (two terminals, hot reload):

```powershell
flask --app backend run --debug
```
```powershell
cd frontend; npm install; npm run dev
```

Then open http://localhost:5173. Or build the frontend once (`npm run build` in `frontend/`) and
Flask serves everything at http://localhost:5001.

**Upgrading a database from before one-hour slots:** the app refuses to start on it. Stop the app, then run
the script below (add the database file as an argument if it isn't `instance/skillcircle.db`). It saves a
backup next to the database, then turns each morning into the hours 06:00–12:00, each afternoon into
12:00–16:00 and each evening into 16:00–22:00. Nothing else changes.

```powershell
python tools/convert_slots.py
```

## Architecture

### Tech stack

| Layer | Choice |
|---|---|
| Frontend | React (Vite, React Router) |
| Backend | Python Flask |
| Database | SQLite via SQLAlchemy (skill graph as an adjacency table) |
| MVP logic | Plain Python in `core/`: skill tree (graphlib), BKT update, rule-based score, cycle finding (NetworkX) |
| v2 ML | pyBKT, PuLP, PyTorch (optional DKT) |
| LLM | Qwen 3.5 9B locally with Ollama, then Groq, then Gemini: quiz generation, study-plan activities; v2: prerequisite extraction |

### Project workflow

#### From sign-up to booking

```mermaid
flowchart TD
    A([Sign up]) --> V[Verify college<br/>3 starter credits]
    V --> B[Profile<br/>languages, availability,<br/>skills to teach and learn]
    B --> C[Placement quiz<br/>BKT mastery]
    C --> D{Mastery ≥ 0.85?}
    D -- Yes --> T[May list the skill to teach]
    D -- No --> G[Learning goal]
    G -.->|advice only| R[Readiness check on<br/>prerequisite DAG]
    G --> P[Study plan]
    G -->|unless stuck| M[Matching<br/>hard filters + score]
    T --> M
    M -.->|a peer per step| P
    M --> O[One-way or mutual request]
    M --> X[Exchange cycle<br/>2 or 3 people]
    O -->|teacher accepts| S[Book session]
    X -->|all accept| S
```

#### From session to credits and mastery

```mermaid
flowchart TD
    S([Book session]) --> Q1[Pre-quiz] --> L[Session] --> Q2[Post-quiz]
    Q2 --> H[Both confirm outcome<br/>learner rates]
    H --> CR[Credits and learning hours]
    CR --> TS[Teaching score]
    CR -->|credits to spend| N([Next booking])
    Q1 --> U[Mastery update]
    Q2 --> U
    TS --> M([Next matching])
    U --> M
```

### Frontend

A React app. Every page can be shown in English, Hindi or Tamil.

#### Overview

```mermaid
flowchart TD
    U([Student, teacher or admin]) --> APP[React app<br/>Vite + React Router]
    APP --> AUTH[Student and teacher<br/>login / sign-up]
    APP --> ST[Student pages]
    APP --> AD[Admin pages]
    AUTH & ST & AD -->|API requests| API[Flask backend]
```

#### Student pages

```mermaid
flowchart LR
    ST[Student pages] --> PR[Profile]
    ST --> SK[Skill tree]
    ST --> MA[Matches and<br/>cycle proposals]
    ST --> SP[Study plan]
    ST --> QZ[Quizzes]
    ST --> SE[Sessions]
    ST --> NO[Notifications]
```

#### Admin pages

```mermaid
flowchart LR
    AD[Admin pages] --> ADM[Admin: reports, sessions,<br/>users, skills]
    AD --> QR[Question review]
```

In development the app runs on http://localhost:5173. After `npm run build`, Flask serves it on
http://localhost:5001.

### Backend

The Flask app registers one module per area in `backend/`. The rules themselves are pure Python in `core/`, with no
Flask and no database. Arrows show the main dependencies, not every import.

#### Overview

```mermaid
flowchart TD
    FE[React app] --> FL[Flask app<br/>backend/__init__.py]
    FL --> API[API modules<br/>backend/]
    API --> CORE[Rules<br/>core/]
    API --> ORM[models.py<br/>SQLAlchemy] --> DB[(SQLite)]
    API --> GEN[generator.py] --> LLM[[Ollama, Groq,<br/>Gemini]]
```

Accounts, safety and notifications (`auth.py`, `safety.py`, `notifications.py`) and the rate limits (`limits.py`) sit in
`backend/` with no rules of their own in `core/`.

#### Skills and quizzes

```mermaid
flowchart LR
    subgraph backend
        AP[api.py<br/>profile, skill tree]
        QU[quizzes.py]
        GEN[generator.py]
    end
    subgraph core
        CT[skill_tree.py]
        CB[bkt.py]
    end
    QU --> AP
    AP --> CT
    AP --> CB
    QU --> CB
    QU --> GEN
```

#### Matching and exchange

```mermaid
flowchart LR
    subgraph backend
        EX[exchange.py]
        MT[matching.py]
        SS[sessions.py]
    end
    subgraph core
        CE[exchange.py<br/>NetworkX]
        CM[matching.py]
    end
    EX --> CE
    EX --> MT
    MT --> CM
    MT --> SS
```

#### Sessions, credits and teaching score

```mermaid
flowchart LR
    subgraph backend
        SS[sessions.py]
        LG[ledger.py]
    end
    subgraph core
        CC[credits.py]
        CTE[teaching.py]
    end
    SS --> LG
    SS --> CC
    SS --> CTE
    LG --> CC
```

#### Study plans

```mermaid
flowchart LR
    subgraph backend
        PL[plans.py]
        MT[matching.py<br/>peer per step]
        GEN[generator.py<br/>activity text]
    end
    subgraph core
        CP[plan.py]
        CT[skill_tree.py]
    end
    PL --> CP
    PL --> CT
    PL --> MT
    PL --> GEN
```

#### v2 upgrades (planned)

```mermaid
flowchart LR
    BKT2[pyBKT fitted BKT<br/>optional PyTorch DKT] -.->|replaces fixed parameters| CB[core/bkt.py]
    ILP[PuLP ILP clearing] -.->|replaces greedy selection| CE[core/exchange.py]
```

### Database (MVP)

SQLite through SQLAlchemy ([backend/models.py](backend/models.py)), with foreign keys and WAL mode on.
The database is one file, `instance/skillcircle.db`.

`Users` (with role: student/admin) · `StudentProfiles` · `UserLanguages` · `Availability` ·
`Skills` · `SkillPrerequisites` · `SkillsOffered` · `LearningGoals` · `QuestionBank` ·
`Quizzes` · `QuizStrikes` · `QuizAttempts` · `SessionExams` · `Mastery` · `MatchRequests` · `ExchangeCycles` · `ExchangeCycleMembers` ·
`Sessions` (confirmed hours) · `SessionMastery` · `Reviews` · `CreditLedger` · `StudyPlans` · `Notifications` · `Tickets` · `Blocks` (safety) · `Payouts` · `GroupSessions` · `GroupSeats`

Main relationships, split by area (conceptual; [backend/models.py](backend/models.py) has the exact schema):

#### Accounts and safety

```mermaid
erDiagram
    direction LR
    Users ||--o| StudentProfiles : has
    Users ||--o| Teachers : "may be"
    Users ||--o{ UserLanguages : speaks
    Users ||--o{ Availability : sets
    Users ||--o{ Notifications : receives
    Users ||--o{ Tickets : "files or is named in"
    Users ||--o{ Blocks : "blocks or is blocked"
```

#### Skills, goals and study plans

```mermaid
erDiagram
    direction LR
    Skills ||--o{ SkillPrerequisites : requires
    Users ||--o{ SkillsOffered : teaches
    Skills ||--o{ SkillsOffered : "offered as"
    Users ||--o{ LearningGoals : wants
    Skills ||--o{ LearningGoals : "targeted by"
    Users ||--o{ StudyPlans : follows
    Skills ||--o{ StudyPlans : "goal of"
```

#### Quizzes and mastery

`Users` and `Skills` are also linked to each of `Quizzes`, `QuizAttempts` and `Mastery`.

```mermaid
erDiagram
    direction LR
    Sessions |o--o{ Quizzes : "pre and post"
    Sessions |o--o{ QuizAttempts : "pre and post"
    QuestionBank ||--o{ QuizAttempts : "answered in"
    Skills ||--o{ QuestionBank : "has questions"
    Skills ||--o{ Mastery : "measured in"
    Users ||--o{ Mastery : holds
```

#### Matching and exchange

```mermaid
erDiagram
    direction LR
    Users ||--o{ MatchRequests : "sends or receives"
    Skills ||--o{ MatchRequests : "requested for"
    Users ||--o{ ExchangeCycleMembers : joins
    Skills ||--o{ ExchangeCycleMembers : "taught in"
    ExchangeCycles ||--|{ ExchangeCycleMembers : contains
    ExchangeCycles |o--o{ Sessions : "free swap"
```

#### Sessions and credits

```mermaid
erDiagram
    direction LR
    Users ||--o{ Sessions : "teaches or learns"
    Skills ||--o{ Sessions : "topic of"
    Sessions ||--o| Reviews : gets
    Sessions ||--o| SessionMastery : "before and after"
    Sessions |o--o{ CreditLedger : settles
    Users ||--o{ CreditLedger : owns
```

## Pricing

A session with a **teacher account** costs more credits than one with a student who teaches (1 an hour). The
teacher receives exactly what the learner paid: no rating multiplier, earning cap or same-pair limit.

| Teacher level | 1-to-1, per hour | Group seat, per hour |
|---|---|---|
| 1 | 10 | 2 |
| 2 | 13 | 3 |
| 3 | 20 | 4 |

- Each is multiplied by the course band (difficulty under 0.4 basic, under 0.6 intermediate, otherwise advanced:
  1 / 1.25 / 1.5), rounded to whole credits, no more than a cap of 25. Quiz scores do not set it.
- An admin edits the rates, multipliers, cap and discount, and sets each teacher's level. A teacher starts at level
  1: a typed qualification is not verified, so it sets no price. Past rates are kept.
- **Prerequisite discount** (10%, 1-to-1 only): off the price when the learner has mastered every prerequisite of
  the course, the teacher has agreed and an admin allows it. A course with no prerequisites has none.
- The price is locked at booking, or for a group when it opens. Sessions that are part of a swap have none.
- **Starter credits come with [college verification](#college-verification)**, not with sign-up, and **cannot pay a
  teacher account**, so that made-up accounts can't be used to hand money to one.
- **Mastery bonus:** 1 credit to the teacher account whose session takes a learner to mastery, once per learner
  and topic. A refund of that session takes it back.

## Credit shop

- **Buy:** 1 credit costs ₹30. **No payment is built.** With `SHOP_TEST_MODE=1` the button adds credits free of
  charge, for demos; without it, buying is off. Never pay real money for a cash-out from a test-mode site.
- **Cash out:** verified teacher accounts only, at ₹15 a credit, and only credits earned by teaching (including
  bonuses). Bought and starter credits, refunded sessions and sessions under an open help ticket do not count.
- Earnings can be cashed out **14 days** after they arrive, leaving time to complain and refund.
- Beside each request the admin sees who paid the teacher, when they joined, whether they are verified and how
  much of it could have been bought.
- A request holds the credits at once. An admin pays outside the app and marks it paid, or rejects it and the
  credits return. No bank details are stored.
- Before real money: take legal advice (RBI rules on prepaid instruments, tax on payouts).

## Group sessions

A teacher account opens a class for a skill it teaches, with 3 to 8 seats, from the Sessions page. A student
takes a seat without sending a match request. Each seat is an ordinary session, so quizzes, confirming, refunds
and help tickets work as above (the teacher confirms each student). A group with fewer than 3 students at its
start is cancelled and nobody is charged.

## College verification

Anyone can show they belong to a college, from the profile page. It brings the 3 starter credits, once, and a
teacher account needs it to cash out:

1. **Emailed code:** a 6-digit code to an address on `COLLEGE_EMAIL_DOMAINS` (10 minutes, 5 tries, 3 sends an
   hour). Needs `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM`.
2. **Fallback:** a photo of the college ID card and its number, approved or rejected by an admin. The photo is
   deleted on the decision; the number is kept. One address or number verifies one account (`name+x@` counts as
   `name@`).

This proves college membership, not a qualification, so admins still set price levels. Changing the institution
removes a verification that came from the ID card. Accounts from before this rule keep their starter credits.
Without `SMTP_HOST` every student goes through the ID card, so set up mail before real use.

## MVP modules

### 1. Profiles and skill tree

A profile holds education level, languages (Hindi, English and Tamil for now; the site can be shown in
any of the ones selected), availability (7 days × 24 one-hour slots), skills to teach and skills to
learn with a target level.

The hours are open round the clock. A day runs from 04:00 to 04:00 and has three periods: **Morning**
04:00–12:00, **Noon** 12:00–16:00 and **Evening** 16:00–04:00. The user picks a day, then a period, then
ticks the hours or "Select all". The hours 00:00–04:00 belong to the day before, so Monday evening ends on
Tuesday morning, and the screen says so.

Skills form a **prerequisite DAG** (e.g. Machine Learning ← Pandas, Statistics, Linear Algebra).
**Readiness** for a skill = the learner's lowest mastery among its prerequisites. A learner who is
not ready is shown which prerequisites to learn first.

### 2. Assessment: question bank and Bayesian Knowledge Tracing

- **Quiz generator (AI):** an LLM generates questions per skill and difficulty, with options, answer
  and explanation. A reviewer approves them into the **question bank**. Outside the math skills,
  questions are conceptual, not numerical. Quizzes used for scoring come only from the reviewed bank,
  so before and after quizzes are comparable.
- **Placement quiz** when a student adds a skill (to teach or to learn).
- **Pre- and post-session quiz** (3 and 5 questions) for every session.
- **BKT** updates P(student knows skill) after each quiz. MVP uses fixed parameters (prior 0.3, learn 0.15,
  guess 0.2, slip 0.1), so juniors can follow each update by hand. Each answer is weighed with Bayes' rule, and
  the learning step is applied once between quizzes, not between answers, so their order doesn't matter.
- A child skill's mastery is capped by its prerequisites (prerequisite mastery + 0.15).

**Mastery thresholds** (one number, easy to reason about):

| Mastery | Meaning |
|---|---|
| ≥ 0.85 | **Mastered**: may take the teaching test; no more learner sessions in it ("graduated") |
| < 0.85 | Learner in that skill |

Self-reported levels are kept for display only.

**Teaching test.** Listing a skill to teach needs mastery and then a teaching test: 10 questions, medium and
hard, at least 8 correct (a guesser passes about 0.04% of the time). It runs in exam mode, has its own 3 tries
a week and leaves mastery alone. Teachers listed before the test existed keep their booked sessions and swaps
but get no new requests until they pass. A skill with fewer than 10 medium and hard questions is filled up
with others, so bank more for those.

**Unified test.** Python Basics, SQL and Git are split into subtopics
([synthetic/subtopics.json](synthetic/subtopics.json)). The learner ticks the ones they know and takes one
test: depth + 1 questions for each. It counts as a placement (exam mode, the same 3 tries), and mastery can't
pass the share of the skill's depth that was tested. Questions get their subtopic from a `subtopic` field in
the imported file.

**Quiz rules.** A placement quiz starts from the 0.3 prior and replaces the estimate (7 of 10 right is
enough for mastery, 6 is not). Every quiz shows its questions and their options in
a new order.

| Rule | How it works |
|---|---|
| Placement length | 10 questions. 5 for Spanish, Japanese, guitar, music theory, public speaking, Figma, UI/UX and Photoshop. 20 for Machine Learning, Deep Learning, NLP and Computer Vision (4 or more skills underneath), 8 of them hard. A long quiz opens once 10 questions are approved |
| Retake | 3 placements per skill in any 7 days, voided ones included. After a score of half or less, the next placement repeats the questions missed and fills up with others, new ones first. Above half, it is a fresh draw |
| Practice | Always the same 5 questions of a skill (its first 5 approved). Not scored; shows answers and explanations. Placement and session quizzes avoid them while the bank has enough others; if an open quiz uses any, practice waits until it is submitted |
| Session quizzes | The pre-quiz closes when the session starts and the post-quiz opens when it ends. Questions not asked before come first |
| Exam mode | Always on for a placement; a teacher can turn it on for a session's two quizzes until the pre-quiz is opened; a student can switch it on and off in practice |
| Strikes | One per switch of tab or window or exit from fullscreen, and one for leaving an exam and coming back. The 5th voids the attempt: nothing is graded, mastery does not change and the next placement ignores it. In practice it only closes the quiz |

Scored quizzes show the score, not the answers. A retake can be passed by learning the repeated questions; this
is accepted, as learning them teaches the material. Exam mode is a light deterrent, not proof: a second device
or screenshots get past it, and the strikes are what the browser reports. Stricter exams would need Safe Exam
Browser or a similar contracted tool.

### 3. Credits and learning hours

**Learning hours** are on-platform session hours **confirmed by both people**, grouped by
skill-tree topic. Nothing outside the app is tracked.

**Credits are currency**: earned by teaching, spent on learning. They are not a measure of skill
(that is the teaching score, module 5).

| Rule | MVP value (tunable) |
|---|---|
| Spend | 1 credit per learning hour with a student; a teacher account costs more ([Pricing](#pricing)) |
| Earn | `hours × multiplier` for every teaching hour |
| Multiplier | `clamp(0.75 + 0.5·(rating − 1)/4 + loop_bonus, 0.75, 1.5)` |
| Loop bonus | +0.25 if the teacher learned that topic on SkillCircle (learn → teach loop) |
| Starter credits | 3 on [college verification](#college-verification), so new students can book their first sessions |
| Earning cap | 10 credits per week |
| Same-pair limit | From the 4th session in 30 days between the same teacher and learner in the same direction, the multiplier is halved (whichever order they are confirmed in) |
| Credit-eligible sessions | Hours confirmed by both, with a pre- and post-quiz. A session with no pre-quiz by its start, or no post-quiz 48 h after its end, is paid anyway but not counted in the teaching score |
| No-show | The absent person loses 1 credit; the other is refunded |
| Exchange cycles | Credit-neutral: no credits move while nobody is more than 4 h ahead of what they have taught (section 4) |

Why these rules: every teaching hour is rewarded (not only learn-then-teach, or students who already
knew a skill earn nothing); ratings can raise credits only within a cap (friends trading 5-star
reviews can't farm); same-pair limits and quiz requirements block fake sessions.

**Who says what happened.** Both people report each session's outcome, and credits move only when the
two reports match. A disputed or unanswered session is resolved by an admin. Until a session is charged
or cancelled, its hours stay reserved out of the learner's balance.

**Expected hours per topic** scale with difficulty: `expected_hours = 4 + 16 × difficulty`
(Git ≈ 7 h, Deep Learning ≈ 17 h).

**Cutoff rules** separate two different situations:

| Situation | Signal | What happens |
|---|---|---|
| Mastered | Mastery ≥ 0.85 | Graduated: can't book learner sessions in the topic; prompted to teach it for credits |
| Stuck | Hours ≥ expected hours and mastery rose < 0.1 over the last 3 sessions | The app shows weak prerequisites, regenerates the study plan and suggests another teacher. New sessions unlock after the learner passes the weakest prerequisite's quiz (mastery ≥ 0.85); with no weak prerequisite, booking stays open. |
| Warned | A session after the expected hours that raised mastery by < 0.1, had no post-quiz 48 hours after it ended (or a voided one), or that the learner did not attend. Cancelled sessions and teacher no-shows don't count. A session starts from the mastery at booking or the best result of an earlier one, whichever is higher, so booking ahead earns nothing | The learner is told each time. The third blocks the topic: no more requests or bookings. The teacher sees the learner's quiz scores and can recommend blocking sooner; an admin decides. The learner can appeal with a help ticket. |

### 4. Matching (rule-based)

**Hard filters** — a candidate teacher must:
1. have mastered the skill (mastery ≥ 0.85),
2. have mastery at least 0.2 above the learner's,
3. share at least one language with the learner,
4. not be the learner, and the learner must not be graduated, stuck or blocked in that skill,
5. have passed the teaching test for it,
6. hold a teacher account, if the learner holds one: teachers learn only from teachers.

**Score** (0–100) from factors on a 0–1 scale. Learners are **beginners** in a topic while their
hours are under 30% of its expected hours; beginners get the highest-rated explainers first.

| Factor | How it's computed | Beginner weight | Continuing weight |
|---|---|---|---|
| Teaching score | `(gain + 1) / 2`, gain = teacher's average learning gain in this topic; 0.5 before 3 sessions | 30 | 15 |
| Level fit | `1 − |gap − 0.3| / 0.3`, clipped to 0–1, where gap = teacher − learner mastery | 20 | 30 |
| Reliability | Teacher's share of sessions attended (1 with none yet) | 15 | 15 |
| Availability overlap | Shared free slots ÷ learner's free slots | 15 | 15 |
| Goal fit | 1 if teacher mastery ≥ learner's target (level 3 / 4 / 5 = mastery 0.6 / 0.75 / 0.9), else 0 | 10 | 15 |
| Rating | `(average − 1) / 4` of the teacher's settled reviews; 0.5 before 3. Shown on the match from 3 | 10 | 10 |

The score is the weighted average of the factors. There is no language factor: a shared language is
already a hard filter. Gain runs from -1 to 1, so it is moved onto 0-1; an unscored teacher counts as
a gain of zero (not the 0.5 gain the teaching score reports for them, which would beat nearly everyone).

Level fit targets a teacher about one step ahead (0.3 mastery). This follows Vygotsky's *zone of
proximal development*: a near-peer a step ahead explains better than someone far beyond the learner.
The top 2 factors are shown as the "why this match" reasons; attendance and teaching score are only
offered as reasons once there is history, and teaching score only if learners improved.

**Match types:** one-way (paid with credits) and mutual (both teach; credit-neutral). Two accepted
requests running both ways form a **swap**: sessions booked while it lasts need no credits and move
none (no-show penalties still apply), and they still count for hours and teaching scores. Either person
can end it by cancelling a request. When a swap or cycle ends, its free sessions that haven't started are
cancelled and everyone affected is told, without a reason. Sessions already under way or over stay as they
were.

A swap session is free only while the learner stays at most **4 hours ahead**: hours received from that
teacher, minus hours the learner has taught in the cycles where that teacher teaches them (back to the
teacher in a two-person swap, to the third member in a three-person cycle). A session that would cross
the limit is paid with credits like any other. Booked sessions count as received, but only sessions both
confirmed count as taught. This limits the imbalance, it does not make time equal; stronger fairness
rules are left for later (v2 exchange clearing).

**Synthetic check** ([synthetic/evaluate_matching.py](synthetic/evaluate_matching.py), 572 searches in
weeks 11-12, seed 42), expected values under the generator's own booking and learning formulas
(`python synthetic/generate.py --seed 42`, then `python synthetic/evaluate_matching.py`):

| | Subject only | Rules | Without teaching score | Without rating |
|---|---|---|---|---|
| Searches with a teacher | 100% | 71% | 71% | 71% |
| Acceptance | 62% | 48% | 47% | 48% |
| Completion (of booked) | 72% | 75% | 75% | 75% |
| Learning gain per completed session | 0.120 | 0.172 | 0.164 | 0.167 |
| Total gain per 100 searches | 5.3 | 6.1 | 5.8 | 5.9 |

More gain and slightly better completion than subject-only matching, but lower acceptance, and the hard
filters leave 29% of searches with no teacher. The generator already assumes that mastery, free time and
language matter, so this checks the rules against that world, not a real one.

### 5. Teaching effectiveness

Learning gain per session = post-quiz score − pre-quiz score. A teacher's score in a topic is
the average gain over their sessions in it, shown once they have at least 3 sessions (0.5 before
that). It replaces star ratings as the main quality signal in matching.

**First synthetic result (not what we expected):** across teacher-topics with 3+ sessions, average
gain correlates 0.21 with true teaching quality, star ratings 0.40
([synthetic/evaluate_teaching.py](synthetic/evaluate_teaching.py), seed 42; 154 teacher-topics). Seeds 1 and 2 give
0.11 against 0.35 and 0.24 against 0.43, so the M6 target is **not met**. One session's gain from 3- and
5-question quizzes is mostly noise (mean 0.11, standard deviation 0.35), and the generator's ratings
are driven partly by the true gain. The score kept its planned weight: matching still gains more with
it than without (section 4).

### 6. Group exchange: 3-person cycles

Kidney-exchange style (Roth, Sönmez & Ünver 2004): build a directed graph with edge A→B when A passes
the hard filters for something B wants and the two share a free slot, weighted by the match score.
Selection runs as a batch (`flask --app backend form-cycles`, e.g. weekly) over everyone who is not
already in a cycle; members see proposals on the Matches page.

1. Find all 2-cycles (mutual matches) and 3-cycles.
2. **Greedy selection**: sort cycles by total score, take a cycle if none of its members is already taken.
3. **Acceptance**: every member must accept within 48 hours, or the cycle dissolves. A declined,
   expired or ended cycle is not proposed again.
4. **Scheduling**: each pair schedules separately (A→B, B→C, C→A). The three never need a common slot,
   only each teaching pair does.
5. **Dropout**: if one member drops out, the cycle dissolves, its upcoming free sessions are cancelled,
   and the others are told and fall back to one-way matches paid with credits.

**Known MVP issues**, fixed by ILP in v2: greedy can lock in one high-scoring cycle that blocks two
cycles worth more together; selection ignores fairness (who has waited longest, credit balance);
a student who appears in many cycles is decided by order, not optimally; and ranking by **total** score
favours three-person cycles over two-person swaps. A cycle has no end of its own, so its members are
only matched again after someone leaves.

**Synthetic check** ([synthetic/evaluate_exchange.py](synthetic/evaluate_exchange.py), one selection at
week 11 over 600 students; `python synthetic/evaluate_exchange.py` after generating with that `--seed`):

| Seed | 42 | 1 | 2 |
|---|---|---|---|
| Cycles chosen (2-person / 3-person) | 2 / 59 | 2 / 65 | 3 / 63 |
| Students who could be in a cycle | 330 | 326 | 325 |
| of them left out | 149 | 127 | 130 |
| Chosen cycles that block two better ones | 28 of 61 | 33 of 67 | 34 of 66 |

### 7. AI tools

- **Quiz generator** (module 2) fills the reviewed question bank and gives learners practice quizzes.
- **Study plan generator**: the learner enters a goal skill, available hours per week and a target
  date. The plan walks the skill tree from the learner's current mastery to the goal, puts the
  prerequisites in order, estimates hours from the expected-hours rule, and **names a recommended peer
  for each step** from the matching module. The LLM writes the practice activities and revision
  suggestions. Learners can edit the plan. A plain chatbot can't do this because it doesn't know the
  platform's peers or the learner's mastery.

  | Plan rule | MVP value |
  |---|---|
  | Steps | Every unmastered skill up to the goal, prerequisites first (one plan per goal skill) |
  | Hours per step | `expected_hours × (1 − mastery / 0.85)`, rounded up to a half hour |
  | Finish-by date | Today + (hours up to and including the step ÷ hours per week) weeks |
  | Unrealistic target date | The last step would finish after it; the plan shows the hours per week needed |
  | Recommended peer | Best current match for the step's skill; none once the step is mastered |
  | Stuck on a step (section 3) | Dates are worked out again, that step and its weak prerequisites get new text, and the peer is the best match the learner has not learned it from |

  The plan is rebuilt the next time it is opened after the learner gets stuck; "Regenerate" rebuilds it at
  any time. **Text the learner has edited is never replaced**; clearing a step's text hands it back to the
  LLM. With no model available the plan is still built, with empty activity and revision text. The LLM is
  sent skill names, planned hours and whether the learner is stuck, nothing that identifies them.

### 8. Sessions, reviews and notifications

| Rule | MVP value |
|---|---|
| Who can be booked | A teacher who accepted the learner's request, or who teaches them in an active cycle. The learner books |
| When | Any time both marked as free, in every hour the session runs into. The screen offers the next two weeks in half-hour steps and only the lengths that fit |
| Time zone | One campus: free slots are India time (IST), whatever zone a booking is sent from |
| Clashes | Neither person may already have a session in those hours |
| How | Online (meeting link optional) or in person (place required). Sessions that run into 20:00–06:00 are online only; in-person ones booked before this rule stay |
| Cancelling | Either person, before it starts; reserved credits are freed. Cancelling an accepted request also cancels that learner's upcoming sessions with that teacher in that skill. Late cancellations do not affect reliability |
| Review | With "it took place" the learner gives a 1–5 rating and an optional comment. It sets the multiplier in section 3, so it travels with the confirmation (the API treats no rating as 3). The teacher sees it once the credits settle |
| Notifications | In the app only: requests and their answers, cycle invitations, bookings, cancellations, ended swaps and cycles, "now confirm", a reminder within 24 hours of a session and one to confirm a finished session. There is no email and no scheduler: reminders are written when notifications are next read |

A session nobody confirms keeps the learner's credits reserved until an admin settles or cancels it from
the admin page. The same happens if a no-show penalty has eaten into the reserved credits, so the learner
can no longer pay.

## v2 release

| Upgrade | What changes | Fixes |
|---|---|---|
| **ILP exchange clearing** | One binary variable per cycle (length ≤ 3); maximise total score + fairness bonus (wait time, give/get balance); each student in ≤ 1 cycle per week; solved with PuLP | Greedy blocking, unfair selection |
| **Fitted BKT** | `pyBKT` fits prior/learn/guess/slip per skill; checked on ASSISTments; DKT as an optional offline comparison | Hand-set parameters |
| **Teaching score shrinkage** | Average gain pulled toward the overall mean for teachers with few sessions | Noisy scores from 3–5 question quizzes |
| **Credit multiplier with learning gain** | `0.5 + 0.25·rating/5 + 0.25·gain + loop_bonus`, same cap | Rating-only multiplier |
| **LLM prerequisite extraction** | New skills get prerequisites as JSON, cached; embedding dedup ("JS" = "JavaScript") | Hand-maintained skill tree |
| **Adaptive study plan** | Re-plans when mastery or stuck status changes | Static plan |

## Trust and safety

- **Sign-up:** email (any valid address for now; limit domains with `ALLOWED_EMAIL_SUFFIXES`; a
  verification email is still to do), with data-use consent.
- **Teacher accounts:** teachers have their own sign-up and login pages and give a qualification and,
  optionally, an institution. **Neither is verified** (there is no ID check yet), so the app labels them "not
  verified". A teacher passes the same quiz and teaching test as anyone before teaching a skill. An email holds
  one account, student or teacher. Students who pass the teaching test can still teach.
- **Staying logged in:** a login survives closing the tab or browser, and ends after 30 minutes with no
  activity or on logout.
- **Help tickets:** under Help, a user can open a ticket about anything: a session, another person, a site bug
  or a question. The category sets the priority: safety is urgent; lost credits or money, a session problem and a
  lost teacher are high; account and appeal tickets are medium; bugs and questions are low. A ticket about a
  person (anyone they can come across) or a session can also be raised from the session or after its post-quiz.
  Admins are notified, see the most urgent first (target: 2 days), can change the priority, and must write a
  reply to resolve it. The person named is not told. On a ticket about a session the admin can also block that
  learner's topic, clear its warnings, or refund it: the learner gets the credits back and the teacher loses
  what they earned. A database from before this, or from before the credit shop, needs
  `python tools/convert_tickets.py` once, with the app stopped. It also deletes prices saved in rupees.
- **Ratings:** the learner rates a completed session when confirming it, which the post-quiz screen offers too.
  The teacher is told once the session's credits settle.
- **Block:** works both ways and holds on every way of pairing two people: matching, requests, cycles,
  booking and study plan peers. It cancels their open requests and upcoming sessions, dissolves cycles they
  share (with their upcoming free sessions, a third member's too), stops notifications between them and hides review comments from the person the block is against.
  Lifting it does not bring back what ended.
- **No-show penalties** (section 3).
- **Rate limits** ([backend/limits.py](backend/limits.py)), answered with "try again later":

  | Action | Limit |
  |---|---|
  | Failed logins | 5 per 15 minutes, per email and IP address together |
  | Sign-ups | 20 per hour per IP address |
  | Study plan create or regenerate | 5 per hour and 20 per day per student |
  | AI study plan calls, whole site | 200 per day; past it, plans are built without new AI text |

  Counts are kept in memory, so they reset on restart. Behind a reverse proxy the server must be told the
  visitor's address, or every client shares the proxy's ([CONTRIBUTING.md](CONTRIBUTING.md#deploying)).
- **Privacy:** quiz answers, mastery, progress, credits and study plans are only ever returned to their
  owner, except that a session's teacher sees the learner's pre- and post-quiz scores for it. A teacher account's
  qualification and institution are shown to people matched with it or in a request with it. Sessions, with their
  place and review, go to the two people in them and to admins. Other students
  see a name, a match score with its reasons, and shared free times. The score and reasons are worked out
  from mastery, so they hint at it; the underlying values stay on the server.
- **AI model:** quiz questions and study plan text come from a model on this machine (Ollama). If it fails,
  Groq is used, then Gemini. An admin can put Gemini first instead. Both are global services, so then skill
  names, goal names and study figures leave the machine. Each call sends only what the request needs, never
  names, mobile numbers, emails, ID numbers or text typed by users, and a name that is not in the skill
  catalogue stops the call.
- **Admin page:** help tickets, unsettled sessions, users, skills, question review and which AI model to ask first. There is no way to suspend
  an account yet.

## Data strategy: synthetic campus

[synthetic/generate.py](synthetic/generate.py) simulates a semester with a **known hidden truth**
(ability, teaching quality, reliability, likeability, over-claiming), noisy self-reports, BKT-style
quizzes, searches with position bias, bookings, no-shows and learning gain. `out/observed/` is
what the app could log (train on it); `out/truth/` is hidden (evaluate on it).

It proves the pipeline works and that models recover the truth. It can't prove real-world accuracy,
so v2 compares against ASSISTments and a small pilot. BKT-vs-DKT comparisons are done on
ASSISTments only, because the generator emits quizzes the way BKT assumes.

```powershell
python synthetic/generate.py --students 600 --weeks 12 --seed 42
python synthetic/replay_credits.py
```

Every column and assumption is documented in [synthetic/DATA_CARD.md](synthetic/DATA_CARD.md).
The replay settles every session with the MVP credit rules ([core/credits.py](core/credits.py)) and
reports the economy's health.

| Credit economy, 3 starter credits (600 students, 12 weeks) | Seed 42 | Seed 1 | Seed 2 |
|---|---|---|---|
| Sessions blocked for lack of credits | 22.4% | 19.5% | 19.6% |
| Earned / spent per week | 114 / 108 | 100 / 97 | 106 / 98 |
| Balance mean / median | 2.05 / 0.75 | 1.86 / 0.62 | 2.21 / 1.00 |
| Students at 0 or below | 33.0% | 33.8% | 27.7% |
| Gini of balances | 0.75 | 0.73 | 0.69 |

For another seed, give every script the same folder: `generate.py --seed 1 --out synthetic/out/seed1`, then
`replay_credits.py --out synthetic/out/seed1`. With 6 starter credits, 3-4% of sessions would be blocked
([DATA_CARD.md](synthetic/DATA_CARD.md)). M5 was built with 3; the value is still to be decided before the pilot.

## Evaluation

| Area | MVP | v2 |
|---|---|---|
| Functional | Registration, profiles, one-way / mutual matching, 3-cycle found, ranking follows the rules, booking, quiz results stored per user and skill, credit ledger balances | Same |
| Matching | Rule-based score vs subject-only matching on synthetic data: acceptance and completion rate, learning gain | Same |
| Assessment | Mastery correlation with synthetic truth | Fitted BKT vs fixed: next-answer AUC on ASSISTments |
| Exchange | Students matched per week by greedy | ILP vs greedy: matches, total score, fairness, runtime |
| Teaching score | Correlation with true teaching quality vs star ratings | Same with shrinkage |
| Credit economy | Balance distribution (Gini), earn vs spend per week, share of students stuck at 0 | Same with fairness term |

Results are reported only after actual testing. The functional row is covered by `python -m pytest`
([backend/test_flows.py](backend/test_flows.py), [backend/test_ledger.py](backend/test_ledger.py)); the
matching, exchange, teaching score and credit economy results are in sections 4-6 and "Data strategy".
The assessment row (mastery against synthetic truth) has not been measured, and the classmate pilot has not
been run ([DEMO.md](DEMO.md) has its checklist).

**Where the MVP differs from the detailed project report:** there is no tutor marketplace or tutor search
(see "Future scope"); profiles have no preferred language; subject and language are hard filters rather than
40% and 15% of the match score, which also weighs teaching score and reliability; and learners' practice
quizzes come from the reviewed bank, 5 at a time, without choosing difficulty or number.

## Limitations

- Mastery comes from short quizzes, so it is an estimate.
- Skills like guitar or public speaking are hard to quiz; they rely on reviews more.
- A small campus means few teachers for niche skills; launch with a few popular domains.
- LLM-generated questions and plans can contain errors; questions are reviewed before use.
- Credit values and thresholds are starting points to tune in the pilot.

## Future scope (needs scale)

- **GNN retrieval** (GraphSAGE, LightGCN baseline): only useful with many campuses or thousands of
  teachers per skill and a centralised system with GPU compute. On one campus, scoring every
  candidate directly is faster and at least as accurate.
- **Tutor marketplace**: paid, tiered tutors only make sense at scale, with integrated payments
  and qualification checks; it would also pull learners away from peers on a single campus.
- **Session intelligence**: Whisper transcription, topic segmentation, misconception detection.
- **RAG doubt assistant** over a learner's past session notes, handing off to a peer when unsure.

## Repository layout

```
README.md            this plan
CONTRIBUTING.md      setup, layout, coding conventions
DEMO.md              MVP demo script and pilot checklist
TASKS.md             ordered task list (MVP, then v2)
kg.json              knowledge graph of modules, techniques and decisions
index.json           comments and docstrings mapped to files (generated)
requirements.txt     Python dependencies
core/
  credits.py         credit rules (pure logic, shared by the app and the replay)
  skill_tree.py      prerequisite DAG, readiness, missing prerequisites, learning path
  bkt.py             Bayesian Knowledge Tracing and the prerequisite cap
  teaching.py        learning gain and teacher score
  matching.py        hard filters, match factors, score and reasons
  exchange.py        2- and 3-person cycles, greedy selection
  plan.py            study plan hours, dates and the target-date check
  test_*.py          hand-worked tests
backend/
  __init__.py        Flask app, config, CLI (seed-skills, import-questions, seed-demo, form-cycles, promote-admin), serves the built frontend
  models.py          database schema
  auth.py            sign-up, login, roles
  limits.py          rate limits on logins, sign-ups and study plans
  ledger.py          stored credit ledger, settles sessions with core/credits.py
  matching.py        ranked teachers and match requests
  exchange.py        exchange cycles: proposals, acceptance, dropout
  sessions.py        booking, confirmation, reviews, credits and progress endpoints
  shop.py            buying credits (test mode) and teachers' cash-outs
  groups.py          group sessions and their seats
  notifications.py   in-app notifications and reminders
  safety.py          help tickets, refunds and blocks; the admin's tickets and users
  api.py             profile, skills, skill tree
  quizzes.py         question review and placement / pre / post / practice quizzes
  plans.py           study plans: building, editing, regeneration when stuck
  generator.py       the LLM calls (Ollama, Groq, Gemini): quiz questions and study plan text
  demo.py            demo accounts for DEMO.md (seed-demo)
  test_*.py          API tests
frontend/
  src/               React app: login / sign-up, profile, skill tree, matches, study plan, quizzes, sessions,
                     notifications, admin and question review; English / Hindi / Tamil
tools/
  build_index.py     regenerates index.json
  convert_slots.py   backs up and converts a database from three daily slots to hourly ones
  convert_tickets.py backs up and converts a database for help tickets, refunds and the credit shop
synthetic/
  skills.json        seed skill graph (prerequisite DAG)
  generate.py        synthetic campus generator
  replay_credits.py  settles generated sessions with core/credits.py
  evaluate_*.py      teaching score, matching and cycle selection measured on synthetic data
  DATA_CARD.md       every column and assumption
  out/               generated data (git-ignored)
```

## References

- Roth, Sönmez, Ünver. *Kidney Exchange.* Quarterly Journal of Economics, 2004.
- Abraham, Blum, Sandholm. *Clearing Algorithms for Barter Exchange Markets.* ACM EC, 2007.
- Corbett, Anderson. *Knowledge Tracing.* User Modeling and User-Adapted Interaction, 1994.
- Piech et al. *Deep Knowledge Tracing.* NeurIPS, 2015.
- Vygotsky. *Mind in Society* (zone of proximal development), 1978.
- Hamilton, Ying, Leskovec. *GraphSAGE.* NeurIPS, 2017 (future scope).
- He et al. *LightGCN.* SIGIR, 2020 (future scope).
