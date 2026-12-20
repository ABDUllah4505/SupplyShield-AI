import streamlit as st
from core import *
from html import escape as e
import hashlib, hmac, time

st.set_page_config(
    page_title="SupplyShield AI • Procurement", layout="wide", page_icon="◈"
)
st.html("<style>" + Path("style.css").read_text() + ".st-key-queue [data-testid=stCaptionContainer] p,.panel{color:#183c39!important}</style>")
S = st.session_state


def setting(k, default=""):
    try:
        return st.secrets.get(k, os.getenv(k, default))
    except Exception:
        return os.getenv(k, default)


@st.cache_resource
def sentence_encoder():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")


key = setting("GROQ_API_KEY")
model = setting("GROQ_MODEL", "llama-3.3-70b-versatile")
url = setting("DATABASE_URL")
pw = setting("MANAGER_PASSWORD")
if not pw:
    st.error("Please set MANAGER_PASSWORD in Streamlit Secrets and restart.")
    st.stop()
if pw and not S.get("signed"):
    st.title("SupplyShield AI")
    password = st.text_input("Manager password", type="password")
    if st.button("Open workspace"):
        if hmac.compare_digest(password.encode(), pw.encode()):
            S.signed = True
            st.rerun()
        st.error("Incorrect password")
    st.stop()
if S.get("sandbox"):
    import tempfile
    if "lab" not in S:
        S.lab = tempfile.TemporaryDirectory()
    db = DB(local_file=str(Path(S.lab.name)/"demo.db"))
    st.info("Practice mode • isolated sample records. Exit practice to return to your workspace.")
else:
    try:
        db = DB(url)
    except Exception:
        st.error("Workspace database unavailable. Check your connection settings. Live writes are paused.")
        if st.button("Use isolated practice"):
            S.clear()
            S.signed=True
            S.sandbox=True
            st.rerun()
        st.stop()
if "init" not in S:
    if db.pg and setting("MIGRATE_DATABASE","off").lower()=="on":
        S.db_migration_report = migrate_postgres(db)
    db.seed()
    S.init = True
S.setdefault("page", "Overview")


def go(page, id=None):
    S.page = page
    if id:
        S.id = id
    st.rerun()


def label(t):
    st.html('<div class="kicker">' + e(t) + "</div>")


def head(t, sub):
    label("Procurement   /   " + sub)
    st.title(t)


def panel(t, w=False):
    st.html(f'<div class="panel {"warn" if w else ""}">{t}</div>')


def badge(s):
    return f'<span class="pill {s}">{s}</span>'


def tiles(items):
    for col, (name, val, sub) in zip(st.columns(len(items)), items):
        col.html(f'<div class="tile">{name}<b>{val}</b>{sub}</div>')


def save(c, state, b, event):
    try:
        db.save(c["id"], c["version"], state, b, event, "Manager")
    except ValueError as ex:
        st.error(str(ex))
        st.stop()
    st.rerun()


cases = [
    dict(x, b=json.loads(x["payload"]))
    for x in db.rows("select * from ss_cases order by updated desc,id")
]
with st.sidebar:
    st.html(
        '<div class="logo"><span style="background:#98e1be;color:#103832!important;border-radius:8px;padding:2px 8px">S</span><svg width="32" height="36" viewBox="0 0 32 36"><path fill="#8adeb9" d="M1 5L16 0L31 5V18L16 35L1 18Z"/><path fill="#102f32" d="M6 10L25 5V11L6 16ZM9 19L24 15L16 26Z"/></svg>SupplyShield</div>'
    )
    for name, icon in [
        ("Overview", "space_dashboard"),
        ("Production projects","factory"),
        ("Operations","monitoring"),
        ("Disruptions", "warning"),
        ("Approvals", "task_alt"),
        ("Inventory", "inventory_2"),
        ("Suppliers", "storefront"),
        ("Orders", "receipt_long"),
        ("Audit log", "history"), ("System checks","fact_check"),
    ]:
        if name in ["Overview", "Inventory"]:
            st.html(
                '<div class="navtitle">'
                + ("Workspace" if name == "Overview" else "Records")
                + "</div>"
            )
        if st.button(
            name,
            icon=f":material/{icon}:",
            width="stretch",
            type="primary" if S.page == name else "secondary",
        ):
            go(name)
    st.divider()
    st.caption("Lahore • Demo mill 01")
    st.caption("19 Dec 2026 · Sample data")
    st.caption(
        ("Groq configured" if key else "Local rules • AI offline")
        + "  /  "
        + ("Postgres" if db.pg else "SQLite")
    )
    if S.get("db_migration_report") and not S.db_migration_report.get("vector"):
        st.warning("PostgreSQL tables initialized; pgvector semantic retrieval is unavailable.")
    if st.button("Exit practice" if S.get("sandbox") else "Start practice"):
        lab=not S.get("sandbox")
        S.clear()
        S.signed=True
        S.sandbox=lab
        st.rerun()
    if pw and st.button("Sign out"):
        S.clear()
        st.rerun()


if S.page=="Operations":
    from projects import ledger,resources
    from operations import received
    portfolio=ledger(db)
    head("Operations","Production & purchasing")
    orders=[dict(Project=x['name'],PO=o['po'],Supplier=o['vendor'],Status=o['status'],Ordered=o['buy'],Received=received(o),Arrival=day(o['arrival']),Total=o['total']) for x in portfolio.values() for o in x['orders']]
    messages=[dict(PO=o['po'],**m) for x in portfolio.values() for o in x['orders'] for m in o.get('messages',[])]
    events=db.rows("SELECT stamp,project,rev,event FROM ss_activity ORDER BY stamp DESC")
    tiles([('Active orders',sum(o['Status']!='Received' for o in orders),'Project purchases'),('Attention',sum(p['state'] in ('Escalated','At risk') for p in portfolio.values()),'Projects'),('Receipts',sum(o['Status']=='Received' for o in orders),'Complete orders')])
    if st.button("Manage production projects"):go("Production projects")
    tabs=st.tabs(["Purchase orders","Communications","Activity","Reports"])
    for t,rows in zip(tabs,[orders,messages,events]):
        with t:
            if rows:st.dataframe(rows,hide_index=True,width='stretch')
            else:st.caption("No records yet.")
    with tabs[3]:
        if orders:
            frame=pd.DataFrame(orders)
            st.caption("Approved project spend by supplier • PKR")
            st.bar_chart(frame.groupby("Supplier")["Total"].sum())
            st.download_button("Export purchase report",frame.to_json(orient="records"),"purchases.json")
        else:st.caption("Approve a project to see spending.")
        st.caption("Disruption cases by status")
        if cases:st.bar_chart(pd.Series([x['status'] for x in cases]).value_counts())
    st.stop()

if S.page=="Production projects":
    from projects import render
    try:
        render(db,key,model,S.get("sandbox",False))
    except ValueError as exc:
        st.error(str(exc))
    st.stop()

if S.page=="System checks":
    head("System checks","Readiness")
    st.caption("No purchases or supplier messages. Local fixtures are isolated. Groq checks use synthetic text and up to two retries.")
    health = database_health(db)
    st.write("Workspace storage", health["backend"])
    if db.pg:
        if health["missing_tables"]:
            st.error("Missing Supabase tables: " + ", ".join(health["missing_tables"]))
        st.write("Supabase core tables", "Ready" if health["tables_ready"] else "Incomplete")
        st.write("pgvector extension schema", health["pgvector_schema"] or "Not installed")
        st.write("pgvector semantic table", "Ready" if health["semantic_table"] else "Missing")
        if not health["pgvector_extension"] or not health["semantic_table"]:
            st.warning("Relational storage is separate from semantic retrieval; pgvector is not fully ready.")
        if setting("MIGRATE_DATABASE", "off").lower() == "on":
            if st.button("Retry idempotent Supabase setup"):
                try:
                    S.db_migration_report = migrate_postgres(db)
                    db.seed()
                    health = database_health(db)
                except Exception as exc:
                    db.c.rollback()
                    code = getattr(exc, "sqlstate", None) or type(exc).__name__
                    S.db_migration_message = "Supabase setup failed (" + code + "). Check database permissions."
                else:
                    if health["semantic_table"]:
                        S.db_migration_message = "Supabase schema and pgvector table are ready."
                    else:
                        code = S.db_migration_report.get("vector_error") or "vector unavailable"
                        S.db_migration_message = "Relational setup completed; pgvector setup failed (" + code + ")."
        if S.get("db_migration_message"):
            if "failed" in S.db_migration_message.lower():
                st.error(S.db_migration_message)
            else:
                st.success(S.db_migration_message)
        if (
            health["pgvector_extension"]
            and health["semantic_table"]
            and setting("VECTOR_SEARCH") == "on"
            and st.button("Test live semantic retrieval")
        ):
            offers = db.rows("SELECT * FROM ss_offers ORDER BY id LIMIT 1")
            try:
                if not offers:
                    raise ValueError("No supplier terms are available to test.")
                retrieved = vector_terms(
                    db, offers[0], "minimum shipment delivery confirmation",
                    sentence_encoder(),
                )
                S.semantic_test_result = True
                st.success("Semantic retrieval returned source text.")
                st.caption(retrieved)
            except Exception as exc:
                db.c.rollback()
                S.semantic_test_result = False
                st.error("Semantic retrieval failed (" + (getattr(exc, "sqlstate", None) or type(exc).__name__) + ").")
        if (
            health["pgvector_extension"]
            and health["semantic_table"]
            and setting("VECTOR_SEARCH") == "on"
        ):
            historical = db.rows(
                "SELECT id, payload FROM ss_cases "
                "WHERE status IN ('Approved','Rejected','Resolved') "
                "ORDER BY updated DESC LIMIT 1"
            )
            if not historical:
                st.caption("No completed historical cases yet; a temporary synthetic vector probe is available.")
                if st.button("Test historical RAG pipeline (temporary fixture)"):
                    try:
                        ok = vector_history_probe(db, sentence_encoder())
                        S.historical_rag_test_result = ok
                        if ok:
                            st.success("Live pgvector RAG round-trip passed; temporary test row was removed.")
                        else:
                            st.error("Live pgvector RAG round-trip returned no exact source match.")
                    except Exception as exc:
                        db.c.rollback()
                        S.historical_rag_test_result = False
                        code = getattr(exc, "sqlstate", None) or type(exc).__name__
                        st.error("Historical RAG probe failed (" + code + ").")
            elif st.button("Test historical case retrieval"):
                try:
                    case = vector_past_cases(
                        db, "__semantic_probe__",
                        json.loads(historical[0]["payload"]),
                        sentence_encoder(), limit=1,
                    )
                    S.historical_rag_test_result = bool(
                        case and case[0]["case"] == historical[0]["id"]
                    )
                    if S.historical_rag_test_result:
                        st.success("Historical semantic retrieval returned a cited source.")
                        st.dataframe(case, hide_index=True)
                    else:
                        st.error("No historical source was retrieved.")
                except Exception as exc:
                    db.c.rollback()
                    S.historical_rag_test_result = False
                    code = getattr(exc, "sqlstate", None) or type(exc).__name__
                    st.error("Historical semantic retrieval failed (" + code + ").")
    else:
        st.info("Supabase checks are not run while using SQLite.")
    smtp_config = {
        "SMTP_HOST": setting("SMTP_HOST"),
        "SMTP_PORT": setting("SMTP_PORT", "587"),
        "SMTP_USER": setting("SMTP_USER"),
        "SMTP_PASSWORD": setting("SMTP_PASSWORD"),
    }
    if st.button("Test SMTP connection (does not send email)"):
        try:
            verify_smtp(smtp_config)
        except Exception as exc:
            if isinstance(exc, (ValueError, ConnectionError)):
                st.error(str(exc))
            else:
                code = getattr(exc, "smtp_code", None) or type(exc).__name__
                st.error("SMTP verification failed (" + str(code) + "). Check Gmail SMTP settings.")
        else:
            st.success("Gmail SMTP authentication passed. No email was sent.")
    if st.button("Send test email to configured Gmail account"):
        try:
                send_smtp_test(smtp_config)
        except Exception as exc:
                if isinstance(exc, (ValueError, ConnectionError)):
                    st.error("Test email was not accepted. " + str(exc))
                else:
                    code = getattr(exc, "smtp_code", None) or type(exc).__name__
                    st.error("Test email was not accepted (" + str(code) + ").")
        else:
                st.success("Test email accepted by Gmail SMTP. Check inbox/spam; no supplier was contacted.")
    if st.button("Run checks",type="primary"):
        results=diagnostics()
        results["Storage connection"] = health["connected"]
        if db.pg:
            results["Supabase core tables"] = health["tables_ready"]
            results["pgvector extension"] = health["pgvector_extension"]
            results["pgvector semantic table"] = health["semantic_table"]
        st.subheader(f"{sum(results.values())} / {len(results)} checks passed")
        st.caption("These check program logic, not expert agreement.")
        if "semantic_test_result" in S:
            results["Live semantic retrieval"] = S.semantic_test_result
        if "historical_rag_test_result" in S:
            results["Historical semantic retrieval"] = S.historical_rag_test_result
        if key:
            info={}
            result=extract("PO-109 from Indus Loom. All five thousand metres of cotton twill will arrive one week late.",key,model,info)
            results["Live Groq extraction"]=result==("PO-109",7,5000,True) and info.get("po")=="PO-109"
            st.write("Extraction result",result[:3])
            explanation=groq(key,model,"Write a short JSON explanation under the key explanation.","Delivery requires confirmation.")
            results["Live Groq explanation"]=bool(explanation.get("explanation"))
        else:st.warning("Groq checks skipped. Set GROQ_API_KEY.")
        table=pd.DataFrame([{"Check":k,"Result":"PASS" if v else "FAIL"} for k,v in results.items()])
        if not all(results.values()):st.error("A check failed. Review the results below.")
        st.dataframe(table.sort_values("Result"),hide_index=True)
        st.download_button("Download results",table.to_csv(index=False),"checks.csv")
    st.stop()


def newbtn():
    if st.button(
        "Report disruption", icon=":material/add:", type="primary", width="stretch"
    ):
        go("Report")


def queue(items):
    if not items:
        st.info("No cases in this view.")
        return
    with st.container(border=True, key="queue"):
        widths = [3, 2, 1.5, 1.6, 1.4, 1]
        for col, h in zip(
            st.columns(widths),
            ["Material / Case", "Supplier", "Shortfall", "Stockout", "Status", ""],
        ):
            col.caption(h)
        for c in items:
            b = c["b"]
            st.divider()
            vals = [
                f"<strong>{e(b['material'])}</strong><br><span class=small>{c['id']} · {b['po']}</span>",
                e(b["vendor"]),
                f"{b['gap']:,} {b['unit']}",
                day(b["cut"])[:6] if b["gap"] else "—",
                badge(c["status"]),
            ]
            cols = st.columns(widths, vertical_alignment="center")
            for col, v in zip(cols, vals):
                col.html("<div class=row>" + v + "</div>")
            if cols[-1].button("View", key=c["id"]):
                go("Case", c["id"])


if S.page in ["Overview", "Disruptions", "Approvals"]:
    a, bcol = st.columns([4, 1], vertical_alignment="center")
    with a:
        head(
            "Supply overview" if S.page == "Overview" else S.page, "Textiles & garments"
        )
    with bcol:
        newbtn()
    review = [c for c in cases if c["status"] == "Review"]
    esc = [c for c in cases if c["status"] == "Escalated"]
    from projects import ledger
    portfolio=ledger(db)
    if portfolio:
        pending=sum(x["state"]=="Review" for x in portfolio.values())
        tracking=sum(x["state"]=="Tracking" for x in portfolio.values())
        urgent=sum(x["state"] in ("At risk","Escalated") for x in portfolio.values())
        if st.button(f"Production projects · {pending} pending approval · {tracking} tracking · {urgent} need attention"):
            go("Production projects")
    if S.page == "Overview":
        tiles(
            [
                ("Open disruptions", len(review) + len(esc), "Across purchase orders"),
                ("Pending approval", len(review), "Recovery plans ready"),
                ("Escalated", len(esc), "Manager action required"),
                (
                    "Approved",
                    sum(c["status"] == "Approved" for c in cases),
                    "Purchasing decisions",
                ),
            ]
        )
        st.subheader("Action queue")
        queue(sorted(review + esc, key=lambda c: c["b"]["cut"]))
        st.subheader("Material coverage")
        st.caption(
            "Current stock at daily usage • 10-day scale • inbound deliveries excluded"
        )
        with st.container(border=True):
            for r in db.rows("select * from ss_items order by stock*1.0/usage_day"):
                n = r["stock"] / r["usage_day"]
                color = "#c17b40" if n < 4 else "#319581"
                st.html(
                    f"""<div style="display:grid;grid-template-columns:32% 1fr 18%;align-items:center;font-size:14px">{r['material']}<div style="background:#e4ebe8;height:8px;border-radius:8px"><div style="background:{color};width:{min(n*10,100)}%;height:8px;border-radius:8px"></div></div><span style="text-align:right">{n:g} days</span></div>"""
                )
    else:
        status = (
            st.selectbox(
                "Filter status",
                [
                    "All",
                    "Review",
                    "Escalated",
                    "Approved",
                    "Rejected",
                    "Monitor",
                    "Resolved",
                ],
            )
            if S.page == "Disruptions"
            else "Review"
        )
        queue([c for c in cases if status == "All" or c["status"] == status])
elif S.page == "Report":
    head("Report disruption", "New case")
    orders = {
        r["po"]: r
        for r in db.rows("select * from ss_orders join ss_items using(sku) order by po")
    }
    po = st.selectbox(
        "Purchase order",
        sorted(orders, reverse=True),
        format_func=lambda k: f"{k}  /  {orders[k]['material']}  /  {orders[k]['vendor']}",
    )
    o = orders[po]
    st.caption(f"Original receipt • {o['qty']:,} {o['unit']} due {day(o['due'])}")
    origin = st.radio(
        "Source", ["WhatsApp", "Email", "Call summary", "Manual"], horizontal=True
    )
    msg = st.text_area(
        "Supplier notice • remove personal details before AI analysis",
        f"{po}: Our {o['qty']:,} {o['unit']} shipment will be delayed by 7 days.",
        key="message" + po,
    )
    token = hashlib.sha256((po + msg).encode()).hexdigest()[:12]
    if st.button("Extract details", icon=":material/text_snippet:"):
        S["start"+token]=time.monotonic()
        info={}
        ref, days, q, live = extract(msg, key, model,info)
        days,q,issues=validate_notice(msg,o,info,days,q)
        S["info"+token]=info
        S["d" + token] = days if days and 0 < days <= 60 else None
        S["q" + token] = q if q and 0 < q <= o["qty"] else None
        S["hint" + token] = (ref, live)
    ref, live = S.get("hint" + token, ("", False))
    info=S.get("info"+token,{})
    if info:
        st.text("Reported supplier: "+str(info.get("supplier") or "Unknown")+" | Material: "+str(info.get("material") or "Unknown")+" | Issue: "+str(info.get("issue") or "Unknown"))
    if ref and ref != po:
        st.error("Order mismatch. Select the order in the message.")
        st.stop()
    detected,_,issues=validate_notice(msg,o,info,None,None)
    if detected and not issues and S.get("d"+token) is None:S["d"+token]=detected
    if issues:
        st.error(" ".join(issues))
        st.stop()
    if "hint" + token in S:
        st.caption(
            "Groq assisted • confirm values below"
            if live
            else "Local extraction • fill missing values manually"
        )
    a, bcol = st.columns(2)
    delay = a.number_input(
        "Additional delay (days)", 1, 60, value=None, key="d" + token
    )
    qty = bcol.number_input(
        "Delayed quantity (" + o["unit"] + ")", 1, o["qty"], value=None, key="q" + token
    )
    if delay:
        st.write("Revised receipt • " + day(delay + o["due"]))
    _,_,issues=validate_notice(msg,o,info,delay,qty)
    if issues:st.error(" ".join(issues))
    weight=st.slider("Cost weight (%)",0,100,60,5)
    st.caption(f"Delivery speed weight: {100-weight}%")
    verified=st.checkbox("I verified the supplier, material, delay and quantity against this order.",key=f"verified{token}{delay}{qty}{weight}")
    conflict = next(
        (
            c
            for c in cases
            if c["po"] == po
            and c["status"] in ["Review", "Escalated", "Approved", "Monitor"]
        ),
        None,
    )
    if conflict:
        st.warning(
            "This order already has a case. Review it before logging another disruption."
        )
        if st.button("Open " + conflict["id"]):
            go("Case", conflict["id"])
    elif st.button("Confirm and analyse", type="primary", disabled=not (delay and qty and verified and not issues)):
        started=time.monotonic()
        body = analyse(db, po, delay, qty,weight)
        body["calculation_ms"]=round(1000*(time.monotonic()-started),2)
        if "start"+token in S:
            body["elapsed_seconds"]=round(time.monotonic()-S["start"+token],2)
        body["intake"]="Groq assisted" if live else "Manual / local"
        body.update(source=origin, notice_hash=token)
        id = "SS-" + uuid.uuid4().hex[:6].upper()
        db.save(id, 0, body["state"], body, "Confirmed input and analysis", "Manager")
        go("Case", id)
elif S.page == "Case":
    c = db.case(S.id)
    b = c["body"]
    status = c["status"]
    if "elapsed_seconds" in b:
        st.caption(f"Extraction to analysis • {b['elapsed_seconds']} s including manager review • calculation {b['calculation_ms']} ms")
    tag = c["id"] + str(c["version"])
    if st.button("Back to queue", icon=":material/arrow_back:"):
        go("Overview")
    head(b["material"], c["id"] + "   /   " + b["po"])
    st.html(
        badge(status)
        + " &nbsp; "
        + e(b["vendor"])
        + f" · {b['late_qty']:,} {b['unit']} delayed by {b['delay']} days · revised receipt {day(b['due']+b['delay'])}"
    )
    tiles(
        [
            ("Usable stock", f"{b['stock']:,}", b["unit"]),
            (
                "First shortage",
                day(b["cut"])[:6] if b["gap"] else "None",
                "Before daily consumption",
            ),
            ("Emergency need", f"{b['gap']:,}", b["unit"]),
            (
                "Orders at risk",
                len(b["affected"]),
                ", ".join(b["affected"]) or "No orders affected",
            ),
        ]
    )
    st.caption(f"Stock cover: {b['cut']} full days" if b["gap"] else "Stock covers the delay")
    with st.expander("Projected stock balance"):
        st.bar_chart(
            pd.DataFrame(
                {
                    "Date": [day(i)[:6] for i in range(len(b["path"]))],
                    "Balance": b["path"],
                }
            ).set_index("Date"),
            color="#247566",
            height=180,
        )
        st.caption(
            "Daily closing balance, including revised receipt. Negative values represent unmet demand."
        )
    if status == "Monitor":
        st.success("Stock covers this delay. No emergency purchase required.")
        st.stop()
    if status == "Escalated":
        panel(b["reason"], True)
    excluded=b.get("excluded",[])
    if excluded:
        st.text("Excluded after rejection: "+", ".join(excluded)+" • "+b.get("decision_note",""))
    eligible = [r for r in b["offers"] if "score" in r and r["vendor"] not in excluded]
    if eligible:
        best = eligible[0]
        panel(
            f"<b>Recommended · {e(best['vendor'])}</b> &nbsp; {money(best['total'])} for {best['buy']:,} {b['unit']}<br>Arrives {day(best['lead'])} before consumption on {day(b['cut'])}. Highest eligible score at {b['weight']}% cost and {100-b['weight']}% speed."
        )
    if b["offers"]:
        st.subheader("Supplier comparison")
        st.dataframe(
            [
                {
                    "Supplier": r["vendor"],
                    "Capacity": r["capacity"],
                    "Minimum": r["moq"],
                    "Arrival": day(r["lead"])[:6],
                    "Total": money(r["total"]),
                    "Score / exclusion": (
                        "Rejected" if r["vendor"] in excluded else f"{r['score']:.1f} / 100" if "score" in r else r["reason"]
                    ),
                }
                for r in b["offers"]
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "Total includes freight and minimum quantities. Capacity and quote validity checked as of 19 Dec 2026."
        )
    if status == "Escalated":
        if st.button("Recheck supplier list"):
            fresh = analyse(db,b["po"],b["delay"],b["late_qty"],b["weight"])
            fresh.update(excluded=excluded,decision_note=b.get("decision_note",""))
            if fresh["state"]=="Review" and not any("score" in x and x["vendor"] not in excluded for x in fresh["offers"]):
                fresh.update(state="Escalated",reason="No remaining eligible supplier.")
            save(c, fresh["state"], fresh, "Rechecked offers")
        if st.button("Add confirmed supplier"):
            go("Suppliers", c["id"])
        st.subheader("Record confirmed manual supply")
        supplier=st.text_input("Verified supplier",key=tag+"manual")
        count=st.number_input("Confirmed quantity ("+b["unit"]+")",min_value=0,value=0)
        arrival=st.date_input("Confirmed delivery",value=BASE+timedelta(days=b["cut"]))
        cost=st.number_input("Total including freight (PKR)",min_value=0,value=0)
        evidence=st.text_input("Quote reference and confirmation details")
        ready=manual_ok(b,supplier,count,arrival,cost,evidence)
        if not ready:st.caption("Supply must cover the full shortage before stock runs out. Add a supplier, positive cost and at least 8 characters of evidence.")
        if st.button("Record manual resolution",disabled=not ready):
            b["resolution"]=dict(supplier=supplier,quantity=count,arrival=arrival.isoformat(),cost=cost,evidence=evidence)
            save(c,"Resolved",b,"Manager confirmed manual arrangement")
    elif status == "Review":
        st.subheader("Manager review")
        r = st.selectbox(
            "Selected offer",
            eligible,
            index=next(
                (i for i, x in enumerate(eligible) if x == b.get("selected")), 0
            ),
            format_func=lambda x: x["vendor"] + " • " + money(x["total"]),
            key=tag,
        )
        src = retrieve(r, "minimum shipment delivery confirmation")
        if db.pg and setting("VECTOR_SEARCH") == "on":
            try:
                src = vector_terms(db, r, "minimum shipment delivery confirmation", sentence_encoder())
            except Exception:
                db.c.rollback()
                st.caption("Semantic search unavailable • using local text retrieval")
        st.caption("Terms • " + r["id"] + " / " + src)
        with st.expander("Review full source terms"):
            st.text(r["terms"])
        history=past_cases(db,c["id"],b["sku"])
        semantic_history=[]
        if db.pg and setting("VECTOR_SEARCH")=="on":
            try:
                semantic_history=vector_past_cases(
                    db,c["id"],b,sentence_encoder(),limit=3
                )
            except Exception as exc:
                db.c.rollback()
                code=getattr(exc,"sqlstate",None) or type(exc).__name__
                st.caption("Semantic case retrieval unavailable ("+code+"); using exact-material history.")
        if semantic_history:
            st.caption("Semantically similar resolved disruptions • historical reference only")
            st.dataframe(semantic_history,hide_index=True)
        elif history:
            st.caption("Prior decisions for this material • exact-match fallback, not semantic")
            st.dataframe(history,hide_index=True)
        else:
            st.caption("No resolved historical disruptions are available yet.")
        if key and st.button("Explain with Groq"):
            facts=[
                f"{r['vendor']} can cover {r['buy']:,} {b['unit']} with available capacity of {r['capacity']:,} {b['unit']}.",
                f"Arrival on {day(r['lead'])} meets the stock deadline of {day(b['cut'])}.",
                f"The total is {money(r['total'])} including freight. The score is {r['score']:.1f}/100."
            ]
            result=groq(key,model,'Return JSON with explanation as one string: capacity, timing or price. Choose the most relevant verified fact to lead with.',dict(facts=facts,terms=src,previous=history))
            topic=result.get('explanation')
            if topic in ('capacity','timing','price'):
                facts.insert(0,facts.pop(('capacity','timing','price').index(topic)))
            else:st.caption("Using verified facts in default order.")
            st.info(" ".join(facts))
        channels = ["WhatsApp", "Phone", "SMS", "Email", "WhatsApp voice note"]
        channel = st.selectbox(
            "Supplier preference • " + r["channel"],
            channels,
            index=channels.index(r["channel"]),
            key=tag + r["id"],
        )
        lang = st.selectbox(
            "Language",
            ["English", "Roman Urdu", "Urdu"],
            index=["English", "Roman Urdu", "Urdu"].index(r["lang"]),
        )
        amount = f"{r['buy']:,} {b['unit']}"
        arrival = day(r["lead"])
        name = b["material"]
        choices=templates(b,r,lang)
        draftkey=tag+r["id"]+lang+channel
        if key and st.button("Draft with Groq"):
            generated=groq(key,model,'Choose a supplier message for the channel. Return JSON {"explanation":"1"} for the full message or {"explanation":"2"} for the short message. Prefer short for SMS. Return only the number as the explanation string.',dict(channel=channel,full=choices[0],short=choices[1]))
            selection=generated.get("explanation")
            if selection in ("1","2"):
                S[draftkey]=choices[int(selection)-1]
                st.success("Groq selected a verified draft. Review it before approval.")
            else:st.warning("No verified response. Select an approved template below.")
        draft=st.radio("Verified supplier message or call script",choices,key=draftkey)
        internal = f"{c['id']} | {b['po']} | Shortage {b['gap']} {b['unit']} | {r['vendor']} · {amount} · {arrival} · {money(r['total'])}"
        st.caption("Internal update • " + internal)
        st.text(f"Purchase request preview | {r['vendor']} | {name} | {amount} | {arrival} | {money(r['total'])}")
        if r["buy"]>b["gap"]:st.warning("Minimum order exceeds the shortage. Review excess before approval.")
        reason = st.text_input(
            "Reason for rejection or change of offer / channel", key="reason" + tag
        )
        changed = r != best or channel != r["channel"]
        b.update(
            selected=r,
            channel=channel,
            language=lang,
            draft=draft,
            internal=internal,
            decision_note=reason,
        )
        a, bc = st.columns(2)
        if a.button(
            "Approve purchase request",
            type="primary",
            disabled=not draft.strip() or (changed and not reason.strip()),
        ):
            fresh = analyse(db,b["po"],b["delay"],b["late_qty"],b["weight"])
            fresh.update({k:b[k] for k in ("excluded","source","notice_hash","intake","elapsed_seconds","calculation_ms") if k in b})
            if fresh["state"]=="Review" and not any("score" in x and x["vendor"] not in excluded for x in fresh["offers"]):
                fresh.update(state="Escalated",reason="No remaining eligible supplier.")
            if fresh["offers"] != b["offers"] or b["gap"] != fresh["gap"]:
                save(c, fresh["state"], fresh, "Terms changed • review again")
            if not approval_ok(db,b):
                save(c,fresh["state"],fresh,"Review changed data")
            save(c, "Approved", b, "Approved draft")
        if bc.button("Reject", disabled=not reason.strip()):
            b["excluded"]=excluded+[r["vendor"]]
            remaining=[x for x in eligible if x["vendor"]!=r["vendor"]]
            if not remaining:
                b["reason"]="All available suppliers rejected. Arrange an alternative."
            save(c,"Review" if remaining else "Escalated",b,"Rejected "+r["vendor"]+" • "+reason)
    elif status == "Approved":
        st.subheader("Approved purchase request")
        st.text(b["internal"])
        st.text(b["channel"] + " • " + b["draft"])
        if not b.get("simulation") and not approval_ok(db,b):
            st.error("The quote or draft needs fresh approval. Download and handoff blocked.")
            if st.button("Recheck and reopen"):
                fresh=analyse(db,b["po"],b["delay"],b["late_qty"],b["weight"])
                save(c,fresh["state"],fresh,"Approval expired")
            st.stop()
        if b.get("simulation"):
            st.success("Simulation recorded. No message was sent.")
        else:
            st.download_button(
                "Download purchase request",
                f"PURCHASE REQUEST • {c['id']}\n{b['material']}\n{b['internal']}\n{b['draft']}",
                c["id"] + ".txt",
            )
            if not S.get("sandbox") and b["channel"] in ("WhatsApp","Email","SMS"):
                from urllib.parse import quote
                text=quote(b["draft"],safe="")
                if b["channel"]=="WhatsApp":
                    st.link_button("Open WhatsApp draft","https://wa.me/?text="+text)
                elif b["channel"]=="Email":
                    st.link_button("Open email draft","mailto:?subject=Supply%20confirmation&body="+text)
                else:
                    st.link_button("Open SMS draft","sms:?body="+text)
            st.caption("Verify the recipient before sending. No automatic delivery. For calls and voice notes, use the approved script.")
            if not b.get("handoff"):
                if not S.get("sandbox") and st.button("Record manual handoff"):
                    b["handoff"]=True
                    save(c,"Approved",b,"Manager reported manual handoff • delivery unverified")
                recipient = st.text_input(
                    "Verified supplier recipient",
                    value=b.get("recipient",""),
                    key="recipient-"+c["id"],
                    disabled=S.get("sandbox",False),
                )
                if recipient:
                    b["recipient"]=recipient.strip()
                if not S.get("sandbox") and recipient and st.button("Send approved communication"):
                    if not approval_ok(db,b):
                        st.error("Approval expired. Recheck the quote before sending.")
                        st.stop()
                    try:
                        result=send_communication(
                            b["channel"], recipient, b["draft"],
                            {
                                "TWILIO_ACCOUNT_SID": setting("TWILIO_ACCOUNT_SID"),
                                "TWILIO_AUTH_TOKEN": setting("TWILIO_AUTH_TOKEN"),
                                "TWILIO_FROM_NUMBER": setting("TWILIO_FROM_NUMBER"),
                                "SMTP_HOST": setting("SMTP_HOST"),
                                "SMTP_PORT": setting("SMTP_PORT"),
                                "SMTP_USER": setting("SMTP_USER"),
                                "SMTP_PASSWORD": setting("SMTP_PASSWORD"),
                                "SMTP_FROM": setting("SMTP_FROM"),
                            },
                        )
                    except Exception as exc:
                        st.error("Communication not sent. " + str(exc))
                        st.stop()
                    b["handoff"]=True
                    b["delivery"]=result
                    save(c,"Approved",b,"Approved communication sent • "+result["provider"])
            else:
                st.success("Manual handoff recorded • delivery unverified")
                st.stop()
            if st.button("Simulate handoff", type="primary"):
                try: db.release(c["id"], c["version"])
                except ValueError: st.warning("Approval expired. Refresh the case.");st.stop()
                st.rerun()
            if st.button("Reopen for editing • void approval"):
                save(c, "Review", b, "Approval revoked")
    else:
        st.write(b.get("resolution") or b.get("decision_note"))
elif S.page == "Audit log":
    head("Audit log", "Decision history")
    for row in db.rows("select * from ss_log order by stamp desc,version desc"):
        with st.expander(
            f"{row['case_id']}   /   v{row['version']}   •   {row['event']}   •   {row['stamp'][:19]} UTC"
        ):
            st.write("Actor • " + row["actor"])
            st.json(json.loads(row["snapshot"]), expanded=False)
else:
    head(S.page, "Records")
    if S.page == "Inventory":
        from projects import resources,ledger
        free,_=resources(db,ledger(db),None)
        st.dataframe([dict(i,project_reserved=i['stock']-free[i['sku']],available=free[i['sku']]) for i in db.rows("select * from ss_items")],hide_index=True,width="stretch")
        st.caption(
            "Stock and daily use are in the material unit. Use one SKU per case."
        )
    elif S.page == "Orders":
        st.subheader("Incoming purchase orders")
        st.dataframe(
            [dict(r, due=day(r["due"])) for r in db.rows("select * from ss_orders")],
            hide_index=True,
            width="stretch",
        )
        st.subheader("Customer demand")
        st.dataframe(
            [
                dict(r, start_day=day(r["start_day"]), end_day=day(r["end_day"] - 1))
                for r in db.rows("select * from ss_demand")
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        skus = [x["sku"] for x in db.rows("select sku from ss_items order by sku")]
        sku = st.selectbox(
            "Material SKU",
            skus,
            index=skus.index(db.case(S.id)["body"]["sku"]) if S.get("id") else 0,
        )
        st.dataframe(
            db.rows("select * from ss_offers where sku=?", sku),
            hide_index=True,
            width="stretch",
        )
        with st.form("offer"):
            st.subheader("Add a confirmed offer")
            vendor = st.text_input("Approved supplier name")
            a, bc, cc = st.columns(3)
            price = a.number_input("Unit price (PKR)", 1, 1000000, 210)
            cap = bc.number_input("Available quantity", 1, 10000000, 3000)
            lead = cc.number_input("Delivery days", 0, 90, 1)
            freight = a.number_input("Freight (PKR)", 0, 1000000, 500)
            moq = bc.number_input("Minimum quantity", 1, 100000, 100)
            valid = cc.number_input("Quote valid for days", 1, 90, 2)
            ch = st.selectbox(
                "Preferred contact",
                ["WhatsApp", "Phone", "Email", "SMS", "WhatsApp voice note"],
            )
            lang = st.selectbox("Preferred language", ["Roman Urdu", "Urdu", "English"])
            terms = st.text_area("Verified terms")
            ok = st.checkbox(
                "I verified the supplier, specification, channel and capacity."
            )
            if st.form_submit_button("Save offer"):
                if ok and vendor.strip() and terms.strip():
                    db.add(
                        "offers",
                        uuid.uuid4().hex[:8],
                        sku,
                        vendor,
                        price,
                        freight,
                        moq,
                        cap,
                        lead,
                        valid,
                        1,
                        ch,
                        lang,
                        terms,
                    )
                    db.c.commit()
                    if S.get("id"):
                        go("Case", S.id)
                    st.rerun()
                else:
                    st.error("Enter supplier and terms, then verify the offer.")
