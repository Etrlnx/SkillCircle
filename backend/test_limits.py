"""Rate limit tests: the windows themselves, then logins, sign-ups and study plans through the API."""
import pytest

from backend import limits, plans
from backend.limits import DAY, HOUR, Limiter
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_matching import person
from backend.test_plans import make, writer  # noqa: F401  (writer stands in for the LLM)


@pytest.fixture
def clock(monkeypatch):
    """A clock the test moves by hand: clock[0] is the time in seconds."""
    now = [1000.0]
    monkeypatch.setattr(limits, "monotonic", lambda: now[0])
    return now


def test_every_rule_must_have_room(clock):
    limiter, rules = Limiter(), ((2, 10), (3, 100))
    assert [limiter.take("a", rules) for _ in range(3)] == [True, True, False]  # 2 per 10 s
    assert limiter.take("b", rules)                                             # each key counts alone
    clock[0] += 10
    assert limiter.take("a", rules) and not limiter.take("a", rules)            # 3 per 100 s
    clock[0] += 90                                                              # the first two are 100 s old
    assert limiter.take("a", rules)
    limiter.give_back("b")
    assert "b" not in limiter.hits


def test_five_failed_logins_lock_that_email_from_that_address(app, clock):
    client = app.test_client()
    signup(client)

    def login(password, ip="10.0.0.1"):
        return client.post("/api/auth/login", json=dict(email="asha@college.ac.in", password=password),
                           environ_base={"REMOTE_ADDR": ip}).status_code

    assert [login("longenough") for _ in range(6)] == [200] * 6    # successes are not counted
    assert [login("wrong-pass") for _ in range(5)] == [401] * 5
    assert login("wrong-pass") == 429 and login("longenough") == 429
    assert login("longenough", ip="10.0.0.2") == 200
    clock[0] += 15 * 60
    assert login("longenough") == 200


def test_twenty_sign_ups_an_hour_from_one_address(app, clock):
    client = app.test_client()
    assert signup(client, password="short").status_code == 400     # refused input is not counted
    assert [signup(client, email=f"s{n}@x.ac.in").status_code for n in range(20)] == [201] * 20
    assert signup(client, email="late@x.ac.in").status_code == 429
    clock[0] += HOUR
    assert signup(client, email="late@x.ac.in").status_code == 201


def test_five_study_plans_an_hour_and_twenty_a_day(app, clock, writer):
    learner, _ = person(app, "lee")
    for _ in range(4):
        assert [make(learner).status_code < 300 for _ in range(5)] == [True] * 5
        assert make(learner).status_code == 429
        clock[0] += HOUR
    assert make(learner).status_code == 429                        # 20 used in the last 24 hours
    clock[0] += DAY
    assert make(learner).status_code == 200


def test_past_the_site_limit_plans_are_built_without_ai_text(app, monkeypatch, writer):
    monkeypatch.setattr(plans, "AI_PLAN_CALLS", ((1, DAY),))
    first, _ = person(app, "lee")
    second, _ = person(app, "oz")
    assert not make(first).json["ai_failed"]
    plan = make(second).json
    assert plan["ai_failed"] and plan["total_hours"] == 18 and len(writer) == 1
