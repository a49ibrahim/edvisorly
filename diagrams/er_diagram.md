# Entity-Relationship Diagram

```mermaid
erDiagram
    INSTITUTION {
        uuid institution_id PK
        text institution_type
        text canonical_name
        text nces_id UK
        text ceeb_code
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    INSTITUTION_VERSION {
        uuid version_id PK
        uuid institution_id FK
        text name
        text address_line1
        text city
        char state
        text zip
        text district_name
        date valid_from
        date valid_to
        text source
    }

    INSTITUTION_EVENT {
        uuid event_id PK
        text event_type
        date event_date
        text description
        text source
    }

    INSTITUTION_EVENT_MEMBER {
        uuid event_id FK
        uuid institution_id FK
        text role
    }

    PARTNER {
        uuid partner_id PK
        text partner_name UK
        text description
    }

    PARTNER_CROSSWALK {
        uuid crosswalk_id PK
        uuid partner_id FK
        uuid institution_id FK
        text partner_institution_code
        text partner_institution_name
        numeric confidence_score
        text match_method
        text review_status
        text reviewed_by
        date valid_from
        date valid_to
    }

    SCHOOL_YEAR_REPORT {
        uuid report_id PK
        uuid institution_id FK
        text school_year
        int total_enrollment
        text[] ap_courses_offered
        jsonb demographics_json
        text source
    }

    CHANGE_LOG {
        bigint log_id PK
        text table_name
        uuid record_id
        text action
        text changed_by
        jsonb old_values
        jsonb new_values
        timestamptz created_at
    }

    INSTITUTION ||--o{ INSTITUTION_VERSION : "has versions"
    INSTITUTION ||--o{ INSTITUTION_EVENT_MEMBER : "participates in"
    INSTITUTION_EVENT ||--o{ INSTITUTION_EVENT_MEMBER : "involves"
    INSTITUTION ||--o{ PARTNER_CROSSWALK : "mapped by"
    PARTNER ||--o{ PARTNER_CROSSWALK : "provides"
    INSTITUTION ||--o{ SCHOOL_YEAR_REPORT : "has reports"
```

## How to Read This

- **INSTITUTION** is the permanent identity — one row per school, never deleted
- **INSTITUTION_VERSION** tracks what the school looked like during each time period (SCD Type 2 pattern)
- **INSTITUTION_EVENT** + **INSTITUTION_EVENT_MEMBER** model lifecycle changes (renames, merges, closures) as a many-to-many relationship
- **PARTNER_CROSSWALK** maps each partner's identifier/name to our institution, with confidence scoring
- **SCHOOL_YEAR_REPORT** attaches per-year statistics to the institution
- **CHANGE_LOG** provides full audit trail across all tables
