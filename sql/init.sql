CREATE TABLE IF NOT EXISTS companies (
    id SERIAL PRIMARY KEY,
    name VARCHAR(150) NOT NULL UNIQUE,
    city VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS job_offers (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(120) NOT NULL UNIQUE,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    experience_level VARCHAR(50) NOT NULL,   -- np. intern, junior, mid
    work_mode VARCHAR(50),                   -- np. remote, hybrid, office
    contract_type VARCHAR(50),               -- np. b2b, permanent, mandate
    salary_min_pln NUMERIC(10, 2),
    salary_max_pln NUMERIC(10, 2),
    published_at DATE NOT NULL,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS technologies (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS offer_technologies (
    offer_id INTEGER NOT NULL REFERENCES job_offers(id) ON DELETE CASCADE,
    technology_id INTEGER NOT NULL REFERENCES technologies(id) ON DELETE CASCADE,
    skill_level INTEGER,
    PRIMARY KEY (offer_id, technology_id)
);

-- Indeksy przyspieszające filtrowanie i raporty analityczne
CREATE INDEX IF NOT EXISTS idx_job_offers_published_at ON job_offers(published_at);
CREATE INDEX IF NOT EXISTS idx_job_offers_experience ON job_offers(experience_level);
CREATE INDEX IF NOT EXISTS idx_job_offers_company_id ON job_offers(company_id);
