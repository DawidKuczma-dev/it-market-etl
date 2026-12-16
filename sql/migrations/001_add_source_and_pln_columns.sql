ALTER TABLE job_offers
    ADD COLUMN IF NOT EXISTS source VARCHAR(50) NOT NULL DEFAULT 'remotive',
    ADD COLUMN IF NOT EXISTS salary_min_pln NUMERIC(12, 2),
    ADD COLUMN IF NOT EXISTS salary_max_pln NUMERIC(12, 2);

ALTER TABLE job_offers
    DROP CONSTRAINT IF EXISTS job_offers_external_id_key;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'job_offers_source_external_id_key'
    ) THEN
        ALTER TABLE job_offers
            ADD CONSTRAINT job_offers_source_external_id_key UNIQUE (source, external_id);
    END IF;
END $$;
