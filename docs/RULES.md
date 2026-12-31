# SkillCircle rules

The detail behind the [README](../README.md): every rule and tunable number. Docstrings cite these section
names. The values live as constants in `core/` and `backend/`; if the two disagree, the code is right and
this page needs fixing.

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

- **Buy:** 1 credit costs ₹30. **No payment is built.** With `SHOP_TEST_MODE=1` a demo payment
  page with fixed sample details adds credits free of charge; without it, buying is off and the page changes nothing.
  Packs of 1, 3, 10 and 30 credits; all but the single credit are shown at 10% off. Only teacher accounts see cash-out, with the same
  demo page while they have nothing to cash out. Never pay real money for a cash-out from a test-mode site.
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
takes a seat without sending a match request, but only with a teacher who shares a language with them. Each seat is an ordinary session, so quizzes, confirming, refunds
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

## Profiles and skill tree

A profile holds education level, languages (Hindi, English and Tamil for now; the site can be shown in
any of the ones selected), availability (free times for each day, in half-hour steps), skills to teach and skills to
learn with a target level.

The user picks a day and adds any number of free times, each set with a From and a To slider in half-hour
steps and at least 1 hour long (9:30 AM to 10:30 AM, say). Overlapping times are joined when saved. A day runs
from 04:00 to 04:00: the hours 00:00–04:00 belong to the day before, so Monday night ends on Tuesday morning,
and the screen says so. A session can be booked only if every half hour it runs into is free for both people.

Skills form a **prerequisite DAG** (e.g. Machine Learning ← Pandas, Statistics, Linear Algebra).
**Readiness** for a skill = the learner's lowest mastery among its prerequisites. A learner who is
not ready is shown which prerequisites to learn first.

## Assessment: question bank and mastery

- **Quiz generator (AI):** an LLM generates questions per skill and difficulty, with options, answer
  and explanation. A reviewer approves them into the **question bank**. Outside the math skills,
  questions are conceptual, not numerical. Quizzes used for scoring come only from the reviewed bank,
  so before and after quizzes are comparable.
- **Placement quiz** when a student adds a skill (to teach or to learn).
- **Pre- and post-session quiz** (3 and 5 questions) for every session.
- **Mastery** is the estimated share of the skill the student knows. A quiz score is first corrected for guesses
  (0.2) and slips (0.1): `known = (score − 0.2) / 0.7`, clipped to 0–1. It is then averaged with what was known
  before, weighted by questions: `(old × weight + known × questions) / (weight + questions)`. A placement starts
  from a prior of 0.3 that counts as 1 question; a pre- or post-quiz moves the stored estimate, which counts as 5.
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
([synthetic/subtopics.json](../synthetic/subtopics.json)). The learner ticks the ones they know and takes one
test: depth + 1 questions for each. It counts as a placement (exam mode, the same 3 tries), and mastery can't
pass the share of the skill's depth that was tested. Questions get their subtopic from a `subtopic` field in
the imported file.

**Quiz rules.** A placement quiz starts from the 0.3 prior and replaces the estimate. 9 of 10 right is
enough for mastery; 5, 6, 7 and 8 give 42%, 55%, 68% and 81%. Every quiz shows its questions and their options in
a new order.

| Rule | How it works |
|---|---|
| Placement length | 10 questions. 5 for Spanish, Japanese, guitar, music theory, public speaking, Figma, UI/UX and Photoshop. 20 for Machine Learning, Deep Learning, NLP and Computer Vision (4 or more skills underneath), 8 of them hard. A long quiz opens once 10 questions are approved |
| Retake | 3 placements per skill in any 7 days, voided ones included. After a score of half or less, the next placement repeats the questions missed and fills up with others, new ones first. Above half, it is a fresh draw |
| Practice | Always the same 5 questions of a skill (its first 5 approved). Not scored; shows answers and explanations. Placement and session quizzes avoid them while the bank has enough others; if an open quiz uses any, practice waits until it is submitted |
| Session quizzes | The pre-quiz closes when the session starts. The post-quiz takes the last minutes of the session on a timer ([Joining and ending](#joining-and-ending)). Questions not asked before come first |
| Exam mode | Always on for a placement; a teacher can turn it on for a session's two quizzes until the pre-quiz is opened; a student can switch it on and off in practice |
| Strikes | One per switch of tab or window or exit from fullscreen, and one for leaving an exam and coming back. The 5th voids the attempt: nothing is graded, mastery does not change and the next placement ignores it. In practice it only closes the quiz |

Scored quizzes show the score, not the answers. A retake can be passed by learning the repeated questions; this
is accepted, as learning them teaches the material. Exam mode is a light deterrent, not proof: a second device
or screenshots get past it, and the strikes are what the browser reports. Stricter exams would need Safe Exam
Browser or a similar contracted tool.

## Credits and learning hours

**Learning hours** are on-platform session hours **confirmed by both people**, grouped by
skill-tree topic. Nothing outside the app is tracked.

**Credits are currency**: earned by teaching, spent on learning. They are not a measure of skill
(that is the teaching score, [Teaching effectiveness](#teaching-effectiveness)).

| Rule | MVP value (tunable) |
|---|---|
| Spend | 1 credit per learning hour with a student; a teacher account costs more ([Pricing](#pricing)) |
| Earn | `hours × multiplier` for every teaching hour |
| Multiplier | `clamp(0.75 + 0.5·(rating − 1)/4 + loop_bonus, 0.75, 1.5)` |
| Loop bonus | +0.25 if the teacher learned that topic on SkillCircle (learn → teach loop) |
| Starter credits | 3 on [college verification](#college-verification), so new students can book their first sessions |
| Earning cap | 10 credits per week |
| Same-pair limit | From the 4th session in 30 days between the same teacher and learner in the same direction, the multiplier is halved (whichever order they are confirmed in) |
| Credit-eligible sessions | Hours confirmed by both, with a pre- and post-quiz. A session with no pre-quiz by its start, or no post-quiz by the time its timer runs out, is paid anyway but not counted in the teaching score |
| Storage | Whole numbers of 1/32 credit, the smallest step these rules can produce, so sums are exact |
| No-show | The absent person loses 1 credit; the other is refunded |
| Exchange cycles | Credit-neutral: no credits move while nobody is more than 4 h ahead of what they have taught ([Matching (rule-based)](#matching-rule-based)) |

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
| Warned | A session after the expected hours that raised mastery by < 0.1, had no post-quiz when its time ran out (or a voided one), or that the learner did not attend. Cancelled sessions and teacher no-shows don't count. A session starts from the mastery at booking or the best result of an earlier one, whichever is higher, so booking ahead earns nothing | The learner is told each time. The third blocks the topic: no more requests or bookings. The teacher sees the learner's quiz scores and can recommend blocking sooner; an admin decides. The learner can appeal with a help ticket. |

## Matching (rule-based)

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
| Teaching score | `(gain + 1) / 2`, gain = teacher's average learning gain in this topic; 0.5 before 3 sessions | 10 | 10 |
| Level fit | 1 at a gap of 0.3, falling evenly to 0 at a gap of 0 or 1, where gap = teacher − learner mastery | 20 | 30 |
| Reliability | Teacher's share of sessions attended (1 with none yet) | 15 | 15 |
| Availability overlap | Shared free slots ÷ learner's free slots | 15 | 15 |
| Goal fit | 1 if teacher mastery ≥ learner's target (level 3 / 4 / 5 = mastery 0.6 / 0.75 / 0.9), else 0 | 10 | 15 |
| Rating | `(average − 1) / 4` of the teacher's settled reviews; 0.5 before 3. Shown on the match from 3 | 30 | 15 |

The score is the weighted average of the factors. There is no language factor: a shared language is
already a hard filter. Gain runs from -1 to 1, so it is moved onto 0-1; an unscored teacher counts as
a gain of zero (not the 0.5 gain the teaching score reports for them, which would beat nearly everyone).

Level fit targets a teacher about one step ahead (0.3 mastery). This follows Vygotsky's *zone of
proximal development*: a near-peer a step ahead explains better than someone far beyond the learner. It falls off slowly because every
teacher has 0.85 or more: when it reached 0 at a gap of 0.6, 97% of synthetic beginner pairs scored 0.
Ratings weigh more than the teaching score because they find good teachers better ([Teaching effectiveness](#teaching-effectiveness)).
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
rules are [future scope](../README.md#future-scope).

## Teaching effectiveness

Learning gain per session = post-quiz score − pre-quiz score. A teacher's score in a topic is
the average gain over their sessions in it, shown once they have at least 3 sessions (0.5 before
that). In matching it is a minor signal next to star ratings, which are the stronger signal on
synthetic data ([results](../README.md#results-so-far)), so ratings
weigh 30 against 10 for beginners. Ratings are easier for friends to inflate, so a pilot should check this again.

## Group exchange: 3-person cycles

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

**Known MVP issues** (ILP clearing is [future scope](../README.md#future-scope)): greedy can lock in one high-scoring cycle that blocks two
cycles worth more together; selection ignores fairness (who has waited longest, credit balance);
a student who appears in many cycles is decided by order, not optimally; and ranking by **total** score
favours three-person cycles over two-person swaps. A cycle has no end of its own, so its members are
only matched again after someone leaves.

## AI tools

- **Quiz generator** ([Assessment](#assessment-question-bank-and-mastery)) fills the reviewed question bank and gives learners practice quizzes.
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
  | Stuck on a step ([Credits and learning hours](#credits-and-learning-hours)) | Dates are worked out again, that step and its weak prerequisites get new text, and the peer is the best match the learner has not learned it from |

  After the learner gets stuck, opening the plan shows the old one and then asks for a rebuild; "Regenerate" rebuilds it at
  any time. **Text the learner has edited is never replaced**; clearing a step's text hands it back to the
  LLM. With no model available the plan is still built, with empty activity and revision text. The LLM is
  sent skill names, planned hours and whether the learner is stuck, nothing that identifies them.

## Sessions, reviews and notifications

| Rule | MVP value |
|---|---|
| Who can be booked | A teacher who accepted the learner's request, or who teaches them in an active cycle. The learner books |
| When | Any time both marked as free, in every hour the session runs into. The screen offers the next two weeks in half-hour steps and only the lengths that fit |
| Time zone | One campus: free slots are India time (IST), whatever zone a booking is sent from |
| Clashes | Neither person may already have a session in those hours |
| How | Online (meeting link optional) or in person (place required). Either person can add or change the link or place until the session ends; in a group only the host can. Sessions that run into 20:00–06:00 are online only; in-person ones booked before this rule stay |
| Cancelling | Either person, before it starts; reserved credits are freed. Cancelling an accepted request also cancels that learner's upcoming sessions with that teacher in that skill. Late cancellations do not affect reliability |
| Review | With "it took place" the learner gives a 1–5 rating and an optional comment. It sets the multiplier in [Credits and learning hours](#credits-and-learning-hours), so it travels with the confirmation (the API treats no rating as 3). The teacher sees it once the credits settle |
| Notifications | In the app only: requests and their answers, cycle invitations, bookings, cancellations, ended swaps and cycles, "now confirm", a reminder within 24 hours of a session and one to confirm a finished session. None are emailed. Reminders are written within a minute of falling due (`backend/upkeep.py`) |

A session nobody confirms keeps the learner's credits reserved until an admin settles or cancels it from
the admin page. The same happens if a no-show penalty has eaten into the reserved credits, so the learner
can no longer pay.

## Joining and ending

| Rule | MVP value |
|---|---|
| Join | Each person can join from 30 minutes before the start until the session ends. An online session needs its meeting link first: Join asks for it, and opens it once it is there |
| Early start | A 1-to-1 session starts early once both have joined and the pre-quiz is done, if neither is in another session. The booked hours then run from that moment |
| One at a time | Only one session of a person runs at once; the 30 minutes before the next one don't count |
| Post-quiz time | The last 10 minutes of a 1-hour session, 5 more for each further hour (2 h: 15) and 5 fewer per hour less (30 min: 7.5). It comes out of the booked hours |
| Timer | Answers picked when the time runs out are sent as they are. With nothing sent, the post-quiz is missed |
| End early | Both press "End session". The post-quiz opens at once with the same timer; with no pre-quiz the session ends at once. The price stays that of the booked hours |
| End | The session ends when the post-quiz is submitted or its time is up. Only then can either person say what happened and the learner rate |
| Groups | Join works for every seat (the host joins all at once), but a group neither starts nor ends early |
| Open page | While a session can be joined, an open Sessions page asks the server every 15 seconds, so what the other person does shows without a reload. Buttons follow the server's clock, not the device's |

## Trust and safety

- **Sign-up:** any valid email address (limit domains with `ALLOWED_EMAIL_SUFFIXES`), with data-use consent. When
  `SMTP_HOST` is set, an 8-digit code is emailed (10 minutes, 5 tries) and the account can do nothing until it is
  entered. **Without a mail server there is no check.** Accounts from before the check carry on as they were.
- **Password reset:** the same kind of code, from "Forgot your password?" on the login pages. The answer never
  shows whether an address has an account, and a new password ends every login made with the old one. Without a
  mail server, `flask --app backend reset-code <email>` prints a code that works for a day.
- **Deleting an account** (Profile, with the password again) can't be undone. It removes the profile, email,
  password, free hours, skills, mastery, quizzes taken alone, study plans, notifications, blocks and the person's own
  help tickets. It cancels their requests, swaps, groups and upcoming sessions, and unspent credits are lost. Past
  sessions with their quiz results and star ratings, credit entries, cash-outs and tickets about other people stay
  under the name "Deleted user", as they belong to others' records; meeting places and review comments are blanked. A
  hash of the college proof stays, so coming back doesn't bring the starter credits twice. A waiting cash-out, or being
  the only admin, stops it.
- **Suspending an account** (Admin page, with a reason) logs the person out and shows them the reason when they try to
  log in. It cancels what they had open and leaves them out of matching. Lifting it does not bring back what ended.
  An admin can't be suspended.
- **Privacy page** at `/privacy`: what is stored, who sees it, and what deleting removes. Keep it in step with this
  section.
- **Teacher accounts:** teachers have their own sign-up and login pages and give a qualification and,
  optionally, an institution. **Neither is verified** ([college verification](#college-verification) proves membership
  only), so the app labels them "not verified". A teacher passes the same quiz and teaching test as anyone before teaching a skill. An email holds
  one account, student or teacher. Students who pass the teaching test can still teach.
- **Staying logged in:** a login survives closing the tab or browser, and ends after 30 minutes with no
  activity or on logout. A Sessions page left open counts as activity while a session can be joined. Answers
  picked in an open quiz are kept in the browser, so logging in again brings them back.
- **Showcase accounts:** names of the demo accounts (listed in `backend/safety.py`) are shown with "(demo)" to everyone else.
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
- **No-show penalties** ([Credits and learning hours](#credits-and-learning-hours)).
- **Rate limits** ([backend/limits.py](../backend/limits.py)), answered with "try again later":

  | Action | Limit |
  |---|---|
  | Failed logins | 5 per 15 minutes, per email and IP address together |
  | Sign-ups, and separately password resets asked for | 20 per hour per IP address |
  | Emailed codes | 3 per hour and 10 per day per address |
  | Study plan create or regenerate | 5 per hour and 20 per day per student |
  | AI study plan calls, whole site | 200 per day; past it, plans are built without new AI text |

  Counts are kept in memory, so they reset on restart. Behind a reverse proxy the server must be told the
  visitor's address, or every client shares the proxy's ([CONTRIBUTING.md](../CONTRIBUTING.md#deploying)).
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
- **Admin page:** help tickets, unsettled sessions, users, skills, question review and which AI model to ask first.
