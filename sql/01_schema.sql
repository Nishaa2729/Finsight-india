-- sql/01_schema.sql
-- FinSight India Analytical Warehouse (PostgreSQL 16)

CREATE SCHEMA IF NOT EXISTS analytics;

-- ============================================================
-- 1. Source Lineage & ETL Validation Tables
-- ============================================================

CREATE TABLE IF NOT EXISTS analytics.dim_data_source (
    source_id          SERIAL PRIMARY KEY,
    source_code        VARCHAR(40) UNIQUE NOT NULL,
    source_name        VARCHAR(150) NOT NULL,
    publisher          VARCHAR(100) NOT NULL,
    edition_or_release VARCHAR(80),
    data_grain         VARCHAR(150) NOT NULL,
    caveat_note        TEXT,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS analytics.etl_run_log (
    run_id             BIGSERIAL PRIMARY KEY,
    source_code        VARCHAR(40) NOT NULL REFERENCES analytics.dim_data_source(source_code),
    target_table       VARCHAR(120) NOT NULL,
    rows_read          INTEGER CHECK (rows_read >= 0),
    rows_loaded        INTEGER CHECK (rows_loaded >= 0),
    null_key_rows      INTEGER DEFAULT 0 CHECK (null_key_rows >= 0),
    validation_status  VARCHAR(20) NOT NULL CHECK (validation_status IN ('PASS', 'WARN', 'FAIL')),
    notes              TEXT,
    executed_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO analytics.dim_data_source
    (source_code, source_name, publisher, edition_or_release, data_grain, caveat_note)
VALUES
    (
        'PHONEPE_PULSE',
        'PhonePe Pulse Digital Payments Data',
        'PhonePe',
        'Refreshed release (verify clone range)',
        'State/District x Quarter (platform aggregate)',
        'Use one consistent release; registered merchants are cumulative onboarded counts, not necessarily active merchants.'
    ),
    (
        'NPCI_UPI',
        'NPCI UPI Product & Ecosystem Statistics',
        'NPCI',
        'Published monthly extracts',
        'National x Month',
        'Distinguish technical declines (network/system) from business declines (credentials/limits); correlation does not imply causality.'
    ),
    (
        'RBI_OMBUDSMAN_2425',
        'RBI Annual Report of Ombudsman Scheme',
        'Reserve Bank of India',
        'FY 2024-25',
        'Annual x Category / Bank Group / Geography (where published)',
        'Run chi-square testing only where extracted tables provide a valid category-by-bank-group contingency matrix.'
    ),
    (
        'WB_FINDEX_2025',
        'World Bank Global Findex Database (India Microdata)',
        'World Bank',
        '2025 Edition',
        'Individual adult survey respondent (~3,000 cases, 199 variables)',
        'Apply survey weights and sampling design for inference; do not join individual respondents to PhonePe records.'
    )
ON CONFLICT (source_code) DO NOTHING;

-- ============================================================
-- 2. Conforming Dimension Tables
-- ============================================================

CREATE TABLE IF NOT EXISTS analytics.dim_state (
    state_id         SERIAL PRIMARY KEY,
    state_slug       VARCHAR(80) UNIQUE NOT NULL,
    state_name       VARCHAR(100) NOT NULL,
    region           VARCHAR(40),
    entity_type      VARCHAR(25) DEFAULT 'State'
);

CREATE TABLE IF NOT EXISTS analytics.dim_fiscal_year (
    fy_code          VARCHAR(10) PRIMARY KEY,
    fy_start_date    DATE NOT NULL,
    fy_end_date      DATE NOT NULL,
    CHECK (fy_end_date > fy_start_date)
);

CREATE TABLE IF NOT EXISTS analytics.dim_quarter (
    quarter_key      INTEGER PRIMARY KEY,
    calendar_year    SMALLINT NOT NULL,
    calendar_quarter SMALLINT NOT NULL CHECK (calendar_quarter BETWEEN 1 AND 4),
    quarter_start    DATE NOT NULL,
    fy_code          VARCHAR(10) REFERENCES analytics.dim_fiscal_year(fy_code)
);

CREATE TABLE IF NOT EXISTS analytics.dim_month (
    month_key        INTEGER PRIMARY KEY,
    calendar_year    SMALLINT NOT NULL,
    calendar_month   SMALLINT NOT NULL CHECK (calendar_month BETWEEN 1 AND 12),
    month_start      DATE NOT NULL,
    quarter_key      INTEGER REFERENCES analytics.dim_quarter(quarter_key),
    fy_code          VARCHAR(10) REFERENCES analytics.dim_fiscal_year(fy_code)
);

CREATE TABLE IF NOT EXISTS analytics.dim_bank_group (
    bank_group_id    SERIAL PRIMARY KEY,
    bank_group_name  VARCHAR(100) UNIQUE NOT NULL
);

-- ============================================================
-- 3. Dataset 1: PhonePe Pulse Fact Tables (Quarterly Grain)
-- ============================================================

CREATE TABLE IF NOT EXISTS analytics.fact_phonepe_state_tx_qtr (
    id                 BIGSERIAL PRIMARY KEY,
    source_id          INTEGER REFERENCES analytics.dim_data_source(source_id),
    state_id           INTEGER NOT NULL REFERENCES analytics.dim_state(state_id),
    quarter_key        INTEGER NOT NULL REFERENCES analytics.dim_quarter(quarter_key),
    tx_category        VARCHAR(80) NOT NULL,
    tx_count           BIGINT NOT NULL CHECK (tx_count >= 0),
    tx_amount_inr      NUMERIC(20, 2) NOT NULL CHECK (tx_amount_inr >= 0),
    release_tag        VARCHAR(40) NOT NULL,
    loaded_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (state_id, quarter_key, tx_category, release_tag)
);

CREATE TABLE IF NOT EXISTS analytics.fact_phonepe_district_tx_qtr (
    id                 BIGSERIAL PRIMARY KEY,
    source_id          INTEGER REFERENCES analytics.dim_data_source(source_id),
    state_id           INTEGER NOT NULL REFERENCES analytics.dim_state(state_id),
    district_name      VARCHAR(120) NOT NULL,
    quarter_key        INTEGER NOT NULL REFERENCES analytics.dim_quarter(quarter_key),
    tx_count           BIGINT NOT NULL CHECK (tx_count >= 0),
    tx_amount_inr      NUMERIC(20, 2) NOT NULL CHECK (tx_amount_inr >= 0),
    release_tag        VARCHAR(40) NOT NULL,
    loaded_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (state_id, district_name, quarter_key, release_tag)
);

CREATE TABLE IF NOT EXISTS analytics.fact_phonepe_user_qtr (
    id                 BIGSERIAL PRIMARY KEY,
    source_id          INTEGER REFERENCES analytics.dim_data_source(source_id),
    state_id           INTEGER NOT NULL REFERENCES analytics.dim_state(state_id),
    quarter_key        INTEGER NOT NULL REFERENCES analytics.dim_quarter(quarter_key),
    registered_users   BIGINT NOT NULL CHECK (registered_users >= 0),
    app_opens          BIGINT CHECK (app_opens >= 0),
    release_tag        VARCHAR(40) NOT NULL,
    loaded_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (state_id, quarter_key, release_tag)
);

CREATE TABLE IF NOT EXISTS analytics.fact_phonepe_merchant_qtr (
    id                   BIGSERIAL PRIMARY KEY,
    source_id            INTEGER REFERENCES analytics.dim_data_source(source_id),
    state_id             INTEGER NOT NULL REFERENCES analytics.dim_state(state_id),
    district_name        VARCHAR(120),
    quarter_key          INTEGER NOT NULL REFERENCES analytics.dim_quarter(quarter_key),
    registered_merchants BIGINT NOT NULL CHECK (registered_merchants >= 0),
    release_tag          VARCHAR(40) NOT NULL,
    loaded_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE NULLS NOT DISTINCT (state_id, district_name, quarter_key, release_tag)
);

-- ============================================================
-- 4. Dataset 2: NPCI UPI Performance (Monthly Ecosystem Grain)
-- ============================================================

CREATE TABLE IF NOT EXISTS analytics.fact_npci_upi_monthly (
    id                      BIGSERIAL PRIMARY KEY,
    source_id               INTEGER REFERENCES analytics.dim_data_source(source_id),
    month_key               INTEGER NOT NULL UNIQUE REFERENCES analytics.dim_month(month_key),
    live_banks              INTEGER CHECK (live_banks >= 0),
    tx_volume_mn            NUMERIC(14, 3) CHECK (tx_volume_mn >= 0),
    tx_value_cr             NUMERIC(18, 2) CHECK (tx_value_cr >= 0),
    uptime_pct              NUMERIC(6, 3) CHECK (uptime_pct BETWEEN 0 AND 100),
    technical_decline_pct   NUMERIC(6, 3) CHECK (technical_decline_pct BETWEEN 0 AND 100),
    business_decline_pct    NUMERIC(6, 3) CHECK (business_decline_pct BETWEEN 0 AND 100),
    source_note             TEXT,
    loaded_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- 5. Dataset 3: RBI Ombudsman Complaints (Annual Grain)
-- ============================================================

CREATE TABLE IF NOT EXISTS analytics.fact_rbi_complaints_annual (
    id                      BIGSERIAL PRIMARY KEY,
    source_id               INTEGER REFERENCES analytics.dim_data_source(source_id),
    fy_code                 VARCHAR(10) NOT NULL REFERENCES analytics.dim_fiscal_year(fy_code),
    bank_group_id           INTEGER REFERENCES analytics.dim_bank_group(bank_group_id),
    state_id                INTEGER REFERENCES analytics.dim_state(state_id),
    complaint_category      VARCHAR(150) NOT NULL,
    complaints_received     INTEGER NOT NULL CHECK (complaints_received >= 0),
    complaints_disposed     INTEGER CHECK (complaints_disposed >= 0),
    maintainable_count      INTEGER CHECK (maintainable_count >= 0),
    non_maintainable_count  INTEGER CHECK (non_maintainable_count >= 0),
    report_table_ref        VARCHAR(100),
    loaded_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- 6. Dataset 4: World Bank Global Findex 2025 (Individual Grain)
-- ============================================================

CREATE TABLE IF NOT EXISTS analytics.fact_findex_india_survey (
    id                          BIGSERIAL PRIMARY KEY,
    source_id                   INTEGER NOT NULL REFERENCES analytics.dim_data_source(source_id),
    survey_year                 SMALLINT NOT NULL DEFAULT 2025,
    respondent_key              VARCHAR(80) NOT NULL,
    sampling_weight             NUMERIC(14, 6) CHECK (sampling_weight >= 0),
    strata_code                 VARCHAR(60),
    psu_code                    VARCHAR(60),
    urban_rural                 VARCHAR(30),
    gender                      VARCHAR(30),
    income_quintile             VARCHAR(40),
    education_level             VARCHAR(60),
    age_years                   SMALLINT CHECK (age_years > 0 AND age_years <= 120),
    has_account                 SMALLINT CHECK (has_account IN (0, 1)),
    made_or_recv_digital_pmt    SMALLINT CHECK (made_or_recv_digital_pmt IN (0, 1)),
    has_internet_access         SMALLINT CHECK (has_internet_access IN (0, 1)),
    has_mobile_phone            SMALLINT CHECK (has_mobile_phone IN (0, 1)),
    saved_any                   SMALLINT CHECK (saved_any IN (0, 1)),
    raw_attributes              JSONB,
    loaded_at                   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (survey_year, respondent_key)
);

-- ============================================================
-- 7. Analytical Indexes
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_pp_state_tx_qtr ON analytics.fact_phonepe_state_tx_qtr (quarter_key, state_id);
CREATE INDEX IF NOT EXISTS idx_pp_dist_tx_qtr  ON analytics.fact_phonepe_district_tx_qtr (quarter_key, state_id);
CREATE INDEX IF NOT EXISTS idx_rbi_fy_cat      ON analytics.fact_rbi_complaints_annual (fy_code, complaint_category);
CREATE INDEX IF NOT EXISTS idx_findex_demo     ON analytics.fact_findex_india_survey (survey_year, urban_rural, income_quintile, gender);
CREATE INDEX IF NOT EXISTS idx_findex_raw_gin  ON analytics.fact_findex_india_survey USING GIN (raw_attributes);