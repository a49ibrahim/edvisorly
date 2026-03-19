# Data Flow Diagrams

## 1. Transcript → Institution Resolution

How a transcript's school name gets resolved to our institution record:

```mermaid
flowchart TD
    A[Incoming Transcript] --> B[Extract School Info]
    B --> C{Has CEEB/NCES ID?}

    C -->|Yes| D[Exact Lookup by Code]
    C -->|No| E[Normalize Name]

    D --> F{Found?}
    F -->|Yes| G[Return Institution + Version at Transcript Date]
    F -->|No| E

    E --> H[Candidate Retrieval<br/>Trigram Index + State Filter]
    H --> I[Pairwise Scoring<br/>Name + Address + City]

    I --> J{Confidence ≥ 0.90?}
    J -->|Yes| K[Auto-Match → Create Crosswalk]
    K --> G

    J -->|No| L{Confidence ≥ 0.70?}
    L -->|Yes| M[Human Review Queue]
    M -->|Approved| G
    M -->|Rejected| N[Create New Institution<br/>or Flag for Research]

    L -->|No| N

    style A fill:#e1f5fe
    style G fill:#c8e6c9
    style M fill:#fff9c4
    style N fill:#ffcdd2
```

## 2. Partner Data Ingestion Pipeline

How partner feeds flow into the system:

```mermaid
flowchart TD
    P1[Partner A Feed] --> S[Staging Area]
    P2[Partner B Feed] --> S
    P3[NCES Annual Data] --> S
    P4[Manual Edits] --> S

    S --> V[Validation Layer<br/>Schema check, normalize,<br/>de-duplicate]

    V -->|Valid| D[Diff Against Production]
    V -->|Invalid| R[Reject + Alert Feed Owner]

    D --> C{Changes Detected?}
    C -->|No| DONE[No Action]
    C -->|Yes| Q{Conflict?}

    Q -->|No conflict,<br/>high confidence| AUTO[Auto-Apply]
    Q -->|Conflict or<br/>low confidence| REV[Review Queue]

    AUTO --> PROD[(Production Tables)]
    REV -->|Steward Approved| PROD
    REV -->|Rejected| ARCHIVE[Archive + Log Reason]

    PROD --> LOG[Change Log]
    PROD --> WH[(Data Warehouse<br/>CDC / Incremental Load)]

    style P1 fill:#e1f5fe
    style P2 fill:#e1f5fe
    style P3 fill:#e1f5fe
    style P4 fill:#fff9c4
    style PROD fill:#c8e6c9
    style WH fill:#e8eaf6
```

## 3. Lifecycle Event: School Merge

How a merge is modeled when School A + School B → School C:

```mermaid
flowchart LR
    subgraph Before Merge
        A[School A<br/>institution_id: aaa<br/>is_active: true]
        B[School B<br/>institution_id: bbb<br/>is_active: true]
    end

    subgraph Event
        E[institution_event<br/>type: merge<br/>date: 2022-07-01]
    end

    subgraph After Merge
        C[School C<br/>institution_id: ccc<br/>is_active: true]
        A2[School A<br/>institution_id: aaa<br/>is_active: false]
        B2[School B<br/>institution_id: bbb<br/>is_active: false]
    end

    A -->|predecessor| E
    B -->|predecessor| E
    E -->|successor| C

    style A fill:#ffcdd2
    style B fill:#ffcdd2
    style C fill:#c8e6c9
    style E fill:#fff9c4
```

## 4. Data Warehouse Star Schema

How the OLTP model maps to an analytics-friendly star schema:

```mermaid
erDiagram
    DIM_INSTITUTION {
        uuid institution_key PK
        uuid institution_id
        text name
        text institution_type
        text city
        text state
        text zip
        text district_name
        date valid_from
        date valid_to
        boolean is_current
    }

    FACT_SCHOOL_YEAR {
        uuid fact_key PK
        uuid institution_key FK
        text school_year
        int total_enrollment
        text[] ap_courses_offered
        jsonb demographics
    }

    BRIDGE_PARTNER_CROSSWALK {
        uuid crosswalk_key PK
        uuid institution_key FK
        uuid partner_key FK
        text partner_code
        numeric confidence
        text match_method
    }

    DIM_PARTNER {
        uuid partner_key PK
        text partner_name
    }

    DIM_INSTITUTION ||--o{ FACT_SCHOOL_YEAR : "measures"
    DIM_INSTITUTION ||--o{ BRIDGE_PARTNER_CROSSWALK : "mapped"
    DIM_PARTNER ||--o{ BRIDGE_PARTNER_CROSSWALK : "provides"
```
