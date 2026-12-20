# SupplyShield AI – Supply Disruption Response Agent

Single-manager hackathon prototype for textiles and garments. All names, quotations and quantities are synthetic. Dates are anchored to 19 Dec 2026. Use a private machine. No real messages, payments or purchase orders are sent.

## Windows quick start

1. Install 64-bit Python 3.12 from python.org with the launcher. Extract the complete ZIP.
2. Double-click Start_Windows.bat. The first run downloads dependencies. Leave the window open. If needed visit http://127.0.0.1:8501. Stop with Ctrl+C.
3. To launch manually from inside the folder run the following commands with Python 3.12.

    python -m pip install -r requirements.txt
    python -m streamlit run app.py

## Two-minute walkthrough

* Overview → Report disruption → leave PO-109 selected. Extract details, verify 7 days and 5,000 m, then Confirm and analyse. One active incident per order. The unreported PO-108 also supports a no-shortage test.
* The original shipment was due today. Four days of stock cover leaves a gap of 1,500 m. The late and undersized offers are excluded. Atlas Weaves costs PKR 360,000, saving PKR 15,000 against Safa. Review source terms and choose the preferred channel. Edit, approve, download and simulate handoff. Audit log shows the version history. Simulated handoff is not proof of delivery.
* SS-403 has no listed supplier. Add an offer for LN (at least 900 m within 2 days), give verified sample terms, save and recheck. SS-402 shows insufficient capacity. Record a manual resolution only with evidence.
* The local SQLite file supply.db is created on first run. Stop the app and rename that file to archive a run and start a fresh demo. Do not reset a shared database this way.

## Optional connections

Copy .streamlit/secrets.example.toml to .streamlit/secrets.toml, uncomment the settings you use and restart. Keep secrets private. Leave settings absent for local-only mode.

- GROQ_API_KEY enables structured extraction and the Explain with Groq button. Set GROQ_MODEL to an available JSON-capable chat model. Extraction sends the notice to Groq. Explanation sends selected terms. Use redacted sample data only. The no-key fallback uses patterns for days and quantities plus manual entry. Review the extracted fields and explanation before relying on them. Localized supplier drafts are deterministic templates.
- DATABASE_URL enables PostgreSQL instead of SQLite. Use a dedicated Supabase demo project, a restricted role able to create its own supplyshield schema, and no public API access to that schema. Enable MIGRATE_DATABASE = "on" to initialize relational tables. Prefer the session pooler; transaction-pooler connections are supported for qualified relational table queries but may not preserve session settings. No automatic data migration.
- Optional semantic retrieval requires pgvector enabled in Supabase, sentence-transformers installed, model download and VECTOR_SEARCH = "on" in secrets. Uses MiniLM and pgvector to retrieve supplier terms and resolved disruption cases with case IDs as source references. Historical results are advisory only; approved structured records remain authoritative. System checks report whether the extension and embedding table are ready. Default lightweight retrieval uses local TF-IDF for supplier terms and exact-material history.
- Optional daily manager-only monitoring runs from GitHub Actions at 09:00 PKT. Enable the database migration first so `ss_monitor_alerts` exists. In the Supabase SQL editor, create a restricted worker role (replace the placeholder with a new strong password and never commit/share it):

  ```sql
  CREATE ROLE supplyshield_monitor LOGIN PASSWORD 'REPLACE_WITH_A_NEW_STRONG_PASSWORD';
  GRANT USAGE ON SCHEMA supplyshield TO supplyshield_monitor;
  GRANT SELECT ON TABLE supplyshield.ss_projects, supplyshield.ss_monitor_alerts TO supplyshield_monitor;
  GRANT INSERT ON TABLE supplyshield.ss_monitor_alerts TO supplyshield_monitor;
  ```

  Add `MONITOR_DATABASE_URL` using that role, plus `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, and optionally `SMTP_FROM` and `MONITOR_ALERT_EMAIL` in GitHub Actions Secrets. Use a rotated database credential. The schedule stays disabled unless `MONITORING_ENABLED` is explicitly set to `true`; workflow dispatch can test it manually. The worker only emails the manager about due/overdue orders; it never contacts suppliers or changes purchase orders. The schedule is 09:00 Pakistan time.
- MANAGER_PASSWORD enables a shared demo login. No individual identity management. Keep this version local. Before any public deployment add per-user roles, database policies, protected logs, API rate limits and backups.

## Team handoff

See Architecture.md and schema.sql. Run python tests.py for local checks. These checks are not formal acceptance or evidence of live cloud integration. Windows launcher and live integrations require separate validation. The dataset is a snapshot. Approved requests do not replenish inventory or reserve capacity. Do not treat synthetic approvals as orders.
