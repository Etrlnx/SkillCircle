# Contributing to SkillCircle

## Setup

**Python 3.10+**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Node 24.15+** (or 22.22+) for the React frontend. Check with `node --version`, then run `npm install` in `frontend/`.

**Database**: nothing to install. SQLite is built into Python; the file is `instance/skillcircle.db`
(git-ignored), created and seeded with skills on first run. `python -m pytest` uses its own temporary files.

**Changing a table**: edit `backend/models.py` and append the SQL to `MIGRATIONS` in `backend/migrations.py`; a new
table needs no step. The app won't start on a database that is behind. Stop it and run this, which backs the file up
first (default `instance/skillcircle.db`):

```powershell
python tools/migrate.py
```

A database older than that needs these first, also with the app stopped; each saves a backup:
`python tools/convert_slots.py` (three daily slots to one-hour slots), then `python tools/convert_tickets.py`
(help tickets, refunds and the credit shop).

**After a change to the mastery formula**, `python tools/recalculate_mastery.py` replays every past quiz and lists
what would change. With the app stopped, `--apply` backs the database up and saves it.

## Layout

```
core/        pure rule logic (credits, skill tree, mastery, teaching score, matching, cycles, study plans): no Flask, no database
backend/     Flask API and database schema; calls core/ instead of re-implementing rules
frontend/    React app (Vite)
synthetic/   synthetic campus generator and replays of the core rules over its data
tools/       repo utilities (index.json builder, database migration and converters)
```

## Running

Both at once (PowerShell, from the repo root; Ctrl+C stops both):

```powershell
.\start
```

Or one terminal each:

```powershell
flask --app backend run --debug          # API on :5001 (.flaskenv)
```
```powershell
cd frontend; npm run dev                 # UI on :5173, forwards /api to :5001
```

The question bank holds the answers, so it is not in git: copy `instance/questions.json` from whoever
maintains it. Tests make up their own.

Useful commands:

```powershell
flask --app backend form-cycles          # propose exchange cycles (M8)
flask --app backend seed-skills          # reload synthetic/skills.json after editing it
flask --app backend import-questions     # load instance/questions.json as pending questions
flask --app backend import-questions --approve   # testing only: skip the review
flask --app backend promote-admin you@college.ac.in   # adds the Admin page to that account
flask --app backend reset-code you@college.ac.in      # a password reset code, when no email is set up
flask --app backend seed-demo            # demo accounts, on an empty throwaway database (DEMO.md)
```

Environment variables: `SECRET_KEY` (set it outside development, or logins reset on restart),
`DATABASE_URL`, `ALLOWED_EMAIL_SUFFIXES` (default empty: any domain; e.g. `.ac.in,.edu.in,.edu`),
`SESSION_COOKIE_SECURE` (`1` on a public server), and `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_USER`,
`SMTP_PASSWORD`, `SMTP_FROM` for the mail server. Setting `SMTP_HOST` turns on the email check at sign-up and
password resets by email.

The quiz generator and the study plan's activity text call a local model through
[Ollama](https://ollama.com), then Groq if that fails, then Gemini. Put the keys for the last two in a
`.env` file in the project root, which git ignores. Never commit a key.

```
GEMINI_API_KEY=your-key
GROQ_API_KEY=your-key
```

`flask` commands and `start.ps1` read that file; `waitress-serve` does not (see Deploying). A model without
a key is skipped. For Ollama, keep it running and fetch the model once with `ollama pull qwen3.5:9b` (the
name is `MODEL` in `backend/generator.py`). Everything else works without any of them, study plans included
(their text is left empty). Tests must never call an API: pass a fake client or replace the generator
function, as `backend/test_plans.py` does.

## Deploying

The whole app, frontend and API, runs on your own machine, and a Cloudflare Tunnel publishes it at
`skill.samanyu.dev`. Flask serves the built frontend and `/api` from the same address.
The machine must be on and awake, or the site is down.

1. In the tunnel, choose **Routes > Add route > Published application**: hostname `skill.samanyu.dev`,
   service `http://127.0.0.1:5000`. Turn on **Always Use HTTPS** for the domain in Cloudflare.
2. Build the frontend: `cd frontend; npm ci; npm run build; cd ..`
3. The site's data lives in `instance/skillcircle.db`, so back that file up. If it holds test or demo accounts,
   point `DATABASE_URL` at a new file, e.g. `sqlite:///live.db` (also in `instance/`).
4. Keep a long random `SECRET_KEY` in your user environment (run once, then open a new terminal):

```powershell
[Environment]::SetEnvironmentVariable("SECRET_KEY", (python -c "import secrets; print(secrets.token_hex(32))"), "User")
```

   To use Groq and Gemini on the site, set `GROQ_API_KEY` and `GEMINI_API_KEY` the same way, since
   `waitress-serve` does not read `.env`. The same goes for the `SMTP_` variables, without which sign-ups aren't
   checked and nobody can reset a password by themselves.

5. Start the server with `.\serve`. Never expose `flask run`, and never use `--debug`: its debugger runs any
   code a visitor types. Development uses port 5001, so it can't end up behind the tunnel.

```powershell
.\serve
```

The two `--trusted-proxy` options in `serve.ps1` make the rate limits see each visitor's address instead of
the tunnel's.
Run one server process: the limits are counted in memory, and its background thread (`backend/upkeep.py`) writes
reminders and settles overdue sessions. A `GET` must never write to the database: put such work there.

## Conventions

1. **Docstrings.** Every module and every public function has one: what it does and, for a rule,
   where the number comes from (docs/RULES.md section). `tools/build_index.py` collects them into
   `index.json`, so missing docstrings make the index useless.
2. **Comments explain why, not what.**
3. **Constants at the top of the module**, in capitals, named after the rule in docs/RULES.md
   (e.g. `WEEKLY_EARN_CAP = 10`). Never bury a tunable number inside a function.
4. **Tests sit next to the code** as `test_<module>.py` and use plain `assert` (frontend: `*.test.jsx`, Vitest).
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
cd frontend; npm test; npm run build
```

GitHub runs the same tests and build on every push (`.github/workflows/test.yml`).
