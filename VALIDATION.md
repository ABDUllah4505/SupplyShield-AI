# Demo verification record
Live practice test on 20 December 2026, using the fixed sample clock. No real purchase or external communication.

| Check | Observed |
| --- | --- |
| Create 2,000-unit sample | PKR 287,500 initial review |
| Groq plus deterministic rules | Manager confirmed Safa exclusion and PKR 300,000 cap |
| Revised plan | PKR 256,500, a PKR 31,000 difference between sample proposals, not realized savings |
| Execution after approval | Two distinct requests with PDF controls |
| Simulated schedule | Both orders moved from Approved to Contacted |

See test-run.txt and results.csv for local verification. Partial receipt, rollback on stale approval, automated reminder deduplication, stock allocation and PDF byte generation are software checks. Expert agreement, human review times and production acceptance remain unmeasured. Do not present sample outcomes as business results.

## PRD walkthrough
- Section 7 items 1–2. Show the supplier notice, extracted fields, manager verification and projected stock chart on PO-109.
- Items 3–4. Show cost and speed weights, eligibility reasons, terms and prior decisions. Confirm any generated wording against the structured data.
- Items 5–6. Review supplier draft, internal note and purchase request. Show rejection and a new recommendation before approval.
- Items 7–8. Demonstrate a simulated handoff, then Audit log. For production projects use Operations, Activity.
- Section 8. Check the current database indicator. A Supabase account connection alone does not prove deployed persistence. Report SQLite and TF-IDF unless live Postgres and semantic retrieval are independently confirmed. Production planning is an extension to the disruption MVP.

## Independent assessment
Give only evaluation/expert.csv and evaluation/offers.csv to an independent procurement reviewer. Each row begins on day zero. Select one eligible supplier by exact name, Monitor if there is no shortage, or Escalated if no supplier meets the deadline, minimum, capacity and specification. Lead time must not exceed the first shortage day. Price includes the larger of shortage and minimum, multiplied by unit price, plus freight. Cost weight is a percent. The balance is speed. The 52 synthetic cases include 30 supplier choices and 22 controls. Keep predictions.csv hidden until the reviewer returns the sheet. Run python score.py completed.csv from this directory. Only the 30 supplier choices count toward agreement. They reuse sample orders at different weights. The local timing column excludes Groq, manager and network time.
