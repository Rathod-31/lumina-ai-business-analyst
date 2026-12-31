-- Staging design draft; do not apply to a hosted project without migration review.
-- Only workspace_api is intended for Data API exposure. workspace_private stays unexposed.
CREATE SCHEMA workspace_private;
CREATE SCHEMA workspace_api;

CREATE TABLE workspace_private.workspaces (
    id uuid PRIMARY KEY,
    organization_id uuid NOT NULL,
    expires_at timestamptz
);
CREATE TABLE workspace_private.memberships (
    workspace_id uuid REFERENCES workspace_private.workspaces,
    actor_id uuid NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (workspace_id, actor_id)
);
CREATE INDEX membership_actor_active ON workspace_private.memberships(actor_id, workspace_id)
    WHERE revoked_at IS NULL;
CREATE TABLE workspace_private.datasets (
    workspace_id uuid NOT NULL,
    id uuid NOT NULL,
    owner_id uuid NOT NULL,
    filename text NOT NULL CHECK (char_length(filename) BETWEEN 1 AND 255),
    deleted_at timestamptz,
    PRIMARY KEY (workspace_id, id),
    FOREIGN KEY (workspace_id, owner_id) REFERENCES workspace_private.memberships(workspace_id, actor_id)
);
CREATE TABLE workspace_private.versions (
    workspace_id uuid NOT NULL,
    dataset_id uuid NOT NULL,
    revision integer CHECK (revision > 0),
    PRIMARY KEY (workspace_id, dataset_id, revision),
    FOREIGN KEY (workspace_id, dataset_id) REFERENCES workspace_private.datasets(workspace_id, id)
);
CREATE TABLE workspace_private.sales (
    workspace_id uuid NOT NULL,
    dataset_id uuid NOT NULL,
    revision integer NOT NULL,
    row_no integer NOT NULL CHECK (row_no BETWEEN 1 AND 10000),
    region text NOT NULL CHECK (char_length(region) BETWEEN 1 AND 100 AND region = btrim(region)),
    amount numeric(18,2) NOT NULL,
    PRIMARY KEY (workspace_id, dataset_id, revision, row_no),
    FOREIGN KEY (workspace_id, dataset_id, revision)
        REFERENCES workspace_private.versions(workspace_id, dataset_id, revision)
);

ALTER TABLE workspace_private.memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_private.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_private.datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_private.versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_private.sales ENABLE ROW LEVEL SECURITY;

CREATE POLICY own_membership ON workspace_private.memberships FOR SELECT TO authenticated
    USING (actor_id = (SELECT auth.uid()) AND revoked_at IS NULL
           AND (SELECT auth.jwt()->>'is_anonymous') = 'false');
CREATE POLICY active_workspace ON workspace_private.workspaces FOR SELECT TO authenticated
    USING ((expires_at IS NULL OR expires_at > statement_timestamp())
           AND EXISTS (SELECT FROM workspace_private.memberships m WHERE m.workspace_id = workspaces.id));
CREATE POLICY private_dataset ON workspace_private.datasets FOR SELECT TO authenticated
    USING (owner_id = (SELECT auth.uid()) AND deleted_at IS NULL
           AND EXISTS (SELECT FROM workspace_private.workspaces w WHERE w.id = datasets.workspace_id));
CREATE POLICY visible_version ON workspace_private.versions FOR SELECT TO authenticated
    USING (EXISTS (SELECT FROM workspace_private.datasets d
        WHERE (d.workspace_id, d.id) = (versions.workspace_id, versions.dataset_id)));
CREATE POLICY visible_sales ON workspace_private.sales FOR SELECT TO authenticated
    USING (EXISTS (SELECT FROM workspace_private.versions v
        WHERE (v.workspace_id, v.dataset_id, v.revision) = (sales.workspace_id, sales.dataset_id, sales.revision)));

REVOKE ALL ON SCHEMA workspace_private, workspace_api FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL TABLES IN SCHEMA workspace_private FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA workspace_private, workspace_api TO authenticated;
GRANT SELECT ON workspace_private.workspaces, workspace_private.memberships,
    workspace_private.datasets, workspace_private.versions, workspace_private.sales TO authenticated;

CREATE FUNCTION workspace_api.read_workspaces()
RETURNS TABLE(workspace_id uuid, organization_id uuid, expires_at timestamptz)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT w.id, w.organization_id, w.expires_at FROM workspace_private.workspaces w
    ORDER BY w.id LIMIT 101
$$;

CREATE FUNCTION workspace_api.read_datasets(p_workspace_id uuid)
RETURNS TABLE(workspace_id uuid, dataset_id uuid, revision integer, filename text)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT v.workspace_id, v.dataset_id, v.revision, d.filename
    FROM workspace_private.versions v JOIN workspace_private.datasets d
      ON (v.workspace_id, v.dataset_id) = (d.workspace_id,d.id)
    WHERE v.workspace_id = p_workspace_id
    ORDER BY v.dataset_id, v.revision DESC LIMIT 101
$$;

CREATE FUNCTION workspace_api.read_total(p_workspace_id uuid, p_dataset_id uuid,
                                         p_revision integer, p_region text)
RETURNS TABLE(workspace_id uuid, dataset_id uuid, revision integer, region text,
              total text, row_count bigint)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT v.workspace_id, v.dataset_id, v.revision, p_region,
           COALESCE(a.amount, 0)::numeric(26,2)::text, a.n
    FROM workspace_private.versions v
    CROSS JOIN LATERAL (
        SELECT sum(s.amount) AS amount, count(*) AS n FROM workspace_private.sales s
        WHERE (s.workspace_id,s.dataset_id,s.revision) = (v.workspace_id,v.dataset_id,v.revision)
          AND (p_region IS NULL OR s.region = p_region)
    ) a
    WHERE (v.workspace_id,v.dataset_id,v.revision) = (p_workspace_id,p_dataset_id,p_revision)
      AND (p_region IS NULL OR (char_length(p_region) BETWEEN 1 AND 100 AND p_region = btrim(p_region)))
$$;

REVOKE ALL ON FUNCTION workspace_api.read_workspaces() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION workspace_api.read_datasets(uuid) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION workspace_api.read_total(uuid,uuid,integer,text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION workspace_api.read_workspaces() TO authenticated;
GRANT EXECUTE ON FUNCTION workspace_api.read_datasets(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION workspace_api.read_total(uuid,uuid,integer,text) TO authenticated;
