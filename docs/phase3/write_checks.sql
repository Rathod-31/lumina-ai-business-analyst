-- Disposable CI database only. The test fixture starts a transaction before the DDL.
DO $$ BEGIN
  IF current_database() <> 'lumina_workspace_read_test' THEN
    RAISE EXCEPTION 'Disposable test database required';
  END IF;
END $$;
SAVEPOINT write_tests;
INSERT INTO workspace_private.workspaces VALUES ('00000000-0000-0000-0000-000000000001',gen_random_uuid(),NULL);
INSERT INTO workspace_private.memberships
SELECT id,actor,NULL FROM workspace_private.workspaces CROSS JOIN
  (VALUES ('00000000-0000-0000-0000-000000000011'::uuid),('00000000-0000-0000-0000-000000000022'::uuid)) AS x(actor);
SET LOCAL ROLE anon;
DO $$ BEGIN
  BEGIN
    PERFORM workspace_api.change_dataset(null,null,0,null,null,'save');
    RAISE EXCEPTION 'Anonymous RPC access granted';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END $$;
SET LOCAL ROLE authenticated;
DO $$
DECLARE
  w uuid := '00000000-0000-0000-0000-000000000001';
  a text := '00000000-0000-0000-0000-000000000011';
  b text := '00000000-0000-0000-0000-000000000022';
  sales jsonb := '[["West","10.10"],["East","-0.05"]]';
  d uuid;
  n integer;
BEGIN
  PERFORM set_config('fixture.actor',a,true);
  PERFORM set_config('fixture.anonymous','true',true);
  IF EXISTS (SELECT FROM workspace_api.change_dataset(w,NULL,0,'a.csv',sales,'save')) THEN
    RAISE EXCEPTION 'Guest write'; END IF;
  PERFORM set_config('fixture.anonymous','false',true);
  IF EXISTS (SELECT FROM workspace_api.change_dataset(w,NULL,0,'a.csv','[["West","1.999"]]','save'))
    OR EXISTS (SELECT FROM workspace_api.change_dataset(w,NULL,0,'../a.csv',sales,'save'))
    OR EXISTS (SELECT FROM workspace_api.change_dataset(w,NULL,0,'a.csv','[["=X","0"]]','save'))
    OR EXISTS (SELECT FROM workspace_api.change_dataset(gen_random_uuid(),NULL,0,'a.csv',sales,'save'))
    THEN RAISE EXCEPTION 'Invalid import'; END IF;
  SELECT dataset_id INTO STRICT d FROM workspace_api.change_dataset(w,NULL,0,'a.csv',sales,'save');
  PERFORM set_config('fixture.actor',b,true);
  IF EXISTS (SELECT FROM workspace_api.change_dataset(w,d,1,'a.csv',sales,'save'))
    OR EXISTS (SELECT FROM workspace_api.change_dataset(w,d,1,NULL,NULL,'delete'))
    OR EXISTS (SELECT FROM workspace_api.read_total(w,d,1,NULL))
    THEN RAISE EXCEPTION 'Cross-owner access'; END IF;
  PERFORM set_config('fixture.actor',a,true);
  SELECT revision INTO STRICT n FROM workspace_api.change_dataset(w,d,1,'b.csv','[["East","6"]]','save');
  IF n<>2 OR (SELECT total FROM workspace_api.read_total(w,d,1,NULL)) IS DISTINCT FROM '10.05'
    OR (SELECT total FROM workspace_api.read_total(w,d,2,NULL)) IS DISTINCT FROM '6.00'
    OR EXISTS (SELECT FROM workspace_api.change_dataset(w,d,1,NULL,NULL,'delete'))
    OR EXISTS (SELECT FROM workspace_api.change_dataset(w,d,1,'a.csv',sales,'save'))
    THEN RAISE EXCEPTION 'Revision mismatch'; END IF;
  FOR i IN 2..19 LOOP
    SELECT revision INTO STRICT n FROM workspace_api.change_dataset(w,d,i,'a.csv',sales,'save');
  END LOOP;
  IF EXISTS (SELECT FROM workspace_api.change_dataset(w,NULL,0,'x.csv',sales,'save'))
    THEN RAISE EXCEPTION 'Quota bypass'; END IF;
  SELECT revision INTO STRICT n FROM workspace_api.change_dataset(w,d,20,NULL,NULL,'delete');
  IF n<>20 OR EXISTS (SELECT FROM workspace_api.read_datasets(w))
    THEN RAISE EXCEPTION 'Delete failed'; END IF;
END $$;
RESET ROLE;
UPDATE workspace_private.memberships SET revoked_at=now();
SET LOCAL ROLE authenticated;
DO $$ BEGIN
  IF EXISTS (SELECT FROM workspace_api.change_dataset('00000000-0000-0000-0000-000000000001',
    NULL,0,'sales.csv','[["West","1"]]','save')) THEN RAISE EXCEPTION 'Revoked member wrote data'; END IF;
END $$;
ROLLBACK TO SAVEPOINT write_tests;
\echo 'PASS: write ownership, revisions, quota, stale mutations, deletion and revocation'
