# Contributing to SkillCircle

## Setup

**Python 3.10+**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Node 20+** (for the React frontend, set up in M2). Check with `node --version`.

**MySQL 8** (from M2 on). Not needed for the synthetic data or the rule logic in `core/`.

## Layout

```
core/        pure rule logic (credits, BKT, matching ...): no Flask, no database, easy to test
synthetic/   synthetic campus generator and replays of the core rules over its data
tools/       repo utilities (index.json builder)
```

App code (Flask in `backend/`, React in `frontend/`) arrives in M2. It calls `core/` instead of
re-implementing rules, so a rule is written and tested once.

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
6. **Formatting**: 4-space indents, lines under ~110 characters, `snake_case` for Python.
7. **Commits**: [Conventional Commits](https://www.conventionalcommits.org/)
   (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `refactor:`), one logical change per commit.

## Before you push

```powershell
python -m pytest
python tools/build_index.py
```
