# Process and Governance

## The Challenge

In a large organization, institutional data can be updated by:
- Automated partner feeds (daily/weekly)
- Internal systems (transcript processing, OCR pipelines)
- Manual edits (ops team, data stewards)
- Bulk imports (NCES annual data refresh)

Without governance, data quality degrades through conflicting edits, stale records, and unreviewed matches.

## Proposed Governance Framework

### 1. Data Stewardship

**Assign clear ownership:**
- Designate a **Data Steward** role responsible for institutional data quality
- Each partner feed has a named **Feed Owner** who monitors ingestion health
- Crosswalk approvals require sign-off from a steward (not the submitter)

**Why:** Diffuse ownership leads to "someone else will fix it" — a named owner creates accountability.

### 2. Change Control Process

```
Source (partner, manual, NCES)
    │
    ▼
┌───────────────┐
│ Ingestion     │  Validate schema, normalize, de-duplicate
│ Pipeline      │
└──────┬────────┘
       │
       ▼
┌───────────────┐
│ Staging       │  Changes land in a staging area, NOT production
│ Area          │  Diff computed against current production data
└──────┬────────┘
       │
       ▼
┌───────────────┐
│ Review Queue  │  Auto-approve: high-confidence, no conflicts
│               │  Manual review: conflicts, low confidence, new schools
└──────┬────────┘
       │
       ▼
┌───────────────┐
│ Production    │  Approved changes applied atomically
│ + Audit Log   │  Full change_log entry with source, user, timestamp
└───────────────┘
```

**Key rules:**
- No direct writes to production tables from external systems
- All changes flow through the staging → review → apply pipeline
- Conflicting updates (two sources disagree on a name) are flagged, not silently overwritten

### 3. Automated Quality Checks

Run on a schedule (daily or per-ingestion):

| Check | Description | Action |
|---|---|---|
| **Orphan detection** | Institutions with no versions or no active crosswalks | Flag for steward review |
| **Duplicate detection** | High-similarity institution pairs (trigram score > 0.85) | Merge candidate queue |
| **Temporal gaps** | `valid_to` of one version ≠ `valid_from` of next | Auto-flag for correction |
| **Stale crosswalks** | Partner crosswalks not updated in > 12 months | Alert feed owner |
| **Confidence drift** | Average match confidence dropping over time for a partner | Investigate partner data quality |

### 4. Periodic Review Cadence

| Cadence | Activity |
|---|---|
| **Weekly** | Review and clear the human review queue for crosswalk matches |
| **Monthly** | Data steward reviews flagged duplicates and orphans |
| **Quarterly** | Audit a random sample of auto-approved crosswalks (spot-check accuracy) |
| **Annually** | Reconcile against NCES School Directory (authoritative federal source); update closed/merged schools |

### 5. Partner Onboarding Checklist

When onboarding a new data partner:

1. **Schema mapping** — document how the partner's fields map to our schema
2. **Identifier inventory** — does the partner use CEEB? NCES? Their own codes?
3. **Historical coverage** — how far back does their data go?
4. **Baseline crosswalk** — run initial match against our institution table, manually review all results
5. **Monitoring setup** — configure alerts for feed failures, schema changes, volume anomalies
6. **SLA agreement** — expected update frequency, data correction turnaround

### 6. Access Control

| Role | Can do | Cannot do |
|---|---|---|
| **Partner feed (service account)** | Write to staging tables | Write to production directly |
| **Ops team** | Propose manual edits, approve crosswalks | Delete institutions, modify audit log |
| **Data steward** | Approve/reject all changes, merge institutions | Modify audit log |
| **Admin** | Full access including schema changes | — |

### 7. Incident Response

When a data quality issue is discovered (e.g. students matched to wrong school):

1. **Quarantine** — mark affected crosswalks as `rejected`, preventing downstream use
2. **Scope** — query `change_log` to find all records affected by the bad data source
3. **Remediate** — correct records, re-run matching if needed
4. **Postmortem** — document root cause, add automated check to prevent recurrence
