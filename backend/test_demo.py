"""The demo data supports what DEMO.md says will happen, in that order."""
import re

from backend.test_api import app  # noqa: F401  (app is a fixture)
from backend.test_flows import take
from backend.test_sessions import confirm, money


def test_the_demo_script_works_on_an_empty_database(app):
    run = app.test_cli_runner().invoke
    result = run(args=["seed-demo"])
    assert result.exit_code == 0, result.output
    password = re.search(r"Password for all: (\S+)", result.output).group(1)
    assert run(args=["seed-demo"]).exit_code == 1                      # never on a database in use

    people = {}
    for name in ("asha", "ben", "chitra", "dev", "esha", "admin"):
        client = people[name] = app.test_client()
        r = client.post("/api/auth/login", json=dict(email=f"{name}@college.ac.in", password=password))
        assert r.status_code == 200, r.json
    asha, ben, chitra = people["asha"], people["ben"], people["chitra"]

    # ben is ranked above chitra, and requests both ways make a swap
    [goal] = asha.get("/api/matches").json
    assert [t["name"] for t in goal["teachers"]] == ["Ben (demo)", "Chitra (demo)"]
    for learner, teacher, skill in ((asha, ben, "pandas"), (ben, asha, "sql")):
        teacher_id = teacher.get("/api/auth/me").json["id"]
        rid = learner.post("/api/match-requests", json=dict(teacher_id=teacher_id, skill=skill)).json["id"]
        swap = teacher.post(f"/api/match-requests/{rid}/accept").json["swap"]
    assert swap == "active"

    # the running session: both join and end it, post-quiz, both confirm, credits move
    [waiting] = asha.get("/api/sessions").json
    for action in ("join", "end"):
        for client in (asha, chitra):
            assert client.post(f"/api/sessions/{waiting['id']}/{action}").status_code == 200
    take(app, asha, "post", session_id=waiting["id"])
    confirm(asha, waiting["id"], rating=5)
    assert confirm(chitra, waiting["id"]).json["result"] == "settled"
    assert money(asha) == 2.0 and money(chitra) == 4.25

    assert "1 cycles proposed" in run(args=["form-cycles"]).output     # chitra, dev and esha
    assert all(len(people[n].get("/api/cycles").json[0]["steps"]) == 3 for n in ("chitra", "dev", "esha"))
    assert people["admin"].get("/api/admin/sessions").status_code == 200
