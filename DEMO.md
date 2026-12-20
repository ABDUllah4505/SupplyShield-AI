# SupplyShield AI – Supply Disruption Response Agent

**Manufacturing • Textile and garment procurement**  
[Live Streamlit app](https://supplyshield-ai-dxcljh8b9yywpappfhxcrj.streamlit.app/) · [Setup and walkthrough](TEAM.md) · [Validation](VALIDATION.md)

The [Pak Angels white paper](https://docs.google.com/document/d/1eRHxQ1i0SJ_RVk0WAS32oPBSKALgV-lC/edit) places this use case in Manufacturing, industry 05, priority 5. We apply it to a textile mill. Procurement retains control of supplier commitments.

## Show the disruption first
1. Sign in privately. Select Start practice and Report disruption. Keep PO-109. Select Extract details and verify the seven-day delay and 5,000 metres.
2. Confirm and analyse. Explain why a four-day stock cover leaves a 1,500 m gap. At 60% cost weight Atlas Weaves offers PKR 360,000. Safa is faster at PKR 375,000. The cheaper late or undersized offers are excluded.
3. Review terms and the Roman Urdu draft. Approve and simulate handoff. Show the Audit log. For rejection, use a fresh practice session and reject Atlas with a reason. Reject the remaining supplier to show escalation.
4. Restart practice before the separate production demo in TEAM.md. Reservations change available stock.

## Architecture
Streamlit collects manager decisions. Groq extracts fields and selects verified wording. Python validates reported units, calculates stock movement and scores eligible offers. Retrieval uses stored supplier terms and same-SKU decisions. LangGraph coordinates project material planning, ranking and recovery options. SQLite stores the demo. The application also supports a separately configured PostgreSQL backend. Practice is isolated.

Use only synthetic examples. No payment, ERP connection, background worker or automatic external messaging is enabled. The demo date is fixed. Manual handoff is not proof of delivery. Approval, actual communication and receipt are distinct events.
