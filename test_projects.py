import tempfile, os
from streamlit.testing.v1 import AppTest

with tempfile.TemporaryDirectory() as td:
    os.environ.update(SS_FILE=td + "/temp.db", MANAGER_PASSWORD="fixture")
    a = AppTest.from_file("app.py", default_timeout=20).run()

    def btn(t):
        x = next(x for x in a.button if x.label == t)
        assert not x.disabled, t
        x.click().run()
        assert not a.exception, a.exception
        print(t)

    a.text_input[0].set_value("fixture")
    btn("Open workspace")
    btn("Start practice")
    btn("Production projects")
    a.text_input[0].set_value("Polo shirts").run()
    btn("Calculate and reserve")
    print([x.value for x in a.subheader])
    next(x for x in a.text_input if x.label == "Reason for revision").set_value(
        "Prefer speed"
    ).run()
    a.slider[0].set_value(0).run()
    btn("Reject & replan")
    btn("Approve plan & create orders")
    btn("Simulate contact")
    a.text_area[0].set_value("500 m cancelled, delay 4 days").run()
    btn("Analyse reply")
    assert not a.exception
    btn("Log delay & preview alternatives")
    assert "At risk" in a.subheader[0].value
    a.text_area[0].set_value("500 m cancellation confirmed").run()
    next(x for x in a.number_input if x.label == "Affected units").set_value(500).run()
    next(x for x in a.checkbox if "cancelled" in x.label).check().run()
    btn("Start recovery")
    btn("Approve plan & create orders")
    print([x.value for x in a.subheader])
    assert "Tracking" in a.subheader[0].value
    for i in range(2):
        if i:
            btn("Simulate contact")
        a.text_area[0].set_value("Confirmed").run()
        btn("Record confirmation")
        btn("Verify full receipt")
    assert "Ready" in a.subheader[0].value
    btn("Operations")
    btn("Inventory")

from core import DB
from projects import ledger, commit
from copy import deepcopy

db = DB(local_file=":memory:")
db.seed()
ledger(db)


def sample(pid):
    return dict(
        id=pid,
        rev=0,
        bom=[["CJ", "1.5", "5"]],
        orders=[],
        units=2000,
        weight=60,
        due=5,
        budget=800000,
        today=0,
        excluded=[],
    )


p = sample("one")
commit(db, p, "reserve")
assert p["lines"][0]["short"] == 1150
q = sample("two")
commit(db, q, "reserve")
assert (
    q["lines"][0]["reserved"] == 0
    and q["state"] == "Review"
    and len(q["plan"]) == 2
    and sum(x["buy"] for x in q["plan"]) == 3150
)
old = deepcopy(p)
commit(db, p, "approved", "approve")
try:
    commit(db, old, "duplicate", "approve")
except ValueError:
    pass
else:
    raise AssertionError("duplicate approval")
assert len(ledger(db)["one"]["orders"]) == 1
print("Reservation and duplicate approval checks passed")
from operations import simulate, interpret, alternatives, pdf

assert len(alternatives(q)) == 4
assert (
    interpret(q, "Avoid Safa Textiles, budget 5 lakh", None, None)[0]["budget"]
    == 500000
)
assert "Safa Textiles" in interpret(q, "Avoid Safa Textiles", None, None)[0]["excluded"]
simulate(p, 4)
o = p["orders"][0]
assert o["overdue"]
count = len(o["messages"])
simulate(p, 4)
assert len(o["messages"]) == count
assert pdf(p | {"name": "Test"}, o, "Fabric", True).startswith(b"%PDF")
o.update(status="Confirmed")
commit(db, p, "confirm")
o["received"] = 500
commit(db, p, "partial")
assert db.rows("select stock from ss_items where sku='CJ'")[0]["stock"] == 2500
assert p["lines"][0]["allocated"] == 500 and not p["lines"][0]["short"]
print("Split, constraints, reminders, PDF and stock passed")
