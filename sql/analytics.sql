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


-- Salary ranges by experience level
SELECT
    experience_level,
    salary_currency AS currency,
    COUNT(*) AS offers,
    ROUND(MIN(salary_min), 2) AS min_salary,
    ROUND(AVG((salary_min + COALESCE(salary_max, salary_min)) / 2.0), 2) AS avg_salary,
    ROUND(MAX(COALESCE(salary_max, salary_min)), 2) AS max_salary
FROM job_offers
WHERE salary_min IS NOT NULL
  AND salary_currency IS NOT NULL
GROUP BY experience_level, salary_currency
ORDER BY
    CASE experience_level
        WHEN 'intern' THEN 1
        WHEN 'junior' THEN 2
        WHEN 'mid' THEN 3
        WHEN 'senior' THEN 4
        ELSE 5
    END,
    offers DESC;


-- Average USD salary per technology
SELECT
    t.name AS technology,
    COUNT(j.id) AS offers,
    ROUND(AVG((j.salary_min + COALESCE(j.salary_max, j.salary_min)) / 2.0), 2) AS avg_usd,
    ROUND(MAX(COALESCE(j.salary_max, j.salary_min)), 2) AS max_usd
FROM technologies t
JOIN offer_technologies ot ON t.id = ot.technology_id
JOIN job_offers j ON ot.offer_id = j.id
WHERE j.salary_currency = 'USD'
  AND j.salary_min IS NOT NULL
GROUP BY t.id, t.name
ORDER BY avg_usd DESC, offers DESC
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
