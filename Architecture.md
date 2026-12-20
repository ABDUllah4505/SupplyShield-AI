# Architecture and data

## Runtime

Streamlit renders the work queue, intake, case review, approvals, inventory, offers, orders and audit log. app.py owns the screens and session state. core.py contains the data adapter, seed generator, impact model, ranking, retrieval and Groq client. style.css defines the interface. schema.sql creates the relational tables. No browser-side API keys.

## Decision flow

1. Select a purchase order. Parse a notice using Groq or patterns. Manager validates the number of days and delayed quantity. Call summaries and manual input share the same form.
2. Move only the delayed quantity. For each day include confirmed receipts before demand. Subtract scheduled demand or fallback usage, never both. Record the largest negative balance through revised receipt and the first deficit day. Incoming on that day is allowed before use.
3. Require specification match, unexpired offer, capacity for max(shortfall, minimum order) and on-time arrival. Total cost includes freight. For each factor use (max - value)/(max - min), or 1 for constant values. Multiply by 60 for cost and 40 for speed. Sort by score descending, then lead time, total and ID ascending.
4. No gap → Monitor. No eligible offer → Escalated → recheck or manual resolution. Eligible offer → Review → Approved or Rejected. Changes require a new approval. Handoff only on an approved version, once. Version checks prevent stale updates.
5. The app records case updates and log snapshots in one transaction. Logs are local demo records, not tamper-proof. A failed Groq call falls back to manual entry or retrieved terms.

## Data dictionary

| Table | Grain and links |
|---|---|
| ss_items | SKU, specification label, unit, opening stock and daily usage |
| ss_orders | Purchase order line linked to SKU, original supplier, quantity and due day |
| ss_demand | Customer order by SKU with daily usage over [start, end) |
| ss_offers | Supplier offer by SKU, minimum quantity, capacity, price, freight, lead time, validity, channel, language and terms |
| ss_cases | Case per incident, PO reference, status, version, JSON decision snapshot |
| ss_log | Case ID + version, role, event, UTC timestamp and snapshot |
| ss_chunks | Optional PostgreSQL vector index by supplier offer or historical case and content hash |
| ss_monitor_alerts | Daily deduplication keys for manager-only due/overdue email digests |

Synthetic data exported in data/ for team review. The app seeds from core.py, not the CSV copies. Day zero is 19 Dec 2026. Prices are whole PKR. Inventory and supplier fields are embedded in items and offers to keep the prototype small. Manager must verify real-world supplier contact details outside this demo. No demand forecasting, multi-supplier split or ERP synchronization.

When enabled, semantic retrieval indexes supplier terms and structured summaries of resolved disruption cases. Historical results include case IDs and are advisory only; raw supplier messages and manual evidence are not embedded.

The System checks page can run a temporary synthetic pgvector round-trip when no completed historical case exists. It removes its probe row immediately after verification.

The optional GitHub Actions monitor checks active project orders daily and sends a deduplicated digest to the manager mailbox. It does not update projects or contact suppliers.
