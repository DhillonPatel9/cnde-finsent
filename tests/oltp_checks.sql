
-- PostgreSQL integration tests for OLTP constraints.
-- These tests run against the temporary CI database.

BEGIN;

-- Test 1: Reject a company with a nonexistent sector.
DO $$
BEGIN
    INSERT INTO company (company_name, sector_id)
    VALUES ('CI Invalid Company', -1);

    RAISE EXCEPTION 'FAIL: Invalid sector foreign key accepted';

EXCEPTION
    WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: Company sector foreign key enforced';
END;
$$;


-- Test 2: Reject a ticker associated with a nonexistent company.
DO $$
BEGIN
    INSERT INTO ticker_history (
        company_id,
        ticker,
        exchange_id,
        valid_from
    )
    VALUES (
        -1,
        'TEST',
        (SELECT MIN(exchange_id) FROM exchange),
        CURRENT_DATE
    );

    RAISE EXCEPTION 'FAIL: Invalid company foreign key accepted';

EXCEPTION
    WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: Ticker company foreign key enforced';
END;
$$;


-- Test 3: Reject a pipeline run with an invalid status.
DO $$
BEGIN
    INSERT INTO pipeline_run (
        run_id,
        pipeline_name,
        status
    )
    VALUES (
        'ci-invalid-run',
        'ci_test',
        'invalid'
    );

    RAISE EXCEPTION 'FAIL: Invalid pipeline status accepted';

EXCEPTION
    WHEN check_violation THEN
        RAISE NOTICE 'PASS: Pipeline status constraint enforced';
END;
$$;


-- Roll back any test changes.
ROLLBACK;
