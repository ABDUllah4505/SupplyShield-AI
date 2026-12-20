import unittest, os, tempfile
from core import *
import core
from unittest.mock import patch, Mock
import json
from monitor import due_order_alerts, monitor_error, send_manager_alert, unsent_alerts


class Check(unittest.TestCase):
    def setUp(self):
        os.environ["SS_FILE"] = ":memory:"
        self.db = DB()
        self.db.seed()

    def test_delay(self):
        b = analyse(self.db, "PO-104", 7)
        self.assertEqual((b["cut"], b["gap"], b["offers"][0]["score"]), (4, 1500, 60))

    def test_exclude(self):
        self.assertEqual(
            len([r for r in analyse(self.db, "PO-104", 7)["offers"] if r["reason"]]), 2
        )

    def test_missing(self):
        self.assertEqual(analyse(self.db, "PO-106", 5)["offers"], [])

    def test_escalate(self):
        self.assertEqual(analyse(self.db, "PO-105", 6)["state"], "Escalated")

    def test_incomplete(self):
        self.assertIsNone(extract("delayed", "", "")[1])

    def test_partial(self):
        self.assertEqual(analyse(self.db, "PO-104", 7, 1000)["gap"], 0)

    def test_tie(self):
        self.db.q("update ss_offers set lead=1,price=210 where sku='CJ'")
        self.assertEqual(analyse(self.db, "PO-104", 7)["offers"][0]["id"], "CJ1")

    def test_pref(self):
        self.assertEqual(
            analyse(self.db, "PO-104", 7)["offers"][0]["channel"], "WhatsApp"
        )

    def test_stale(self):
        with self.assertRaises(ValueError):
            self.db.save("SS-401", 2, "Approved", {}, "approve", "test")

    def test_log(self):
        self.assertEqual(len(self.db.rows("select * from ss_log")), 4)

    def test_schema_project_tables(self):
        self.assertTrue(self.db.rows(
            "select name from sqlite_master where type='table' and name='ss_projects'"
        ))
        self.assertTrue(self.db.rows(
            "select name from sqlite_master where type='table' and name='ss_activity'"
        ))

    def test_real_send_requires_recipient_and_config(self):
        with self.assertRaises(ValueError):
            send_communication("SMS", "", "Approved text", {})
        with self.assertRaises(ValueError):
            send_communication("SMS", "+923001234567", "Approved text", {})

    def test_smtp_verification_authenticates_without_sending(self):
        config = {
            "SMTP_HOST": "smtp.example.test",
            "SMTP_PORT": "587",
            "SMTP_USER": "manager@example.test",
            "SMTP_PASSWORD": "app-password",
        }
        with patch("core.smtplib.SMTP") as smtp_factory:
            smtp = smtp_factory.return_value
            result = verify_smtp(config)
        self.assertEqual(result["status"], "authenticated")
        smtp.connect.assert_called_once_with("smtp.example.test", 587)
        smtp.starttls.assert_called_once()
        smtp.login.assert_called_once_with("manager@example.test", "app-password")
        smtp.send_message.assert_not_called()

    def test_smtp_verification_requires_credentials(self):
        with self.assertRaises(ValueError):
            verify_smtp({"SMTP_HOST": "smtp.example.test"})

    def test_smtp_delivery_test_only_targets_configured_manager(self):
        config = {
            "SMTP_HOST": "smtp.example.test",
            "SMTP_PORT": 587,
            "SMTP_USER": "manager@example.test",
            "SMTP_PASSWORD": "app-password",
        }
        with patch("core.smtplib.SMTP") as smtp_factory:
            smtp = smtp_factory.return_value.__enter__.return_value
            result = send_smtp_test(config)
        self.assertEqual(result["status"], "accepted")
        message = smtp.send_message.call_args.args[0]
        self.assertEqual(message["To"], "manager@example.test")
        self.assertEqual(message["Subject"], "SupplyShield SMTP delivery test")
        self.assertIn("No supplier was contacted", message.get_content())

    def test_smtp_disconnect_reports_stage_without_secrets(self):
        with patch("core.smtplib.SMTP") as smtp_factory:
            smtp_factory.return_value.connect.side_effect = smtplib.SMTPServerDisconnected()
            with self.assertRaisesRegex(ConnectionError, "server connection"):
                verify_smtp({
                    "SMTP_HOST": "smtp.example.test",
                    "SMTP_PORT": 587,
                    "SMTP_USER": "manager@example.test",
                    "SMTP_PASSWORD": "never-display-this",
                })

    def test_database_health_reports_local_schema(self):
        health = database_health(self.db)
        self.assertEqual(health["backend"], "SQLite")
        self.assertTrue(health["tables_ready"])
        self.assertEqual(health["missing_tables"], [])

    def test_postgres_queries_qualify_app_tables(self):
        class FakeConnection:
            def execute(self, statement, params):
                self.statement = statement
                self.params = params
                return statement

        db = object.__new__(DB)
        db.pg = True
        db.c = FakeConnection()
        db.q("SELECT * FROM ss_cases WHERE id=?", "case")
        self.assertEqual(
            db.c.statement,
            "SELECT * FROM supplyshield.ss_cases WHERE id=%s",
        )
        db.q("SELECT table_name FROM information_schema.tables WHERE table_name='ss_chunks'")
        self.assertIn("table_name='ss_chunks'", db.c.statement)
        db.q("CREATE TABLE IF NOT EXISTS ss_chunks (id TEXT)")
        self.assertEqual(
            db.c.statement,
            "CREATE TABLE IF NOT EXISTS supplyshield.ss_chunks (id TEXT)",
        )

    def test_semantic_case_history_has_cited_structured_source(self):
        body = analyse(self.db, "PO-104", 7)
        body["selected"] = {"vendor": "Safa Textiles"}
        body["resolution"] = {
            "supplier": "Safa Textiles",
            "quantity": 1500,
            "arrival": "2026-12-24",
            "cost": 250000,
            "evidence": "private supplier contact details",
        }
        self.db.add(
            "cases", "SS-HISTORY", body["po"], "Resolved", 1,
            json.dumps(body), now(),
        )
        self.db.c.commit()
        with patch("core._vector_matches") as search:
            search.return_value = [
                {"offer": "case:SS-HISTORY", "distance": 0.12, "chunk": "history"}
            ]
            found = vector_past_cases(
                self.db, "SS-CURRENT", body, object(), limit=3
            )
        self.assertEqual(found[0]["case"], "SS-HISTORY")
        self.assertEqual(found[0]["supplier"], "Safa Textiles")
        documents = search.call_args.args[1]
        self.assertIn("case:SS-HISTORY", documents)
        self.assertIn("shortage 1500", documents["case:SS-HISTORY"])
        self.assertNotIn("private supplier contact details", documents["case:SS-HISTORY"])

    def test_vector_history_probe_cleans_up_temporary_row(self):
        db = Mock()
        with patch(
            "core._vector_matches",
            return_value=[{
                "offer": "case:__rag_probe__:test",
                "distance": 0.0,
                "chunk": "synthetic",
            }],
        ) as search:
            with patch("core.uuid.uuid4") as uuid4:
                uuid4.return_value.hex = "test"
                self.assertTrue(vector_history_probe(db, object()))
        self.assertEqual(
            search.call_args.args[1].keys(),
            {"case:__rag_probe__:test"},
        )
        db.q.assert_called_once_with(
            "DELETE FROM ss_chunks WHERE offer=?", "case:__rag_probe__:test"
        )
        db.c.commit.assert_called_once()

    def test_monitor_alerts_only_active_orders_due_today_or_overdue(self):
        projects = [{
            "id": "PR-1",
            "name": "Sample project",
            "body": {
                "orders": [
                    {"po": "PO-DUE", "vendor": "A", "buy": 100, "received": 20,
                     "arrival": 1, "status": "Confirmed"},
                    {"po": "PO-OVERDUE", "vendor": "B", "buy": 50, "received": 0,
                     "arrival": 0, "status": "Contacted"},
                    {"po": "PO-FUTURE", "vendor": "C", "buy": 60, "received": 0,
                     "arrival": 3, "status": "Confirmed"},
                    {"po": "PO-RECEIVED", "vendor": "D", "buy": 25, "received": 25,
                     "arrival": 0, "status": "Received"},
                ]
            },
        }]
        alerts = due_order_alerts(projects, BASE + timedelta(days=1))
        self.assertEqual({item["po"] for item in alerts}, {"PO-DUE", "PO-OVERDUE"})
        due = next(item for item in alerts if item["po"] == "PO-DUE")
        self.assertEqual((due["severity"], due["remaining"]), ("due today", 80))
        overdue = next(item for item in alerts if item["po"] == "PO-OVERDUE")
        self.assertEqual(overdue["severity"], "overdue")
        self.assertEqual(unsent_alerts(alerts, {due["alert_key"]}), [overdue])

    def test_monitor_digest_only_sends_to_manager(self):
        config = {
            "SMTP_HOST": "smtp.example.test",
            "SMTP_PORT": 587,
            "SMTP_USER": "manager@example.test",
            "SMTP_PASSWORD": "app-password",
        }
        alert = {
            "severity": "overdue",
            "po": "PO-1",
            "project": "Project",
            "supplier": "Supplier",
            "remaining": 10,
            "arrival": "2026-12-19",
        }
        with patch("monitor.smtplib.SMTP") as smtp_factory:
            smtp = smtp_factory.return_value.__enter__.return_value
            self.assertTrue(send_manager_alert(config, "manager@example.test", [alert]))
        message = smtp.send_message.call_args.args[0]
        self.assertEqual(message["To"], "manager@example.test")
        self.assertNotEqual(message["To"], "Supplier")
        self.assertIn("No supplier was contacted", message.get_content())

    def test_monitor_error_reports_sqlstate_without_connection_details(self):
        class DatabaseError(Exception):
            sqlstate = "42501"

        message = str(monitor_error("read project orders", DatabaseError("sensitive")))
        self.assertIn("read project orders", message)
        self.assertIn("42501", message)
        self.assertNotIn("sensitive", message)

    def test_monitor_error_redacts_database_connection_string(self):
        url = "postgresql://monitor:secret@db.example.test:6543/postgres"
        message = str(monitor_error(
            "database connection",
            Exception(f"invalid connection string {url}"),
            url,
        ))
        self.assertIn("[redacted database URL]", message)
        self.assertNotIn("secret", message)


if __name__ == "__main__":
    unittest.main()
