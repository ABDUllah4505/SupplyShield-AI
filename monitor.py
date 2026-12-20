"""Scheduled manager-only alerts for due and overdue project purchase orders."""

from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
import hashlib
import json
import os
import re
import smtplib

BASE = date(2026, 12, 19)


def due_order_alerts(projects, today):
    alerts = []
    for project in projects:
        body = project["body"]
        if isinstance(body, str):
            body = json.loads(body)
        for order in body.get("orders", []):
            if order["status"] == "Received":
                continue
            buy = int(order["buy"])
            received = int(order.get("received", 0))
            remaining = buy - received
            if remaining <= 0:
                continue
            arrival = order.get("arrival")
            if isinstance(arrival, bool) or not isinstance(arrival, int):
                raise ValueError("An active purchase order has no valid arrival offset.")
            arrival_date = BASE + timedelta(days=arrival)
            if arrival_date > today:
                continue
            severity = "overdue" if arrival_date < today else "due today"
            key = "|".join(
                (project["id"], order["po"], today.isoformat(), severity)
            )
            alerts.append(
                {
                    "alert_key": hashlib.sha256(key.encode()).hexdigest(),
                    "alert_date": today.isoformat(),
                    "project": project["name"],
                    "po": order["po"],
                    "supplier": order["vendor"],
                    "remaining": remaining,
                    "arrival": arrival_date.isoformat(),
                    "severity": severity,
                }
            )
    return alerts


def unsent_alerts(candidates, sent_keys):
    sent = set(sent_keys)
    return [item for item in candidates if item["alert_key"] not in sent]


def monitor_error(stage, exc, connection_url=""):
    if getattr(exc, "sqlstate", None):
        return RuntimeError(
            f"Monitoring failed during {stage} (PostgreSQL SQLSTATE {exc.sqlstate})."
        )
    detail = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
    if connection_url:
        detail = detail.replace(connection_url, "[redacted database URL]")
    detail = re.sub(
        r"(?i)postgres(?:ql)?://[^\s'\"<>]+",
        "[redacted database URL]",
        detail,
    )
    detail = re.sub(
        r"(?i)(password|passfile)\s*=\s*(?:'[^']*'|\"[^\"]*\"|\S+)",
        r"\1=***",
        detail,
    )
    return RuntimeError(
        f"Monitoring failed during {stage} ({type(exc).__name__}: {detail[:240]})."
    )


def send_manager_alert(config, recipient, alerts):
    if not alerts:
        return False
    host = config["SMTP_HOST"]
    port = int(config.get("SMTP_PORT", "587"))
    user = config["SMTP_USER"]
    password = config["SMTP_PASSWORD"]
    sender = config.get("SMTP_FROM") or user
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = f"SupplyShield monitoring: {len(alerts)} delivery alert(s)"
    lines = [
        "Manager-only alert. No supplier was contacted and no purchase order was changed.",
        "",
    ]
    for item in alerts:
        lines.append(
            f"{item['severity'].title()}: {item['po']} • {item['project']} • "
            f"{item['supplier']} • {item['remaining']} units outstanding • "
            f"scheduled arrival {item['arrival']}"
        )
    message.set_content("\n".join(lines))
    with smtplib.SMTP(host, port, timeout=20) as smtp:
        smtp.starttls()
        smtp.login(user, password)
        smtp.send_message(message)
    return True


def run_monitor(today=None):
    import psycopg
    from psycopg.rows import dict_row

    url = os.environ.get("MONITOR_DATABASE_URL", "").strip()
    required = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
    missing = [key for key in required if not os.environ.get(key, "").strip()]
    if not url or missing:
        raise ValueError("Monitoring secrets are incomplete.")
    recipient = (
        os.environ.get("MONITOR_ALERT_EMAIL", "").strip()
        or os.environ["SMTP_USER"].strip()
    )
    if not recipient:
        raise ValueError("Manager alert recipient is required.")
    today = today or datetime.now(timezone.utc).date()
    config = {
        key: os.environ[key]
        for key in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
        if os.environ.get(key)
    }

    stage = "database connection"
    try:
        with psycopg.connect(url, row_factory=dict_row, prepare_threshold=None) as conn:
            with conn.cursor() as cur:
                stage = "read project orders"
                cur.execute("SELECT id, body FROM supplyshield.ss_projects")
                projects = cur.fetchall()
                candidates = due_order_alerts(projects, today)
                stage = "read alert deduplication records"
                cur.execute(
                    "SELECT alert_key FROM supplyshield.ss_monitor_alerts WHERE alert_date=%s",
                    (today.isoformat(),),
                )
                sent = {row["alert_key"] for row in cur.fetchall()}
                alerts = unsent_alerts(candidates, sent)
            if not alerts:
                print("No new due or overdue manager alerts.")
                return 0

            stage = "send manager digest"
            send_manager_alert(config, recipient, alerts)
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            with conn.cursor() as cur:
                stage = "save alert deduplication records"
                cur.executemany(
                    "INSERT INTO supplyshield.ss_monitor_alerts "
                    "(alert_key, alert_date, project, po, created) "
                    "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (alert_key) DO NOTHING",
                    [
                        (item["alert_key"], item["alert_date"], item["project"], item["po"], stamp)
                        for item in alerts
                    ],
                )
    except psycopg.Error as exc:
        raise monitor_error(stage, exc, url) from None
    except smtplib.SMTPException as exc:
        raise monitor_error(stage, exc) from None
    except (TimeoutError, OSError) as exc:
        raise monitor_error(stage, exc) from None
    print(f"Sent one manager-only digest for {len(alerts)} due/overdue order(s).")
    return len(alerts)


if __name__ == "__main__":
    try:
        run_monitor()
    except Exception as exc:
        print(str(exc) if isinstance(exc, RuntimeError) else f"Monitoring failed ({type(exc).__name__}).")
        raise SystemExit(1) from None
