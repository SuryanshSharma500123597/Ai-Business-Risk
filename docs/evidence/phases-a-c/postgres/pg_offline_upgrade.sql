BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE companies (
    id UUID NOT NULL, 
    name TEXT NOT NULL, 
    sector TEXT NOT NULL, 
    currency TEXT NOT NULL, 
    description TEXT, 
    data_origin TEXT NOT NULL, 
    generator_config JSONB, 
    edgar_cik TEXT, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    CONSTRAINT pk_companies PRIMARY KEY (id), 
    CONSTRAINT ck_companies_ck_companies_data_origin CHECK (data_origin IN ('synthetic', 'manual', 'edgar'))
);

CREATE TABLE financial_periods (
    id UUID NOT NULL, 
    company_id UUID NOT NULL, 
    period_start DATE NOT NULL, 
    period_end DATE NOT NULL, 
    fiscal_year INTEGER, 
    quarter INTEGER, 
    frequency TEXT NOT NULL, 
    source TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    CONSTRAINT pk_financial_periods PRIMARY KEY (id), 
    CONSTRAINT ck_financial_periods_ck_financial_periods_frequency CHECK (frequency IN ('monthly', 'quarterly', 'annual')), 
    CONSTRAINT uq_company_period_source UNIQUE (company_id, period_end, source), 
    CONSTRAINT fk_financial_periods_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
);

CREATE INDEX ix_financial_periods_company_id ON financial_periods (company_id);

CREATE TABLE financials (
    id UUID NOT NULL, 
    period_id UUID NOT NULL, 
    revenue DOUBLE PRECISION, 
    cogs DOUBLE PRECISION, 
    gross_profit DOUBLE PRECISION, 
    opex DOUBLE PRECISION, 
    ebitda DOUBLE PRECISION, 
    da DOUBLE PRECISION, 
    ebit DOUBLE PRECISION, 
    interest_expense DOUBLE PRECISION, 
    tax DOUBLE PRECISION, 
    net_income DOUBLE PRECISION, 
    cash DOUBLE PRECISION, 
    receivables DOUBLE PRECISION, 
    inventory DOUBLE PRECISION, 
    payables DOUBLE PRECISION, 
    current_assets DOUBLE PRECISION, 
    current_liabilities DOUBLE PRECISION, 
    total_assets DOUBLE PRECISION, 
    total_liabilities DOUBLE PRECISION, 
    equity DOUBLE PRECISION, 
    total_debt DOUBLE PRECISION, 
    st_debt DOUBLE PRECISION, 
    lt_debt DOUBLE PRECISION, 
    capex DOUBLE PRECISION, 
    ocf DOUBLE PRECISION, 
    fcf DOUBLE PRECISION, 
    dividends DOUBLE PRECISION, 
    customers JSONB, 
    suppliers JSONB, 
    products JSONB, 
    regions JSONB, 
    fx_exposure JSONB, 
    commodity_exposure JSONB, 
    rate_exposure JSONB, 
    debt_schedule JSONB, 
    quality_flags JSONB, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    CONSTRAINT pk_financials PRIMARY KEY (id), 
    CONSTRAINT uq_financials_period_id UNIQUE (period_id), 
    CONSTRAINT fk_financials_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id) ON DELETE CASCADE
);

CREATE TABLE market_cache (
    symbol TEXT NOT NULL, 
    date DATE NOT NULL, 
    source TEXT NOT NULL, 
    close DOUBLE PRECISION NOT NULL, 
    license_tag TEXT NOT NULL, 
    CONSTRAINT pk_market_cache PRIMARY KEY (symbol, date, source)
);

CREATE TABLE macro_cache (
    series_id TEXT NOT NULL, 
    date DATE NOT NULL, 
    source TEXT NOT NULL, 
    value DOUBLE PRECISION NOT NULL, 
    license_tag TEXT NOT NULL, 
    CONSTRAINT pk_macro_cache PRIMARY KEY (series_id, date, source)
);

CREATE TABLE source_fetch_log (
    id BIGSERIAL NOT NULL, 
    url TEXT NOT NULL, 
    source TEXT NOT NULL, 
    license_tag TEXT NOT NULL, 
    fetched_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    checksum TEXT, 
    status TEXT NOT NULL, 
    detail JSONB, 
    CONSTRAINT pk_source_fetch_log PRIMARY KEY (id)
);

CREATE TABLE aggregation_weights (
    id UUID NOT NULL, 
    name TEXT NOT NULL, 
    weights JSONB NOT NULL, 
    is_default BOOLEAN NOT NULL, 
    created_by UUID, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    CONSTRAINT pk_aggregation_weights PRIMARY KEY (id)
);

CREATE TABLE analyses (
    id UUID NOT NULL, 
    company_id UUID NOT NULL, 
    status TEXT NOT NULL, 
    config JSONB NOT NULL, 
    weights_id UUID, 
    seed INTEGER, 
    engine_version TEXT, 
    registry_version TEXT, 
    graph_version TEXT, 
    input_snapshot JSONB, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    error JSONB, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    CONSTRAINT pk_analyses PRIMARY KEY (id), 
    CONSTRAINT ck_analyses_ck_analyses_status CHECK (status IN ('pending', 'running', 'completed', 'failed', 'needs_review', 'cancelled')), 
    CONSTRAINT fk_analyses_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id), 
    CONSTRAINT fk_analyses_weights_id_aggregation_weights FOREIGN KEY(weights_id) REFERENCES aggregation_weights (id)
);

CREATE INDEX ix_analyses_company_id_created_at ON analyses (company_id, created_at);

CREATE TABLE users (
    id UUID NOT NULL, 
    email TEXT NOT NULL, 
    password_hash TEXT NOT NULL, 
    role TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    CONSTRAINT pk_users PRIMARY KEY (id), 
    CONSTRAINT ck_users_ck_users_role CHECK (role IN ('analyst', 'admin')), 
    CONSTRAINT uq_users_email UNIQUE (email)
);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

ALTER TABLE companies ADD COLUMN user_id UUID;

ALTER TABLE companies ADD CONSTRAINT fk_companies_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE;

INSERT INTO users (id, email, password_hash, role, created_at, updated_at) SELECT CAST('866c94f1-1acf-4249-aa82-bd5b659596a5' AS UUID) AS anon_1, 'legacy-owner@abr.invalid' AS anon_2, '!unusable' AS anon_3, 'analyst' AS anon_4, CURRENT_TIMESTAMP AS current_timestamp_1, CURRENT_TIMESTAMP AS current_timestamp_2 
WHERE (EXISTS (SELECT companies.user_id 
FROM companies 
WHERE companies.user_id IS NULL)) AND NOT (EXISTS (SELECT users.id 
FROM users 
WHERE users.email = 'legacy-owner@abr.invalid'));

UPDATE companies SET user_id=(SELECT users.id 
FROM users 
WHERE users.email = 'legacy-owner@abr.invalid') WHERE companies.user_id IS NULL;

ALTER TABLE companies ALTER COLUMN user_id SET NOT NULL;

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

COMMIT;

