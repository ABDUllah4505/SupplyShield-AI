"""Project ledger. All dates are offsets from the mill's sample snapshot."""

from operations import alternatives, interpret, received, simulate, pdf
from core import BASE, day, money, now, extract
from fractions import Fraction
from collections import Counter
from datetime import timedelta
from urllib.parse import quote
import json, math, uuid
import streamlit as st
from langgraph.graph import StateGraph, START, END


def ledger(db):
    db.q(
        "CREATE TABLE IF NOT EXISTS ss_projects (id TEXT PRIMARY KEY, rev INTEGER, body TEXT)"
    )
    db.q(
        "CREATE TABLE IF NOT EXISTS ss_activity (project TEXT, rev INTEGER, stamp TEXT, event TEXT, snapshot TEXT, PRIMARY KEY(project,rev))"
    )
    db.c.commit()
    return {
        r["id"]: json.loads(r["body"])
        for r in db.rows("SELECT * FROM ss_projects ORDER BY id")
    }


def resources(db, projects, skip):
    stock = Counter({i["sku"]: i["stock"] for i in db.rows("SELECT * FROM ss_items")})
    capacity = Counter()
    for pid, p in projects.items():
        if pid == skip:
            continue
        for line in p["lines"]:
            stock[line["sku"]] -= line["reserved"] + line.get("allocated", 0)
        for o in p["orders"]:
            capacity[o["id"]] += o["buy"]
    return stock, capacity


def requirements(s):
    p = s["p"]
    lines = []
    for sku, rate, waste in p["bom"]:
        if (
            sku not in s["stock"]
            or not 0 < Fraction(rate) <= 1000000
            or not 0 <= Fraction(waste) <= 100
            or any(l["sku"] == sku for l in lines)
        ):
            raise ValueError("Check duplicate materials, quantities and waste.")
        need = math.ceil(Fraction(rate) * p["units"] * (1 + Fraction(waste) / 100))
        inbound = sum(received(o) for o in p["orders"] if o["sku"] == sku)
        allocated = min(inbound, need)
        held = min(need - allocated, max(0, s["stock"][sku] - inbound))
        committed = sum(o["buy"] for o in p["orders"] if o["sku"] == sku)
        lines.append(
            dict(
                sku=sku,
                required=need,
                reserved=held,
                allocated=allocated,
                ordered=committed,
                short=max(0, need - held - committed),
            )
        )
    if not lines:
        raise ValueError("Select at least one material.")
    p["lines"] = lines
    return s


def rank(s):
    p = s["p"]
    p["ranking"] = []
    for l in p["lines"]:
        if not l["short"]:
            continue
        rows = []
        for r in s["offers"]:
            if r["sku"] != l["sku"]:
                continue
            n = max(l["short"], r["moq"])
            remaining = r["capacity"] - s["capacity"][r["id"]]
            reason = next(
                (
                    msg
                    for test, msg in [
                        (r["vendor"] in p["excluded"], "Excluded"),
                        (not r["spec_ok"], "Specification"),
                        (r["valid_until"] < p["today"], "Expired"),
                        (r["lead"] + p["today"] > p["due"], "Too late"),
                        (r["price"] <= 0, "Invalid price"),
                        (remaining < n, "Capacity"),
                    ]
                    if test
                ),
                "",
            )
            rows.append(
                dict(
                    r,
                    buy=n,
                    total=n * r["price"] + r["freight"],
                    arrival=p["today"] + r["lead"],
                    reason=reason,
                    free=remaining,
                )
            )
        valid = [r for r in rows if not r["reason"]]
        for r in valid:
            w = p["weight"]
            r["score"] = round(
                w * min(x["total"] for x in valid) / r["total"]
                + (100 - w) * (1 + min(x["lead"] for x in valid)) / (1 + r["lead"]),
                2,
            )
        if valid and all(x["id"] in p.get("ratings", {}) for x in valid):
            for x in valid:
                reliability, quality, source = p["ratings"][x["id"]]
                x["score"] = round(
                    30 * min(y["total"] for y in valid) / x["total"]
                    + 25 * (1 + min(y["lead"] for y in valid)) / (1 + x["lead"])
                    + 0.2 * reliability
                    + 0.15 * quality
                    + 10 * x["free"] / max(y["free"] for y in valid),
                    2,
                )
                x["evidence"] = source
        p["ranking"] += sorted(
            rows, key=lambda x: (-x.get("score", -1), x["total"], x["lead"])
        )
    return s


def plan(s):
    p = s["p"]
    p["plan"] = []
    p["alerts"] = []
    for l in p["lines"]:
        if not l["short"]:
            continue
        opts = [r for r in p["ranking"] if r["sku"] == l["sku"] and not r["reason"]]
        if opts:
            p["plan"].append(opts[0])
        else:
            p["alerts"].append(
                l["sku"]
                + " • No eligible offer. Add a confirmed supplier or arrange supply."
            )
    options = alternatives(p)
    if options:
        selected = p.get("strategy", "Balanced")
        if selected not in options:
            selected = "Balanced"
        p["strategy"] = selected
        p["plan"] = options[selected]
        p["alerts"] = []
    p["cost"] = sum(r["total"] for r in p["orders"] + p["plan"])
    if p["cost"] > p["budget"]:
        p["alerts"].append("Over budget. Review price priority or budget.")
    p["state"] = (
        "Escalated"
        if p["alerts"]
        else (
            "Review"
            if p["plan"]
            else (
                "Tracking"
                if any(o["status"] != "Received" for o in p["orders"])
                else "Ready"
            )
        )
    )
    if p["state"] == "Tracking" and any(
        o.get("risk") or o.get("overdue") for o in p["orders"]
    ):
        p["state"] = "At risk"
    return s


@st.cache_resource
def workflow():
    g = StateGraph(dict)
    for name, fn in [
        ("Materials", requirements),
        ("Suppliers", rank),
        ("Recovery", plan),
    ]:
        g.add_node(name, fn)
    for a, b in zip(
        [START, "Materials", "Suppliers", "Recovery"],
        ["Materials", "Suppliers", "Recovery", END],
    ):
        g.add_edge(a, b)
    return g.compile()


def calculate(db, p):
    stock, capacity = resources(db, ledger_read(db), p["id"])
    for o in p["orders"]:
        capacity[o["id"]] += o["buy"]
    return workflow().invoke(
        dict(
            stock=stock,
            capacity=capacity,
            p=p,
            offers=db.rows("SELECT * FROM ss_offers ORDER BY id"),
        )
    )["p"]


def ledger_read(db):
    return {
        r["id"]: json.loads(r["body"]) for r in db.rows("SELECT * FROM ss_projects")
    }


def commit(db, p, event, action="save"):
    try:
        if db.pg:
            db.q("LOCK TABLE ss_projects IN SHARE ROW EXCLUSIVE MODE")
        else:
            db.q("BEGIN IMMEDIATE")
        prev = ledger_read(db).get(p["id"])
        if (prev or {}).get("rev", 0) != p["rev"]:
            raise ValueError("Project changed. Reload before continuing.")
        if prev:
            for o in p["orders"]:
                old = next((x for x in prev["orders"] if x["po"] == o["po"]), None)
                if not old:
                    raise ValueError("Order requires approval.")
                delta = received(o) - received(old)
                if delta < 0 or received(o) > o["buy"] or o["buy"] > old["buy"]:
                    raise ValueError("Check receipt quantity.")
                if delta:
                    if old["status"] != "Confirmed":
                        raise ValueError("Confirm supplier first.")
                    db.q(
                        "UPDATE ss_items SET stock=stock+? WHERE sku=?", delta, o["sku"]
                    )
        if action == "approve":
            if not prev or prev["state"] != "Review" or prev != p:
                raise ValueError("Review the latest proposal first.")
            calculate(db, p)
            if (
                p["plan"] != prev["plan"]
                or p["state"] != "Review"
                or p["lines"] != prev["lines"]
            ):
                raise ValueError("Availability changed. Recalculate first.")
            for r in p["plan"]:
                p["orders"].append(
                    dict(
                        r,
                        po=p["id"] + "-" + str(p["rev"] + 1) + "-" + r["id"],
                        issued=p["today"],
                        received=0,
                        status="Approved",
                        next=p["today"],
                    )
                )
        calculate(db, p)
        if p.get("cancelled"):
            p.update(
                state="Cancelled", lines=[], plan=[], ranking=[], alerts=[], cost=0
            )
        p["rev"] += 1
        data = json.dumps(p, ensure_ascii=False)
        db.q(
            "INSERT INTO ss_projects VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET rev=excluded.rev,body=excluded.body",
            p["id"],
            p["rev"],
            data,
        )
        db.add("activity", p["id"], p["rev"], now(), event, data)
        db.c.commit()
    except Exception:
        db.c.rollback()
        raise


def recover(p, o, n, delay, note):
    if (
        not note.strip()
        or not 0 < n <= o["buy"] - received(o)
        or delay < 1
        or o["status"] not in ("Contacted", "Confirmed")
    ):
        raise ValueError("Verify the affected order and quantity.")
    p.setdefault("incidents", []).append(
        dict(
            po=o["po"],
            quantity=n,
            delay=delay,
            notice=note,
            arrival=o["arrival"] + delay,
        )
    )
    if o["vendor"] not in p["excluded"]:
        p["excluded"].append(o["vendor"])
    o.pop("risk", None)
    o["buy"] -= n
    o["total"] = o["buy"] * o["price"] + o["freight"]
    if received(o) == o["buy"]:
        o["status"] = "Received"
    if not o["buy"]:
        p["orders"].remove(o)


def render(db, key, model, practice):
    projects = ledger(db)
    st.title("Production projects")
    st.caption(
        "Demo mill • 19 Dec 2026 • Reservations apply across these projects only. Supplier contact is manual."
    )
    items = {r["sku"]: r for r in db.rows("SELECT * FROM ss_items ORDER BY sku")}
    names = {k: v["material"] + " (" + v["unit"] + ")" for k, v in items.items()}

    def save(p, event, action="save"):
        commit(db, p, event, action)
        if p["rev"] == 1:
            st.session_state.focus = p["id"]
        st.rerun()

    with st.expander("New production project", expanded=not projects):
        name = st.text_input("Project name", max_chars=90)
        a, b = st.columns(2)
        units = a.number_input("Production units", 1, 10000000, 2000)
        budget = b.number_input("Material budget (PKR)", 1, 10000000000, 800000)
        due = a.date_input(
            "Materials needed by", BASE + timedelta(days=5), min_value=BASE
        )
        deadline = b.date_input(
            "Production deadline", BASE + timedelta(days=15), min_value=BASE
        )
        skus = st.multiselect(
            "Bill of materials",
            list(items),
            default=[k for k in ["CJ", "BT"] if k in items],
            format_func=names.get,
        )
        bom = []
        for sku in skus:
            a, b = st.columns(2)
            rate = a.number_input(
                names[sku] + " per product",
                0.0001,
                1000000.0,
                {"CJ": 1.5, "BT": 3.0}.get(sku, 1.0),
                format="%.4f",
                key="rate" + sku,
            )
            loss = b.number_input(
                "Waste % • " + sku, 0.0, 100.0, 5.0 if sku == "CJ" else 0.0
            )
            bom.append([sku, str(rate), str(loss)])
        if st.button(
            "Calculate and reserve",
            disabled=not name.strip() or not bom or deadline < due,
            type="primary",
        ):
            save(
                dict(
                    name=name.strip(),
                    id="PR-" + uuid.uuid4().hex[:8].upper(),
                    rev=0,
                    units=units,
                    budget=budget,
                    due=(due - BASE).days,
                    deadline=str(deadline),
                    today=0,
                    bom=bom,
                    orders=[],
                    excluded=[],
                    weight=60,
                ),
                "BOM calculated • stock reserved",
            )
    if not projects:
        return
    rows = [
        dict(
            Project=x["name"],
            ID=x["id"],
            Status=x["state"],
            Budget=x["budget"],
            Planned=x["cost"],
            Deadline=x["deadline"],
        )
        for x in projects.values()
    ]
    cols = st.columns(4)
    for c, t, v in zip(
        cols,
        ["Projects", "Review", "Needs attention", "Ready"],
        [
            len(rows),
            sum(x["Status"] == "Review" for x in rows),
            sum(x["Status"] in ["At risk", "Escalated"] for x in rows),
            sum(x["Status"] == "Ready" for x in rows),
        ],
    ):
        c.metric(t, v, border=True)
    st.dataframe(rows, hide_index=True, width="stretch")
    st.download_button(
        "Download project report",
        json.dumps(list(projects.values()), indent=2, ensure_ascii=False),
        "projects.json",
    )
    pid = st.selectbox(
        "Open project",
        list(projects),
        format_func=lambda k: projects[k]["name"] + " · " + k,
        key="focus",
    )
    p = projects[pid]
    tag = pid + str(p["rev"])
    st.subheader(p["state"] + " · " + money(p["cost"]))
    st.caption(
        f"{p['units']:,} units • materials by {day(p['due'])} • budget {money(p['budget'])} • revision {p['rev']}"
    )
    st.dataframe(
        [dict(material=names[l["sku"]], **l) for l in p["lines"]], hide_index=True
    )
    for msg in p["alerts"]:
        st.warning(msg)
    if p.get("reason"):
        st.text("Last revision • " + p["reason"])
    if p.get("incidents"):
        st.dataframe(p["incidents"], hide_index=True)
    if not p["orders"] and p["state"] != "Cancelled":
        if st.button(
            "Cancel unissued project & release reservations", key="cancel" + tag
        ):
            p["cancelled"] = True
            save(p, "Project cancelled • reservations released")
    if p["state"] in ("Review", "Escalated"):
        st.subheader("Supplier evaluation")
        plans = alternatives(p) if all("free" in r for r in p["ranking"]) else {}
        if plans:
            prior = sum(o["total"] for o in p["orders"])
            st.dataframe(
                [
                    dict(
                        Strategy=label,
                        Suppliers=", ".join(
                            r["vendor"] + " × " + str(r["buy"]) for r in group
                        ),
                        Completion=day(max(r["arrival"] for r in group)),
                        PKR=prior + sum(r["total"] for r in group),
                    )
                    for label, group in plans.items()
                ],
                hide_index=True,
            )
            strategy = st.selectbox(
                "Plan to review",
                list(plans),
                index=list(plans).index(p.get("strategy", "Balanced")),
                key="strategy" + tag,
            )
            if strategy != p.get("strategy", "Balanced"):
                if st.button("Apply plan for review"):
                    p["strategy"] = strategy
                    save(p, "Changed plan • " + strategy)
                st.stop()
            for r in p["plan"]:
                st.text(
                    f"{r['vendor']} • {r['buy']} {items[r['sku']]['unit']} • {money(r['total'])} including freight • arrives {day(r['arrival'])}"
                )
                st.caption(r["terms"])
            st.caption(
                "Approval creates internal orders only. Review each draft before manual release."
            )

        with st.expander("Supplier evidence • optional five-factor ranking"):
            st.caption(
                "Applies per material when all eligible single offers have manager-supplied evidence. Cost 30%, speed 25%, reliability 20%, quality 15%, available capacity 10%."
            )
            eligible = [r for r in p["ranking"] if not r["reason"]]
            if eligible:
                opt = st.selectbox(
                    "Rate offer",
                    [r["id"] for r in eligible],
                    format_func=lambda id: next(
                        r["vendor"] + " · " + id for r in eligible if r["id"] == id
                    ),
                    key="rate" + tag,
                )
                old = p.get("ratings", {}).get(opt, [0, 0, ""])
                reliability = st.number_input(
                    "On-time delivery %", 0, 100, old[0], key="rel" + tag + opt
                )
                quality = st.number_input(
                    "Quality acceptance %", 0, 100, old[1], key="quality" + tag + opt
                )
                evidence = st.text_input(
                    "Source reference", old[2], key="source" + tag + opt
                )
                if st.button(
                    "Save evidence & recalculate", disabled=not evidence.strip()
                ):
                    p.setdefault("ratings", {})[opt] = [reliability, quality, evidence]
                    save(p, "Supplier evidence • " + opt)
        st.caption(
            f"Default ranking by {p['weight']}% cost and {100-p['weight']}% speed. Split options use two eligible suppliers where possible. Freight and minimum order included."
        )
        st.dataframe(
            [
                dict(
                    SKU=r["sku"],
                    Supplier=r["vendor"],
                    Quantity=r["buy"],
                    PKR=r["total"],
                    Arrival=day(r["arrival"]),
                    Score=r.get("score"),
                    Evidence=r.get("evidence", "Cost + speed"),
                    Decision=next(
                        (
                            "Selected × " + str(x["buy"])
                            for x in p["plan"]
                            if x["id"] == r["id"]
                        ),
                        r["reason"] or "Alternative",
                    ),
                )
                for r in p["ranking"]
            ],
            hide_index=True,
        )
        if p["state"] == "Review":
            with st.expander("Review purchase requests & internal note"):
                st.text(
                    f"{p['id']} • {p['name']} • {p.get('strategy','Balanced')} • {money(p['cost'])} including existing orders"
                )
                for r in p["plan"]:
                    st.text(
                        f"{r['channel']} / {r['vendor']} • {names[r['sku']]} × {r['buy']} • {money(r['total'])} • {day(r['arrival'])}"
                    )
        if p["state"] == "Review" and st.button(
            "Approve plan & create orders", type="primary", key="ok" + tag
        ):
            save(p, "Manager approved • purchase orders created", "approve")
        with st.expander("Reject or revise plan"):
            reason = st.text_input("Reason for revision", key="why" + tag)
            if st.button(
                "Interpret reason & preview",
                disabled=not reason.strip(),
                key="aiReason" + tag,
            ):
                changes, ai = interpret(p, reason, key, model)
                st.session_state["suggest" + tag] = (reason, changes, ai)
            suggestion = st.session_state.get("suggest" + tag)
            if suggestion and suggestion[0] == reason:
                _, changes, ai = suggestion
                st.caption("Groq + verified rules" if ai else "Local rules")
                st.write(changes)
                if st.button("Confirm constraints & replan"):
                    p.update(changes, reason=reason)
                    save(p, "Rejected • " + reason)
            excluded = st.multiselect(
                "Exclude suppliers",
                sorted(set(p["excluded"] + [r["vendor"] for r in p["ranking"]])),
                default=p["excluded"],
                key="ex" + tag,
            )
            budget = st.number_input(
                "Revised budget", 1, 10000000000, p["budget"], key="budget" + tag
            )
            w = st.slider("Cost weight (%)", 0, 100, p["weight"], key="w" + tag)
            st.caption(
                "Set the constraints above explicitly. The reason is saved in the decision history."
            )
            if st.button(
                "Reject & replan", disabled=not reason.strip(), key="rev" + tag
            ):
                p.update(
                    reason=reason,
                    strategy="Balanced",
                    excluded=excluded,
                    budget=budget,
                    weight=w,
                )
                save(p, "Rejected • " + reason)
        if st.button("Refresh availability", key="refresh" + tag):
            save(p, "Rechecked supplier availability")
    if p["orders"]:
        st.subheader("Delivery tracking")
        today = st.date_input(
            "Review schedule as of", BASE, min_value=BASE, key="date" + pid
        )
        for order in p["orders"]:
            if order["status"] != "Received" and order["next"] <= (today - BASE).days:
                st.warning(
                    order["po"]
                    + " • "
                    + (
                        "Delivery overdue"
                        if order["arrival"] < (today - BASE).days
                        else "Contact due"
                    )
                    + " • "
                    + order["vendor"]
                )
        if practice:
            tick = (today - BASE).days
            auto = st.toggle(
                "Auto-run simulated follow-ups when demo date advances",
                key="autotick" + pid,
            )
            if (auto and tick > p.get("clock", -1)) or st.button(
                "Run simulated schedule", disabled=tick <= p.get("clock", -1)
            ):
                simulate(p, tick)
                save(p, "Automated practice follow-ups through " + day(tick))
    for o in list(p["orders"]):
        with st.expander(
            o["po"] + " · " + o["vendor"] + " · " + o["status"], expanded=True
        ):
            k = tag + o["po"]
            st.write(names[o["sku"]], o["buy"], money(o["total"]), day(o["arrival"]))
            st.download_button(
                "Purchase request PDF",
                pdf(p, o, names[o["sku"]], practice),
                o["po"] + ".pdf",
                "application/pdf",
                key="pdf" + k,
            )
            if o.get("messages"):
                st.dataframe(o["messages"], hide_index=True)
            if o.get("overdue") and o["status"] != "Received":
                st.error("Overdue • manager intervention required")
            if o["status"] == "Received":
                continue
            st.caption(
                "Preferred channel • "
                + o["channel"]
                + " • Next contact "
                + day(o["next"])
            )
            follow = o["status"] != "Approved"
            msg = (
                o["po"]
                + " | "
                + names[o["sku"]]
                + " × "
                + str(o["buy"])
                + " | "
                + money(o["total"])
                + " | "
                + day(o["arrival"])
            )
            msg += " • " + (
                {
                    "Roman Urdu": (
                        "Delivery ka status confirm kar dein."
                        if follow
                        else "Quantity, rate aur delivery confirm kar dein."
                    ),
                    "Urdu": "براہ کرم ترسیل کی تصدیق کریں۔",
                }.get(
                    o["lang"],
                    (
                        "Please confirm dispatch status."
                        if follow
                        else "Please confirm price, quantity and delivery."
                    ),
                )
            )
            st.code(msg, language=None)
            if not practice and o["channel"] in ("WhatsApp", "SMS", "Email"):
                st.link_button(
                    "Open " + o["channel"] + " draft",
                    {
                        "WhatsApp": "https://wa.me/?text=",
                        "SMS": "sms:?body=",
                        "Email": "mailto:?body=",
                    }[o["channel"]]
                    + quote(msg, safe=""),
                )
            if st.button(
                ("Simulate " if practice else "Record manual ")
                + ("follow-up" if follow else "contact"),
                key="send" + k,
            ):
                o.setdefault("messages", []).append(
                    dict(text=msg, channel=o["channel"], simulated=practice)
                )
                if not follow:
                    o["status"] = "Contacted"
                o["next"] = min(o["arrival"], max(o["next"], (today - BASE).days) + 1)
                save(
                    p,
                    o["po"]
                    + (
                        " simulated contact" if practice else " manual contact recorded"
                    ),
                )
            if not follow:
                continue
            reply = st.text_area(
                "Supplier reply • remove private details", key="reply" + k
            )
            if st.button("Analyse reply", key="ai" + k, disabled=not reply.strip()):
                ref, d, n, ai = extract(reply, key, model)
                if d and n and 1 <= d <= 365 and 1 <= n <= o["buy"] - received(o):
                    st.session_state["n" + k] = n
                    st.session_state["d" + k] = d
                st.info(
                    f"{'Groq' if ai else 'Local rules'} • {ref or 'Check PO'} • delay {d or '?'} days • affected {n or '?'} • verify below"
                )
            if st.button(
                "Record confirmation",
                key="confirmed" + k,
                disabled=not reply.strip() or o["status"] == "Confirmed",
            ):
                o.setdefault("messages", []).append(
                    dict(text=reply, channel="Inbound", simulated=practice)
                )
                o.update(status="Confirmed", reply=reply)
                save(p, o["po"] + " confirmed")
            outstanding = o["buy"] - received(o)
            st.caption(f"Received {received(o)} • Outstanding {outstanding}")
            if o["status"] == "Confirmed" and outstanding > 1:
                part = st.number_input(
                    "Partial receipt", 1, outstanding - 1, 1, key="part" + k
                )
                if st.button("Record partial receipt", key="partial" + k):
                    o["received"] = received(o) + part
                    if o.get("risk"):
                        o["risk"]["qty"] = min(o["risk"]["qty"], outstanding - part)
                    save(p, o["po"] + " • received " + str(part))
            if o["status"] == "Confirmed" and st.button(
                "Verify full receipt", key="receive" + k
            ):
                o.pop("risk", None)
                o["received"] = o["buy"]
                o["status"] = "Received"
                save(p, o["po"] + " received • allocated to production")
            st.session_state.setdefault("n"+k,outstanding)
            st.session_state.setdefault("d"+k,3)
            n = st.number_input(
                "Affected units", 1, outstanding, key="n" + k
            )
            d = st.number_input("Delay in days", 1, 365, key="d" + k)
            st.write(
                "Revised arrival",
                day(o["arrival"] + d),
                "•",
                max(0, o["arrival"] + d - p["due"]),
                "days beyond material deadline",
            )
            if st.button(
                "Log delay & preview alternatives",
                key="risk" + k,
                disabled=not reply.strip(),
            ):
                o["risk"] = dict(qty=n, delay=d, reply=reply)
                save(p, o["po"] + " • delay reported")
            if o.get("risk"):
                from copy import deepcopy

                risk = o["risk"]
                preview = deepcopy(p)
                affected = next(x for x in preview["orders"] if x["po"] == o["po"])
                recover(preview, affected, risk["qty"], risk["delay"], risk["reply"])
                calculate(db, preview)
                st.warning(
                    f"At risk • {risk['qty']} units • {risk['delay']} days late. Original order remains active."
                )
                for option in preview["plan"]:
                    st.text(
                        "Replacement option • "
                        + option["vendor"]
                        + " • "
                        + money(option["total"])
                        + " • "
                        + day(option["arrival"])
                    )
                for alert in preview["alerts"]:
                    st.warning(alert)
            verified = st.checkbox(
                "Supplier cancelled the affected quantity without charge. Source a replacement.",
                key="verify" + k,
            )
            if st.button(
                "Start recovery",
                disabled=not verified or not reply.strip(),
                key="recovery" + k,
            ):
                recover(p, o, n, d, reply)
                save(p, o["po"] + " disruption • replacement requested")
    st.subheader("Agent activity & decisions")
    for row in db.rows(
        "SELECT * FROM ss_activity WHERE project=? ORDER BY rev DESC", pid
    ):
        with st.expander(str(row["rev"]) + " · " + row["event"] + " · " + row["stamp"]):
            st.json(json.loads(row["snapshot"]))
