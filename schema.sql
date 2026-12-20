CREATE TABLE IF NOT EXISTS ss_items(sku TEXT PRIMARY KEY, material TEXT, unit TEXT, stock INTEGER, usage_day INTEGER);
CREATE TABLE IF NOT EXISTS ss_orders(po TEXT PRIMARY KEY, sku TEXT REFERENCES ss_items, vendor TEXT, qty INTEGER, due INTEGER);
CREATE TABLE IF NOT EXISTS ss_demand(ref TEXT PRIMARY KEY, sku TEXT REFERENCES ss_items, start_day INTEGER, end_day INTEGER, daily INTEGER);
CREATE TABLE IF NOT EXISTS ss_offers(id TEXT PRIMARY KEY, sku TEXT REFERENCES ss_items, vendor TEXT, price INTEGER, freight INTEGER, moq INTEGER, capacity INTEGER, lead INTEGER, valid_until INTEGER, spec_ok INTEGER, channel TEXT, lang TEXT, terms TEXT);
CREATE TABLE IF NOT EXISTS ss_cases(id TEXT PRIMARY KEY, po TEXT REFERENCES ss_orders, status TEXT, version INTEGER, payload TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS ss_log(id TEXT PRIMARY KEY, case_id TEXT REFERENCES ss_cases, version INTEGER, actor TEXT, event TEXT, stamp TEXT, snapshot TEXT, UNIQUE(case_id,version));
CREATE TABLE IF NOT EXISTS ss_projects(id TEXT PRIMARY KEY, rev INTEGER, body TEXT);
CREATE TABLE IF NOT EXISTS ss_activity(project TEXT, rev INTEGER, stamp TEXT, event TEXT, snapshot TEXT, PRIMARY KEY(project,rev));
CREATE TABLE IF NOT EXISTS ss_monitor_alerts(alert_key TEXT PRIMARY KEY, alert_date TEXT, project TEXT, po TEXT, created TEXT);
