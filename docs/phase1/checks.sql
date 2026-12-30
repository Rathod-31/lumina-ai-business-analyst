SET LOCAL search_path = pilot, pg_catalog;
CREATE FUNCTION pilot.key(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
    SELECT lpad(n::text,32,'0')::uuid
$$;
INSERT INTO workspaces VALUES (key(1),key(101),NULL),(key(2),key(102),NULL);
INSERT INTO memberships VALUES (key(1),key(11),NULL),(key(2),key(22),NULL),(key(1),key(33),NULL);
-- Same dataset, run and request identifiers across workspaces deliberately stress scope.
INSERT INTO datasets SELECT key(i),key(5),key(11*i),'sales.csv',NULL FROM generate_series(1,2) i;
INSERT INTO versions SELECT workspace_id,id,1 FROM datasets;
INSERT INTO sales VALUES
    (key(1),key(5),1,1,'West',100),(key(1),key(5),1,2,'West',50),(key(2),key(5),1,1,'West',900);
INSERT INTO runs SELECT workspace_id,key(7),dataset_id,revision,key(8) FROM versions;
INSERT INTO outputs SELECT workspace_id,id,k,1,jsonb_build_object('marker',workspace_id)
    FROM runs CROSS JOIN unnest(ARRAY['answer','dashboard','report','evaluation','event','cache']) k;
DO $$ BEGIN
    BEGIN
        INSERT INTO versions VALUES(key(1),key(55),1);
        RAISE EXCEPTION 'Missing parent accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL; END;
    BEGIN
        INSERT INTO runs VALUES(key(1),key(44),key(5),1,key(8));
        RAISE EXCEPTION 'Duplicate request accepted';
    EXCEPTION WHEN unique_violation THEN NULL; END;
END $$;
CREATE FUNCTION pilot.check_read(expected integer, total numeric) RETURNS void LANGUAGE plpgsql SECURITY INVOKER AS $$
BEGIN
    IF current_user <> 'lumina_reader' THEN RAISE EXCEPTION 'Unexpected role'; END IF;
    IF expected IS NULL THEN
        IF EXISTS (SELECT FROM datasets) OR EXISTS (SELECT FROM versions)
            OR EXISTS (SELECT FROM sales) OR EXISTS (SELECT FROM runs) OR EXISTS (SELECT FROM outputs)
        THEN RAISE EXCEPTION 'Private data visible'; END IF;
    ELSE
        IF (SELECT count(*) FROM datasets) <> 1 OR (SELECT count(*) FROM versions) <> 1
            OR (SELECT count(*) FROM runs) <> 1 OR (SELECT count(*) FROM outputs) <> 6
            OR (SELECT sum(amount) FROM sales WHERE region='West') IS DISTINCT FROM total
            OR EXISTS (SELECT FROM outputs WHERE (payload->>'marker')::uuid <> key(expected))
            OR EXISTS (SELECT FROM sales WHERE workspace_id <> key(expected))
        THEN RAISE EXCEPTION 'Wrong results for workspace %', expected; END IF;
    END IF;
END $$;
SET LOCAL ROLE lumina_reader;
SELECT check_read(NULL,NULL);
SELECT set_config('fixture.actor',key(11)::text,true);
SELECT check_read(1,150);
DO $$ BEGIN
    BEGIN
        UPDATE datasets SET filename='renamed.csv';
        RAISE EXCEPTION 'Read-only role modified a dataset';
    EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END $$;
SELECT set_config('fixture.actor',key(22)::text,true);
SELECT check_read(2,900);
SELECT set_config('fixture.actor',key(33)::text,true);
SELECT check_read(NULL,NULL);
RESET ROLE;
UPDATE memberships SET revoked_at=now() WHERE actor_id=key(11);
SET LOCAL ROLE lumina_reader;
SELECT set_config('fixture.actor',key(11)::text,true);
SELECT check_read(NULL,NULL);
RESET ROLE;
UPDATE workspaces SET expires_at=now()-interval '1 minute' WHERE id=key(2);
SET LOCAL ROLE lumina_reader;
SELECT set_config('fixture.actor',key(22)::text,true);
SELECT check_read(NULL,NULL);
RESET ROLE;
UPDATE workspaces SET expires_at=NULL WHERE id=key(2);
SET LOCAL ROLE lumina_reader;
SELECT check_read(2,900);
RESET ROLE;
UPDATE datasets SET deleted_at=now() WHERE workspace_id=key(2);
SET LOCAL ROLE lumina_reader;
SELECT check_read(NULL,NULL);
RESET ROLE;
ROLLBACK;
\echo 'PASS: 150 and 900, derived rows, unrelated member, missing identity, read-only role, revocation, expiry, deletion and constraints'
