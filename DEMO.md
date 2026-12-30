# SkillCircle — MVP demo script

About 10 minutes, from a fresh clone to every MVP feature. Needs Python 3.10+ and Node 24.15+ (or 22.22+).
The demo uses its own throwaway SQLite file, so it can't touch your real database.

## 1. Set up (once)

From the repository root:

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
cd frontend; npm install; npm run build; cd ..
```

## 2. Seed and start

```powershell
$env:DATABASE_URL = "sqlite:///demo.db"; flask --app backend seed-demo
```

It prints six `@college.ac.in` accounts and **one password for all of them** (copy it; it isn't shown again).
The demo accounts and the unreviewed starter questions are for this throwaway database only.

```powershell
flask --app backend run
```

Open http://localhost:5001 in two windows: a normal one and a private one, so two people can be logged in.
To start over, stop the server, delete `instance/demo.db*` and seed again. A demo database from before
one-hour slots needs the same, or `python tools/convert_slots.py instance/demo.db`.

## 3. The walk-through

| # | Who | Do this | What it shows |
|---|---|---|---|
| 1 | a new person | **Create an account** (tick consent). On **Profile** set a language and free times, then **Save profile**. On **Skill tree** pick Python Basics → **Placement quiz**, then **Teaching test** (answers are in `instance/questions.json`). On **Profile**, add it under skills to teach and save | Registration, profile, quizzes, "teaching needs mastery and a teaching test" |
| 2 | asha | **Matches**: under Pandas, Ben is ranked above Chitra, each with a score and reasons; Ben is marked mutual | Ranking and one-way matches |
| 3 | asha, then ben | Asha: **Send request** to Ben. Ben: **Accept** it, then **Send request** to Asha for SQL. Asha: **Accept** | Requests; two requests both ways make a swap |
| 4 | asha | **Sessions**: book Ben (marked "swap, no credits"), then **Cancel session** | Booking from shared free times |
| 5 | asha and chitra | **Sessions** (within 50 minutes of seeding): Asha: **Join session** asks for a meeting link; paste any `https://` address, **Save**, then both **Join session** and both **End session**. Asha: **Post-quiz** (10 minutes). Back on Sessions, "It took place", rate 5, **Confirm** | Joining, ending early, timed post-quiz, review. All 5 right still shows 15% mastery: Asha hasn't passed the prerequisite, Python Basics |
| 6 | chitra | **Sessions**: **Confirm** "It took place". "Credits you can spend" is now 4.25 for Chitra and 2 for Asha | Two-sided confirmation and the credit rules (3 − 1; 3 + 1 × 1.25) |
| 7 | terminal | In a second terminal (activate `.venv`): `$env:DATABASE_URL = "sqlite:///demo.db"; flask --app backend form-cycles` prints `1 cycles proposed` | Weekly cycle batch |
| 8 | chitra, dev, esha | **Matches** → Swaps: each **Accept**. Chitra teaches Esha Git, Esha teaches Dev Linear Algebra, Dev teaches Chitra Statistics | 3-person exchange |
| 9 | asha | **Study plan**: goal Machine Learning, 6 hours a week, a date some months away | Prerequisite-ordered plan with hours, dates and a peer per step. With no model available the activity text is empty and the page says so |
| 10 | asha, then admin | Asha: on **Matches**, **Report** Chitra, **Send report**. Admin: **Admin** → the ticket → write a reply, **Reply and resolve**. Asha reads it under **Profile** → My tickets | Trust and safety |

Also worth a click: **Admin** → **Pricing** (rates, teacher levels, the discount), **Teacher page** on the log in screen (a teacher account is matched only with teachers, and
students see it as "not verified"), the light/dark switch, **Notifications** (requests and cycle invitations) and the language
menu (tick Hindi or Tamil on the profile first).

## 4. Pilot with classmates (not done yet: needs real, consenting people)

- [ ] Decide the starter credits (README "Results so far": 3 blocks about a fifth of synthetic bookings, 6 blocks few).
- [ ] Have a person review the questions on the Review page; don't use `--approve`.
- [ ] Set `SECRET_KEY`, never `--debug`, and never the demo database.
      To put it online, follow [CONTRIBUTING.md](CONTRIBUTING.md#deploying).
- [ ] Set up a mail server (`SMTP_HOST`), or sign-ups aren't checked and passwords can't be reset by email.
- [ ] Point people to the Privacy page (`/privacy`): what is stored, who sees it, and deleting their account.
- [ ] Recruit a handful who can teach different things, with overlapping free times.
- [ ] Run `form-cycles` weekly; check the Admin page for reports and unsettled sessions.
- [ ] Back up the database, then record the report's measures: relevant recommendations, accepted requests,
      completed sessions, feedback, and pre/post-quiz change. Report only what was measured.
