-- Apply once after read_schema.sql in the dedicated staging project.
-- The invoker wrapper is the sole exposed write RPC. Keep workspace_private unexposed.
CREATE FUNCTION workspace_private.change_dataset(
    p_workspace_id uuid, p_dataset_id uuid, p_expected integer,
    p_filename text, p_rows jsonb, p_operation text)
RETURNS TABLE(workspace_id uuid, dataset_id uuid, revision integer, filename text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor uuid := auth.uid();
    target uuid := p_dataset_id;
    label text;
    latest integer := 0;
BEGIN
    IF actor IS NULL OR (auth.jwt()->>'is_anonymous') IS DISTINCT FROM 'false'
       OR p_operation IS NULL OR p_operation NOT IN ('save','delete')
       OR p_expected IS NULL OR p_expected < 0 THEN RETURN; END IF;

    -- Serialize this user's writes and hold access valid through the transaction.
    PERFORM 1 FROM workspace_private.memberships m
        JOIN workspace_private.workspaces w ON w.id=m.workspace_id
        WHERE m.workspace_id=p_workspace_id AND m.actor_id=actor AND m.revoked_at IS NULL
          AND (w.expires_at IS NULL OR w.expires_at>clock_timestamp())
        FOR UPDATE OF m FOR SHARE OF w;
    IF NOT FOUND THEN RETURN; END IF;

    IF target IS NOT NULL THEN
        SELECT d.filename INTO label FROM workspace_private.datasets d
         WHERE d.workspace_id=p_workspace_id AND d.id=target AND d.owner_id=actor
           AND d.deleted_at IS NULL FOR UPDATE;
        IF NOT FOUND THEN RETURN; END IF;
        SELECT max(v.revision) INTO latest FROM workspace_private.versions v
         WHERE v.workspace_id=p_workspace_id AND v.dataset_id=target;
    END IF;
    IF latest IS DISTINCT FROM p_expected THEN RETURN; END IF;

    IF p_operation='delete' THEN
        IF target IS NULL OR latest<1 OR p_rows IS NOT NULL OR p_filename IS NOT NULL THEN RETURN; END IF;
        DELETE FROM workspace_private.sales s WHERE s.workspace_id=p_workspace_id AND s.dataset_id=target;
        DELETE FROM workspace_private.versions v WHERE v.workspace_id=p_workspace_id AND v.dataset_id=target;
        DELETE FROM workspace_private.datasets d WHERE d.workspace_id=p_workspace_id AND d.id=target AND d.owner_id=actor;
        RETURN QUERY SELECT p_workspace_id,target,latest,label;
        RETURN;
    END IF;

    IF p_filename IS NULL OR p_filename !~ '^[A-Za-z0-9][A-Za-z0-9 ._-]{0,95}[.][Cc][Ss][Vv]$'
       OR jsonb_typeof(p_rows) IS DISTINCT FROM 'array' THEN RETURN; END IF;
    IF jsonb_array_length(p_rows) NOT BETWEEN 1 AND 10000
       OR octet_length(p_rows::text)>6291456 OR latest>=2147483647 THEN RETURN; END IF;
    IF EXISTS (SELECT FROM jsonb_array_elements(p_rows) AS x(r)
        WHERE CASE WHEN jsonb_typeof(r)<>'array' THEN true ELSE
          jsonb_array_length(r)<>2 OR jsonb_typeof(r->0)<>'string' OR jsonb_typeof(r->1)<>'string'
          OR char_length(r->>0) NOT BETWEEN 1 AND 100
          OR (r->>0) ~ '^[=+@[:space:]-]|[[:cntrl:]]|[[:space:]]$'
          OR (r->>1) !~ '^-?[0-9]{1,16}([.][0-9]{1,2})?$' END)
       THEN RETURN; END IF;
    IF (SELECT count(*) FROM workspace_private.versions v JOIN workspace_private.datasets d
        ON d.workspace_id=v.workspace_id AND d.id=v.dataset_id
        WHERE d.workspace_id=p_workspace_id AND d.owner_id=actor)>=20 THEN RETURN; END IF;

    IF target IS NULL THEN
        target := gen_random_uuid();
        label := p_filename;
        INSERT INTO workspace_private.datasets(workspace_id,id,owner_id,filename)
            VALUES(p_workspace_id,target,actor,label);
    END IF;
    latest := latest+1;
    INSERT INTO workspace_private.versions(workspace_id,dataset_id,revision)
        VALUES(p_workspace_id,target,latest);
    INSERT INTO workspace_private.sales(workspace_id,dataset_id,revision,row_no,region,amount)
        SELECT p_workspace_id,target,latest,n::integer,r->>0,(r->>1)::numeric(18,2)
        FROM jsonb_array_elements(p_rows) WITH ORDINALITY AS x(r,n);
    RETURN QUERY SELECT p_workspace_id,target,latest,label;
END $$;

CREATE FUNCTION workspace_api.change_dataset(
    p_workspace_id uuid, p_dataset_id uuid, p_expected integer,
    p_filename text, p_rows jsonb, p_operation text)
RETURNS TABLE(workspace_id uuid, dataset_id uuid, revision integer, filename text)
LANGUAGE sql SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT * FROM workspace_private.change_dataset($1,$2,$3,$4,$5,$6)
$$;
REVOKE ALL ON FUNCTION workspace_private.change_dataset(uuid,uuid,integer,text,jsonb,text),
    workspace_api.change_dataset(uuid,uuid,integer,text,jsonb,text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION workspace_private.change_dataset(uuid,uuid,integer,text,jsonb,text),
    workspace_api.change_dataset(uuid,uuid,integer,text,jsonb,text) TO authenticated;
