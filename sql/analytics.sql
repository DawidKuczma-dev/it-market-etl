-- Overall stats
SELECT
    COUNT(*) AS total_offers,
    COUNT(DISTINCT company_id) AS companies,
    COUNT(salary_min) AS with_salary,
    ROUND(COUNT(salary_min) * 100.0 / NULLIF(COUNT(*), 0), 1) AS with_salary_pct
FROM job_offers;


-- Most demanded technologies
SELECT
    t.name AS technology,
    COUNT(ot.offer_id) AS offers,
    ROUND(
        COUNT(ot.offer_id) * 100.0 / NULLIF((SELECT COUNT(*) FROM job_offers), 0),
        1
    ) AS offers_pct
FROM technologies t
JOIN offer_technologies ot ON t.id = ot.technology_id
GROUP BY t.id, t.name
ORDER BY offers DESC, t.name
LIMIT 15;


-- Salary ranges in PLN by experience level
SELECT
    experience_level,
    COUNT(*) AS offers,
    ROUND(MIN(salary_min_pln), 2) AS min_pln,
    ROUND(AVG((salary_min_pln + COALESCE(salary_max_pln, salary_min_pln)) / 2.0), 2) AS avg_pln,
    ROUND(MAX(COALESCE(salary_max_pln, salary_min_pln)), 2) AS max_pln
FROM job_offers
WHERE salary_min_pln IS NOT NULL
GROUP BY experience_level
ORDER BY
    CASE experience_level
        WHEN 'intern' THEN 1
        WHEN 'junior' THEN 2
        WHEN 'mid' THEN 3
        WHEN 'senior' THEN 4
        ELSE 5
    END;


-- Average PLN salary per technology
SELECT
    t.name AS technology,
    COUNT(j.id) AS offers,
    ROUND(AVG((j.salary_min_pln + COALESCE(j.salary_max_pln, j.salary_min_pln)) / 2.0), 2) AS avg_pln,
    ROUND(MAX(COALESCE(j.salary_max_pln, j.salary_min_pln)), 2) AS max_pln
FROM technologies t
JOIN offer_technologies ot ON t.id = ot.technology_id
JOIN job_offers j ON ot.offer_id = j.id
WHERE j.salary_min_pln IS NOT NULL
GROUP BY t.id, t.name
ORDER BY avg_pln DESC, offers DESC
LIMIT 15;


-- Companies with the most tracked offers
SELECT
    c.name AS company,
    COUNT(DISTINCT j.id) AS offers,
    MAX(j.updated_at)::date AS last_updated,
    STRING_AGG(DISTINCT t.name, ', ' ORDER BY t.name) AS technologies
FROM companies c
JOIN job_offers j ON c.id = j.company_id
LEFT JOIN offer_technologies ot ON j.id = ot.offer_id
LEFT JOIN technologies t ON ot.technology_id = t.id
GROUP BY c.id, c.name
ORDER BY offers DESC, c.name
LIMIT 10;


-- Offers by job type and location
SELECT
    COALESCE(NULLIF(TRIM(job_type), ''), 'unspecified') AS job_type,
    COALESCE(NULLIF(TRIM(location), ''), 'unspecified') AS location,
    COUNT(*) AS offers
FROM job_offers
GROUP BY 1, 2
ORDER BY offers DESC, location
LIMIT 10;

-- Comparison by data source
SELECT
    source,
    COUNT(*) AS offers,
    COUNT(salary_min_pln) AS with_salary,
    ROUND(COUNT(salary_min_pln) * 100.0 / NULLIF(COUNT(*), 0), 1) AS with_salary_pct,
    ROUND(AVG((salary_min_pln + COALESCE(salary_max_pln, salary_min_pln)) / 2.0), 2) AS avg_pln
FROM job_offers
GROUP BY source
ORDER BY offers DESC;
