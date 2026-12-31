CREATE FUNCTION workspace_private.key(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
    SELECT lpad(n::text,32,'0')::uuid
$$;
INSERT INTO workspace_private.workspaces VALUES
    (workspace_private.key(1),workspace_private.key(101),NULL),
    (workspace_private.key(2),workspace_private.key(102),NULL);
INSERT INTO workspace_private.memberships VALUES
    (workspace_private.key(1),workspace_private.key(11),NULL),
    (workspace_private.key(2),workspace_private.key(22),NULL),
    (workspace_private.key(1),workspace_private.key(33),NULL);
INSERT INTO workspace_private.datasets
    SELECT workspace_private.key(i),workspace_private.key(5),workspace_private.key(11*i),'sales.csv',NULL
    FROM generate_series(1,2) i;
INSERT INTO workspace_private.versions SELECT workspace_id,id,1 FROM workspace_private.datasets;
INSERT INTO workspace_private.versions VALUES(workspace_private.key(1),workspace_private.key(5),2);
INSERT INTO workspace_private.sales VALUES
    (workspace_private.key(1),workspace_private.key(5),1,1,'West',100.10),
    (workspace_private.key(1),workspace_private.key(5),1,2,'West',49.90),
    (workspace_private.key(1),workspace_private.key(5),1,3,'East',-0.25),
    (workspace_private.key(1),workspace_private.key(5),2,1,'West',1.23),
    (workspace_private.key(2),workspace_private.key(5),1,1,'West',900);

-- Test-only invoker assertions; no privileged helper is present in the read schema.
CREATE FUNCTION workspace_private.expect_total(w integer, rev integer, region text,
                                             expected text, n bigint)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE actual record;
BEGIN
    SELECT * INTO actual FROM workspace_api.read_total(
        workspace_private.key(w),workspace_private.key(5),rev,region);
    IF expected IS NULL THEN
        IF FOUND THEN RAISE EXCEPTION 'Private dataset visible'; END IF;
    ELSIF NOT FOUND OR actual.total IS DISTINCT FROM expected OR actual.row_count IS DISTINCT FROM n
            OR actual.workspace_id IS DISTINCT FROM workspace_private.key(w)
            OR actual.dataset_id IS DISTINCT FROM workspace_private.key(5)
            OR actual.revision IS DISTINCT FROM rev OR actual.region IS DISTINCT FROM region THEN
        RAISE EXCEPTION 'Unexpected scoped total: %', actual;
    END IF;
END $$;

-- No query access without the authenticated role.
SET LOCAL ROLE anon;
DO $$ BEGIN
    BEGIN
        PERFORM workspace_api.read_workspaces();
        RAISE EXCEPTION 'Anonymous read unexpectedly allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;
RESET ROLE;

SET LOCAL ROLE authenticated;
SELECT workspace_private.expect_total(1,1,'West',NULL,NULL);
DO $$ BEGIN
    IF EXISTS (SELECT FROM workspace_api.read_workspaces()) THEN
        RAISE EXCEPTION 'Missing identity allowed workspace list'; END IF;
END $$;

SELECT set_config('fixture.actor',workspace_private.key(11)::text,true);
-- An anonymous sign-in still uses the authenticated role. Missing claims fail closed.
SELECT workspace_private.expect_total(1,1,'West',NULL,NULL);
SELECT set_config('fixture.anonymous','true',true);
SELECT workspace_private.expect_total(1,1,'West',NULL,NULL);
SELECT set_config('fixture.anonymous','false',true);
SELECT workspace_private.expect_total(1,1,'West','150.00',2);
SELECT workspace_private.expect_total(1,1,NULL,'149.75',3);
SELECT workspace_private.expect_total(1,1,'North','0.00',0);
SELECT workspace_private.expect_total(1,2,'West','1.23',1);
SELECT workspace_private.expect_total(2,1,'West',NULL,NULL);
SELECT workspace_private.expect_total(1,99,'West',NULL,NULL);
DO $$ BEGIN
    IF (SELECT count(*) FROM workspace_api.read_workspaces()) <> 1
        OR (SELECT count(*) FROM workspace_api.read_datasets(workspace_private.key(1))) <> 2
        OR EXISTS (SELECT FROM workspace_api.read_datasets(workspace_private.key(2))) THEN
        RAISE EXCEPTION 'Wrong scoped workspace or version list';
    END IF;
    BEGIN
        UPDATE workspace_private.sales SET amount=777;
        RAISE EXCEPTION 'Reader could write';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;

SELECT set_config('fixture.actor',workspace_private.key(22)::text,true);
SELECT workspace_private.expect_total(2,1,'West','900.00',1);
SELECT workspace_private.expect_total(1,1,'West',NULL,NULL);
SELECT workspace_private.expect_total(2,2,'West',NULL,NULL);
SELECT set_config('fixture.actor',workspace_private.key(33)::text,true);
SELECT workspace_private.expect_total(1,1,'West',NULL,NULL);
DO $$ BEGIN
    IF EXISTS (SELECT FROM workspace_api.read_datasets(workspace_private.key(1))) THEN
        RAISE EXCEPTION 'Non-owner member saw dataset';
    END IF;
END $$;
RESET ROLE;

UPDATE workspace_private.memberships SET revoked_at=now()
    WHERE actor_id=workspace_private.key(11);
SET LOCAL ROLE authenticated;
SELECT set_config('fixture.actor',workspace_private.key(11)::text,true);
SELECT workspace_private.expect_total(1,1,'West',NULL,NULL);
RESET ROLE;
UPDATE workspace_private.workspaces SET expires_at=now()-interval '1 minute'
    WHERE id=workspace_private.key(2);
SET LOCAL ROLE authenticated;
SELECT set_config('fixture.actor',workspace_private.key(22)::text,true);
SELECT workspace_private.expect_total(2,1,'West',NULL,NULL);
RESET ROLE;
UPDATE workspace_private.workspaces SET expires_at=NULL WHERE id=workspace_private.key(2);
SET LOCAL ROLE authenticated;
SELECT workspace_private.expect_total(2,1,'West','900.00',1);
RESET ROLE;
UPDATE workspace_private.datasets SET deleted_at=now() WHERE workspace_id=workspace_private.key(2);
SET LOCAL ROLE authenticated;
SELECT workspace_private.expect_total(2,1,'West',NULL,NULL);
RESET ROLE;
ROLLBACK;
\echo 'PASS: exact scoped totals, same IDs, two revisions, anonymous denial, no write access, no leakage, revoked/expired/deleted records'
