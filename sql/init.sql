CREATE TABLE IF NOT EXISTS companies (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS job_offers (
    id SERIAL PRIMARY KEY,
    source VARCHAR(50) NOT NULL DEFAULT 'remotive',
    external_id VARCHAR(100) NOT NULL,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    experience_level VARCHAR(50),
    location VARCHAR(255),
    job_type VARCHAR(100),
    salary_min NUMERIC(12, 2),
    salary_max NUMERIC(12, 2),
    salary_currency VARCHAR(10),
    salary_min_pln NUMERIC(12, 2),
    salary_max_pln NUMERIC(12, 2),
    published_at TIMESTAMPTZ,
    url TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (source, external_id)
);

CREATE TABLE IF NOT EXISTS technologies (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS offer_technologies (
    offer_id INTEGER NOT NULL REFERENCES job_offers(id) ON DELETE CASCADE,
    technology_id INTEGER NOT NULL REFERENCES technologies(id) ON DELETE CASCADE,
    PRIMARY KEY (offer_id, technology_id)
);

CREATE INDEX IF NOT EXISTS idx_job_offers_experience_level ON job_offers(experience_level);
CREATE INDEX IF NOT EXISTS idx_job_offers_salary_currency ON job_offers(salary_currency);
