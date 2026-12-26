# Contributing to SkillCircle

## Setup

**Python 3.10+**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Node 20+** for the React frontend. Check with `node --version`, then run `npm install` in `frontend/`.

**Database**: MySQL 8.4 in Docker. Start Docker Desktop, then:

```powershell
docker compose up -d --wait
```

Tables are created and skills seeded on first run. Data lives in a Docker volume and survives restarts.
Without Docker, install MySQL yourself and set `DATABASE_URL`
(`mysql+pymysql://user:password@host:3306/name`).

`python -m pytest` needs no database (SQLite in memory). Two tests of simultaneous requests are skipped
there: they need MySQL's row locks. To run the API tests on MySQL too, create a database whose name ends in
`_test` (it is wiped), then:

```powershell
docker exec skillcircle-mysql mysql -uroot -pskillcircle-root -e "CREATE DATABASE skillcircle_test; GRANT ALL ON skillcircle_test.* TO 'skillcircle'@'%'"
```
```powershell
$env:TEST_DATABASE_URL = "mysql+pymysql://skillcircle:skillcircle@127.0.0.1:3306/skillcircle_test"; python -m pytest
```

## Layout

```
core/        pure rule logic (credits, skill tree, BKT, teaching score, matching, cycles, study plans): no Flask, no database
backend/     Flask API and database schema; calls core/ instead of re-implementing rules
frontend/    React app (Vite)
synthetic/   synthetic campus generator and replays of the core rules over its data
tools/       repo utilities (index.json builder)
```

## Running

```powershell
flask --app backend run --debug          # API on :5000
```
```powershell
cd frontend; npm run dev                 # UI on :5173, forwards /api to :5000
```

Useful commands:

```powershell
flask --app backend form-cycles          # propose exchange cycles (M8)
flask --app backend seed-skills          # reload synthetic/skills.json after editing it
flask --app backend import-questions     # load synthetic/questions.json as pending questions
flask --app backend import-questions --approve   # testing only: skip the review
flask --app backend promote-admin you@college.ac.in   # adds the Admin page to that account
flask --app backend seed-demo            # demo accounts, on an empty throwaway database (DEMO.md)
```

Environment variables: `SECRET_KEY` (set it outside development, or logins reset on restart),
`DATABASE_URL`, `ALLOWED_EMAIL_SUFFIXES` (default empty: any domain; e.g. `.ac.in,.edu.in,.edu`).

The quiz generator and the study plan's activity text call Claude, so the server needs credentials:
`ant auth login` or set `ANTHROPIC_API_KEY`
([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)). Everything else works
without them, study plans included (their text is left empty). Tests must never call the API: pass a fake
client or replace the generator function, as `backend/test_plans.py` does.

## Conventions

1. **Docstrings.** Every module and every public function has one: what it does and, for a rule,
   where the number comes from (README section). `tools/build_index.py` collects them into
   `index.json`, so missing docstrings make the index useless.
2. **Comments explain why, not what.**
3. **Constants at the top of the module**, in capitals, named after the README rule
   (e.g. `WEEKLY_EARN_CAP = 10`). Never bury a tunable number inside a function.
4. **Tests sit next to the code** as `test_<module>.py` and use plain `assert`.
   Rules are tested with **hand-worked numbers** written in the test, so anyone can check the
   arithmetic on paper.
5. **Rule logic stays pure**: functions take values and return values. Database and HTTP code
   live in the app layer.
6. **Pairing two people?** Go through `fits()` (matching) or `agreed()` (booking), which apply blocks.
   Anything sent from one user to another goes through `notify()`, which does too.
7. **Formatting**: 4-space indents, lines under ~110 characters, `snake_case` for Python.
8. **Commits**: [Conventional Commits](https://www.conventionalcommits.org/)
   (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `refactor:`), one logical change per commit.

## Before you push

```powershell
python -m pytest
python tools/build_index.py
cd frontend; npm run build
```
