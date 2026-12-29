"""M18 API tests: what a teacher account costs, the prerequisite discount, and prices locked at booking."""
from backend.models import Mastery, User, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_matching import accept, person
from backend.test_sessions import DAYTIME, book
from backend.test_teachers import TEACHER

RATES = dict(rates=[100, 200, 300], multipliers=dict(basic=1.0, intermediate=1.5, advanced=2.0), cap=1000,
             discount=20, discount_on=True)


def admin(app):
    client, uid = person(app, "boss")
    with app.app_context():
        db.session.get(User, uid).role = "admin"
        db.session.commit()
    return client


def pandas_pair(app, account=TEACHER):
    """A learner of pandas and a teacher of it, with the request between them accepted."""
    teacher, t = person(app, "meena", slots=DAYTIME, teaches=["pandas"], account=account)
    learner, a = person(app, "lee", slots=DAYTIME, wants=["pandas"])
    accept(learner, teacher, t, "pandas")
    return learner, teacher, a, t


def offered(learner, teacher_id):
    return next(x for x in learner.get("/api/matches").json[0]["teachers"] if x["teacher_id"] == teacher_id)["price"]


def master_basics(app, user_id):
    with app.app_context():
        db.session.merge(Mastery(user_id=user_id, skill_id="python_basics", p_known=0.95))
        db.session.commit()


def agree_to_discount(teacher):
    teacher.put("/api/profile", json=dict(name="Meena", languages=[dict(language="english")], availability=DAYTIME,
                                          teacher=dict(qualification="M.Tech", offers_discount=True)))


def test_students_have_no_price(app):
    learner, _, _, t = pandas_pair(app, account={})
    assert offered(learner, t) is None
    assert book(learner, t).json["price"] is None


def test_admin_sets_rates_and_levels_and_booked_prices_stay(app):
    learner, teacher, _, t = pandas_pair(app)
    boss = admin(app)
    assert learner.get("/api/admin/pricing").status_code == 403
    assert boss.put("/api/admin/pricing", json=dict(RATES, discount=101)).status_code == 400
    assert boss.put("/api/admin/pricing", json=RATES).status_code == 200
    assert offered(learner, t)["per_hour"] == 150  # level 1 until an admin says otherwise; pandas is intermediate
    assert teacher.put(f"/api/admin/teachers/{t}/level", json=dict(level=3)).status_code == 403
    assert boss.put(f"/api/admin/teachers/{t}/level", json=dict(level=3)).status_code == 200

    booked = book(learner, t, hours=1.5).json
    assert booked["price"] == dict(per_hour=450, total=675, discount=0)
    boss.put("/api/admin/pricing", json=dict(RATES, rates=[1, 2, 3]))
    assert learner.get("/api/sessions").json[0]["price"] == booked["price"]
    assert len(boss.get("/api/admin/pricing").json["history"]) == 2


def test_discount_needs_the_prerequisites_the_teacher_and_the_switch(app):
    learner, teacher, a, t = pandas_pair(app)
    boss = admin(app)
    boss.put("/api/admin/pricing", json=RATES)
    master_basics(app, a)
    assert offered(learner, t)["discount"] == 0          # the teacher has not agreed
    agree_to_discount(teacher)
    assert offered(learner, t) == dict(per_hour=120, level=1, band="intermediate", discount=20)
    boss.put("/api/admin/pricing", json=dict(RATES, discount_on=False))
    assert offered(learner, t)["discount"] == 0


def test_no_discount_without_the_prerequisite(app):
    learner, teacher, _, t = pandas_pair(app)
    agree_to_discount(teacher)
    assert offered(learner, t)["discount"] == 0


def test_a_course_without_prerequisites_has_no_discount(app):
    teacher, t = person(app, "meena", teaches=["python_basics"], account=TEACHER)
    learner, _ = person(app, "lee", wants=["python_basics"])
    agree_to_discount(teacher)
    assert offered(learner, t)["discount"] == 0
