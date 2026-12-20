"""Procurement policies and isolated simulation. No outbound transport."""

from itertools import combinations
import re, json, io
from core import groq, day, now, money


def alternatives(p):
    plans = {k: [] for k in ["Balanced", "Lowest cost", "Fastest", "Split"]}
    for line in p["lines"]:
        qty = line["short"]
        if not qty:
            continue
        rows = [r for r in p["ranking"] if r["sku"] == line["sku"]]
        sets = [[r] for r in rows if not r["reason"]]
        pairs = []
        for a, b in combinations(
            [
                r
                for r in rows
                if r["reason"] in ("", "Capacity") and r["free"] >= max(1, r["moq"])
            ],
            2,
        ):
            if a["vendor"] == b["vendor"]:
                continue
            lo = max(1, a["moq"], qty - b["free"])
            hi = min(a["free"], qty - max(1, b["moq"]))
            if lo > hi:
                continue
            first = hi if a["price"] < b["price"] else lo
            pairs.append(
                [
                    dict(r, buy=n, total=r["price"] * n + r["freight"], reason="")
                    for r, n in [(a, first), (b, qty - first)]
                ]
            )
        cost = lambda group: sum(r["total"] for r in group)
        speed = lambda group: max(r["arrival"] for r in group)
        pool = sets + pairs
        if not pool:
            return {}
        plans["Balanced"] += sets[0] if sets else min(pairs, key=cost)
        plans["Lowest cost"] += min(pool, key=lambda g: (cost(g), speed(g)))
        plans["Fastest"] += min(pool, key=lambda g: (speed(g), cost(g)))
        plans["Split"] += min(pairs, key=cost) if pairs else sets[0]
    if len(plans["Split"]) <= sum(bool(l["short"]) for l in p["lines"]):
        plans.pop("Split")
    return {k: v for k, v in plans.items() if v}


def interpret(p, reason, key, model):
    vendors = sorted({r["vendor"] for r in p["ranking"]})
    text = reason.lower().replace(",", "")
    resp = (
        groq(
            key,
            model,
            "Return JSON with explanation as a string containing serialized JSON with keys exclude (array of explicitly rejected vendor names), priority (Fastest, Lowest cost, Balanced or Split), budget (integer PKR or null). Never infer a new budget. One lakh is 100000.",
            dict(reason=reason[:800], vendors=vendors),
        )
        if key
        else {}
    )
    try:
        data = json.loads(resp.get("explanation", "{}"))
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    excluded = [
        v
        for v in vendors
        if v.lower() in text
        and (
            v in (data.get("exclude") if isinstance(data.get("exclude"), list) else [])
            or re.search(
                r"exclude|avoid|reject|remove|nahi|nahin|change|replace|skip", text
            )
        )
    ]
    match = re.search(
        r"(?:budget|pkr|rs\.?|under|limit|max)\D{0,18}(\d+(?:\.\d+)?)\s*(lakh|lac|k\b)?",
        text,
    )
    budget = p["budget"]
    if match:
        n = int(
            float(match[1])
            * {None: 1, "lakh": 100000, "lac": 100000, "k": 1000}[match[2]]
        )
        if 0 < n <= 10**10:
            budget = n
    priority = data.get("priority")
    if re.search("fast|speed|urgent|jaldi", text):
        priority = "Fastest"
    elif re.search("cheap|lowest|kam cost|sasta|budget", text):
        priority = "Lowest cost"
    elif "split" in text:
        priority = "Split"
    if priority not in ["Lowest cost", "Fastest", "Balanced", "Split"]:
        priority = "Balanced"
    return dict(
        excluded=sorted(set(p["excluded"] + excluded)),
        budget=budget,
        strategy=priority,
        weight={"Lowest cost": 100, "Fastest": 0}.get(priority, 60),
    ), bool(data)


def received(o):
    return o.get("received", o["buy"] if o["status"] == "Received" else 0)


def simulate(p, tick):
    for o in p["orders"]:
        if o["status"] == "Received":
            continue
        log = o.setdefault("messages", [])
        for t in sorted(
            {o["arrival"] - i for i in [7, 3, 1, 0, -1]} | {o.get("issued", 0)}
        ):
            if (
                t < o.get("issued", 0)
                or t > tick
                or any(m.get("tick") == t for m in log)
            ):
                continue
            if t == o.get("issued", 0) and o["status"] != "Approved":
                continue
            kind = (
                "Confirm order"
                if o["status"] == "Approved"
                else (
                    "Escalate overdue delivery"
                    if t > o["arrival"]
                    else (
                        "Confirm receipt"
                        if t == o["arrival"]
                        else "Request dispatch update"
                    )
                )
            )
            log.append(
                dict(
                    tick=t,
                    channel=o["channel"],
                    text=f"{kind} • {o['po']} • {o['vendor']} • {o['buy']-received(o)} {o['sku']} • {day(o['arrival'])}",
                    simulated=True,
                )
            )
            if o["status"] == "Approved":
                o["status"] = "Contacted"
            if t > o["arrival"]:
                o["overdue"] = True
        o["next"] = max(o["next"], tick + 1)
    p["clock"] = tick


def pdf(p, o, material, practice):
    from reportlab.pdfgen.canvas import Canvas
    from textwrap import wrap

    f = io.BytesIO()
    c = Canvas(f, pagesize=(595, 842))
    c.setFillColorRGB(0.06, 0.19, 0.2)
    c.rect(0, 700, 595, 142, fill=1)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(42, 774, "SupplyShield AI   /   Purchase request")
    c.setFont("Helvetica", 11)
    c.drawString(
        42,
        738,
        (
            "PRACTICE ONLY • DO NOT SEND"
            if practice
            else "Manager approved • Verify recipient before sending"
        ),
    )
    c.setFillColorRGB(0.06, 0.19, 0.2)
    y = 646
    for k, v in [
        ("Request", o["po"]),
        ("Project", p["name"]),
        ("Supplier", o["vendor"]),
        ("Material", material),
        ("Quantity", o["buy"]),
        ("Unit price", money(o["price"])),
        ("Freight", money(o["freight"])),
        ("Total", money(o["total"])),
        ("Arrival", day(o["arrival"])),
        ("Channel", o["channel"]),
        ("Terms", o["terms"]),
    ]:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(42, y, k)
        c.setFont("Helvetica", 11)
        for line in wrap(str(v), 60)[:8]:
            c.drawString(155, y, line)
            y -= 15
        y -= 15
    c.save()
    return f.getvalue()
