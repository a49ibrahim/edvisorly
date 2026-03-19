-- =============================================================================
-- High School Institution Identity & Change Over Time
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 1. Core institution record — the permanent identity of a school
-- ---------------------------------------------------------------------------
CREATE TABLE institution (
    institution_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_type    TEXT NOT NULL CHECK (institution_type IN ('high_school', 'community_college', 'combined')),
    canonical_name      TEXT NOT NULL,          -- current/most-recent name
    nces_id             TEXT UNIQUE,            -- National Center for Education Statistics ID (if known)
    ceeb_code           TEXT,                   -- College Board CEEB / ACT code
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_active           BOOLEAN NOT NULL DEFAULT TRUE   -- FALSE = closed/merged away
);

CREATE INDEX idx_institution_type ON institution(institution_type);
CREATE INDEX idx_institution_nces ON institution(nces_id) WHERE nces_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 2. Time-varying attributes — what the school looked like at a point in time
--    Each row covers a [valid_from, valid_to) half-open interval.
-- ---------------------------------------------------------------------------
CREATE TABLE institution_version (
    version_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id      UUID NOT NULL REFERENCES institution(institution_id),
    name                TEXT NOT NULL,
    address_line1       TEXT,
    address_line2       TEXT,
    city                TEXT,
    state               CHAR(2),
    zip                 TEXT,
    county              TEXT,
    district_name       TEXT,
    phone               TEXT,
    valid_from          DATE NOT NULL,              -- inclusive
    valid_to            DATE DEFAULT '9999-12-31',  -- exclusive; open-ended = far future
    source              TEXT NOT NULL,               -- e.g. 'NCES', 'partner_X', 'manual'
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT no_overlap EXCLUDE USING gist (
        institution_id WITH =,
        daterange(valid_from, valid_to) WITH &&
    )
);

CREATE INDEX idx_version_institution ON institution_version(institution_id);
CREATE INDEX idx_version_name_trgm ON institution_version USING gin (name gin_trgm_ops);
CREATE INDEX idx_version_state ON institution_version(state);

-- ---------------------------------------------------------------------------
-- 3. Lifecycle events — rename, merge, closure, split, reopened
-- ---------------------------------------------------------------------------
CREATE TYPE event_type AS ENUM ('rename', 'merge', 'closure', 'split', 'reopened');

CREATE TABLE institution_event (
    event_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type          event_type NOT NULL,
    event_date          DATE NOT NULL,
    description         TEXT,
    source              TEXT NOT NULL,           -- provenance of the event info
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Many-to-many: which institutions were involved and in what role
CREATE TABLE institution_event_member (
    event_id            UUID NOT NULL REFERENCES institution_event(event_id),
    institution_id      UUID NOT NULL REFERENCES institution(institution_id),
    role                TEXT NOT NULL CHECK (role IN ('predecessor', 'successor', 'subject')),
    PRIMARY KEY (event_id, institution_id, role)
);

-- Example: School A and School B merge into School C
--   event_type = 'merge'
--   members: A/predecessor, B/predecessor, C/successor
--
-- Example: School D renames to School E (same institution_id)
--   event_type = 'rename'
--   members: D/subject  (single institution, new name captured in institution_version)

-- ---------------------------------------------------------------------------
-- 4. Partner crosswalk — mapping partner identifiers to our institution record
-- ---------------------------------------------------------------------------
CREATE TABLE partner (
    partner_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    partner_name        TEXT NOT NULL UNIQUE,
    description         TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE partner_crosswalk (
    crosswalk_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    partner_id          UUID NOT NULL REFERENCES partner(partner_id),
    institution_id      UUID NOT NULL REFERENCES institution(institution_id),
    partner_institution_code  TEXT,              -- partner's own ID for this school
    partner_institution_name  TEXT,              -- name as partner reports it
    confidence_score    NUMERIC(4,3) CHECK (confidence_score BETWEEN 0 AND 1),
    match_method        TEXT NOT NULL CHECK (match_method IN (
                            'exact', 'fuzzy', 'manual', 'ceeb', 'nces', 'address'
                        )),
    review_status       TEXT NOT NULL DEFAULT 'pending' CHECK (review_status IN (
                            'pending', 'approved', 'rejected'
                        )),
    reviewed_by         TEXT,
    reviewed_at         TIMESTAMPTZ,
    valid_from          DATE,
    valid_to            DATE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (partner_id, partner_institution_code)
);

CREATE INDEX idx_crosswalk_institution ON partner_crosswalk(institution_id);
CREATE INDEX idx_crosswalk_partner ON partner_crosswalk(partner_id);
CREATE INDEX idx_crosswalk_review ON partner_crosswalk(review_status);

-- ---------------------------------------------------------------------------
-- 5. School-by-year report data (optional extension)
-- ---------------------------------------------------------------------------
CREATE TABLE school_year_report (
    report_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id      UUID NOT NULL REFERENCES institution(institution_id),
    school_year         TEXT NOT NULL,           -- e.g. '2023-2024'
    total_enrollment    INT,
    grade_levels        TEXT[],                  -- e.g. {'9','10','11','12'}
    ap_courses_offered  TEXT[],
    demographics_json   JSONB,                   -- flexible store for demographic breakdowns
    source              TEXT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (institution_id, school_year, source)
);

-- ---------------------------------------------------------------------------
-- 6. Audit / change log — who changed what and when
-- ---------------------------------------------------------------------------
CREATE TABLE change_log (
    log_id              BIGSERIAL PRIMARY KEY,
    table_name          TEXT NOT NULL,
    record_id           UUID NOT NULL,
    action              TEXT NOT NULL CHECK (action IN ('INSERT', 'UPDATE', 'DELETE')),
    changed_by          TEXT NOT NULL,           -- user or system identifier
    change_source       TEXT,                    -- 'partner_feed', 'manual_edit', 'nces_sync', etc.
    old_values          JSONB,
    new_values          JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_changelog_record ON change_log(table_name, record_id);
CREATE INDEX idx_changelog_time ON change_log(created_at);

-- ---------------------------------------------------------------------------
-- Helper view: resolve institution at a given date
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW institution_at_date AS
SELECT
    i.institution_id,
    i.institution_type,
    iv.name,
    iv.address_line1,
    iv.city,
    iv.state,
    iv.zip,
    iv.district_name,
    iv.valid_from,
    iv.valid_to
FROM institution i
JOIN institution_version iv ON i.institution_id = iv.institution_id;

-- Usage: SELECT * FROM institution_at_date WHERE institution_id = $1 AND $2 BETWEEN valid_from AND valid_to;

-- ---------------------------------------------------------------------------
-- Helper function: find institution by partner payload at a date
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION resolve_institution_at_date(
    p_partner_id UUID,
    p_partner_code TEXT,
    p_date DATE
) RETURNS TABLE (
    institution_id UUID,
    name TEXT,
    confidence_score NUMERIC
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        pc.institution_id,
        iv.name,
        pc.confidence_score
    FROM partner_crosswalk pc
    JOIN institution_version iv ON pc.institution_id = iv.institution_id
    WHERE pc.partner_id = p_partner_id
      AND pc.partner_institution_code = p_partner_code
      AND pc.review_status = 'approved'
      AND p_date BETWEEN iv.valid_from AND iv.valid_to
    ORDER BY pc.confidence_score DESC
    LIMIT 5;
END;
$$ LANGUAGE plpgsql;
