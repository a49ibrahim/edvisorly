# Design Approach, Tradeoffs, and Matching Strategy

## Core Design Principle

**Separate identity from attributes.** A school's permanent identity (`institution`) is distinct from its time-varying attributes (`institution_version`). This temporal model lets us answer the central question: *"What was this school when this transcript was issued?"*

## Data Model Highlights

### Temporal Versioning

Each `institution_version` row covers a `[valid_from, valid_to)` interval. When a school renames, we close the current version and open a new one — the `institution_id` stays the same. PostgreSQL exclusion constraints prevent overlapping versions for the same institution.

**Why not SCD Type 2 on the institution table itself?**
Keeping versions in a separate table keeps the `institution` table lean (one row per school, fast lookups by NCES/CEEB) while allowing arbitrarily many historical snapshots. It also makes the warehouse-friendly "current snapshot" query trivial: `WHERE valid_to = '9999-12-31'`.

### Lifecycle Events

Events (rename, merge, closure, split) are first-class with a many-to-many relationship to institutions via roles (predecessor, successor, subject). This handles complex scenarios:

| Scenario | Event Type | Members |
|---|---|---|
| School A renames to "New A" | `rename` | A/subject |
| School B + C merge → D | `merge` | B/predecessor, C/predecessor, D/successor |
| School E closes | `closure` | E/subject |
| School F splits → G + H | `split` | F/predecessor, G/successor, H/successor |

This is more flexible than a simple `parent_id` FK, which can't represent merges or splits cleanly.

### Partner Crosswalks

Each partner mapping stores:
- The partner's own identifier and name for the school
- A confidence score (0–1) and match method
- A review status (`pending` → `approved` / `rejected`)
- Optional temporal bounds (some partners change their own codes over time)

**Tradeoff:** We accept some denormalization (storing partner name alongside our mapped institution) because the partner's original name is valuable for debugging mismatches and for re-running match scoring.

### High School vs. Community College

The `institution_type` enum (`high_school`, `community_college`, `combined`) on the core institution record handles dual-enrollment differentiation. For edge cases (e.g. early college high schools), `combined` avoids forcing a false binary.

### School-by-Year Data

`school_year_report` links to the institution and a school year string. Demographic data uses JSONB for flexibility — schema varies widely across sources and years.

### Data Warehouse Considerations

- **`institution_version`** is naturally SCD Type 2 — it can be loaded directly into a warehouse dimension table with `valid_from`/`valid_to` columns.
- **`change_log`** provides a full audit trail for compliance and debugging. In the warehouse, this powers "as-of" queries and data lineage.
- **Materialized views or warehouse tables** can flatten the institution + current version + current crosswalks for fast reporting.
- **Incremental loads**: `updated_at` / `created_at` timestamps on every table support CDC (change data capture) patterns.
- **Star schema mapping**: `institution` + `institution_version` → dimension, `school_year_report` → fact, `partner_crosswalk` → bridge table.

## Handling Inconsistent Partner Data and Noisy Matching

### The Problem

Partner-provided school names are noisy:
- Abbreviation variation: "St." vs "Saint", "H.S." vs "High School", "Mt." vs "Mount"
- OCR errors: "Roos3velt" for "Roosevelt", "Llncoln" for "Lincoln"
- Truncation: "George Washington Carver Sci" for full name
- Missing or wrong addresses, outdated ZIP codes

### Matching Pipeline

```
Raw Partner Data
    │
    ▼
┌──────────────┐
│ 1. Normalize │  lowercase, expand abbreviations, strip punctuation
└──────┬───────┘
       │
       ▼
┌──────────────────┐
│ 2. Candidate     │  trigram index (pg_trgm) + state filter
│    Retrieval     │  → top-N candidates (cheap, high recall)
└──────┬───────────┘
       │
       ▼
┌──────────────────┐
│ 3. Pairwise      │  weighted score:
│    Scoring       │  - name similarity (Jaro-Winkler / token-set ratio)
│                  │  - address similarity
│                  │  - CEEB/NCES exact match (if available)
│                  │  → confidence 0–1
└──────┬───────────┘
       │
       ▼
┌──────────────────┐
│ 4. Threshold     │  ≥ 0.90 → auto-approve
│    + Review      │  0.70–0.90 → human review queue
│                  │  < 0.70 → reject / flag as new
└──────────────────┘
```

### Normalization Rules

| Raw | Normalized |
|---|---|
| St. Mary's H.S. | saint marys high school |
| MT. VERNON SR HIGH | mount vernon senior high school |
| George Washington Carver Sci & Tech | george washington carver science and technology |

### Scoring Weights (Tunable)

| Signal | Weight | Rationale |
|---|---|---|
| Name similarity (token-set ratio) | 0.50 | Most available signal |
| City match | 0.25 | Disambiguates common names |
| State match | 0.15 | Prerequisite filter |
| ZIP proximity | 0.05 | Helps with address noise |
| CEEB/NCES exact match | 0.05 | Bonus when present; exact code match handled separately |

### Why Token-Set Ratio Over Edit Distance?

Standard Levenshtein struggles with reordering ("Lincoln High School" vs "High School, Lincoln") and partial matches. Token-set ratio from `thefuzz` handles both — it compares the intersection and remainder of token sets, which is robust to word reordering and partial names.

### Tradeoffs

| Decision | Tradeoff |
|---|---|
| Trigram index for candidate retrieval | Fast but requires PostgreSQL `pg_trgm` extension; acceptable for most deployments |
| Composite weighted score | Interpretable and tunable, but may underperform ML on large labeled datasets |
| Human review for mid-confidence matches | Higher accuracy, but requires staffing a review queue |
| Auto-approve at 0.90 | Small risk of false positives; mitigated by periodic audits |
| JSONB for demographics | Flexible schema, but loses column-level type safety; acceptable for analytics data |
