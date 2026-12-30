-- Executable design for the first private, read-only slice. No production migration.
CREATE SCHEMA pilot;
CREATE TABLE pilot.workspaces (
    id uuid PRIMARY KEY,
    organization_id uuid NOT NULL,
    expires_at timestamptz
);
CREATE TABLE pilot.memberships (
    workspace_id uuid REFERENCES pilot.workspaces,
    actor_id uuid NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (workspace_id, actor_id)
);
CREATE INDEX membership_actor ON pilot.memberships (actor_id, workspace_id) WHERE revoked_at IS NULL;
CREATE TABLE pilot.datasets (
    workspace_id uuid NOT NULL,
    id uuid NOT NULL,
    owner_id uuid NOT NULL,
    filename text NOT NULL,
    deleted_at timestamptz,
    PRIMARY KEY (workspace_id, id),
    FOREIGN KEY (workspace_id, owner_id) REFERENCES pilot.memberships (workspace_id, actor_id)
);
CREATE TABLE pilot.versions (
    workspace_id uuid NOT NULL,
    dataset_id uuid NOT NULL,
    revision integer CHECK (revision > 0),
    PRIMARY KEY (workspace_id, dataset_id, revision),
    FOREIGN KEY (workspace_id, dataset_id) REFERENCES pilot.datasets
);
-- Stand-in for typed records. Object storage needs independent authorization.
CREATE TABLE pilot.sales (
    workspace_id uuid NOT NULL,
    dataset_id uuid NOT NULL,
    revision integer NOT NULL,
    row_no integer NOT NULL,
    region text NOT NULL,
    amount numeric(18,2) NOT NULL,
    PRIMARY KEY (workspace_id, dataset_id, revision, row_no),
    FOREIGN KEY (workspace_id, dataset_id, revision) REFERENCES pilot.versions
);
CREATE TABLE pilot.runs (
    workspace_id uuid NOT NULL,
    id uuid NOT NULL,
    dataset_id uuid NOT NULL,
    revision integer NOT NULL,
    request_id uuid NOT NULL,
    PRIMARY KEY (workspace_id, id),
    UNIQUE (workspace_id, dataset_id, revision, request_id),
    FOREIGN KEY (workspace_id, dataset_id, revision) REFERENCES pilot.versions
);
CREATE TABLE pilot.outputs (
    workspace_id uuid NOT NULL,
    run_id uuid NOT NULL,
    kind text CHECK (kind IN ('answer','dashboard','report','evaluation','event','cache')),
    sequence_no integer NOT NULL CHECK (sequence_no > 0),
    payload jsonb NOT NULL,
    PRIMARY KEY (workspace_id, run_id, kind, sequence_no),
    FOREIGN KEY (workspace_id, run_id) REFERENCES pilot.runs
);

ALTER TABLE pilot.memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE pilot.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE pilot.datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE pilot.versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pilot.sales ENABLE ROW LEVEL SECURITY;
ALTER TABLE pilot.runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE pilot.outputs ENABLE ROW LEVEL SECURITY;

CREATE POLICY own_membership ON pilot.memberships FOR SELECT TO lumina_reader
    USING (actor_id = (SELECT auth.uid()) AND revoked_at IS NULL);
CREATE POLICY active_workspace ON pilot.workspaces FOR SELECT TO lumina_reader
    USING ((expires_at IS NULL OR expires_at > statement_timestamp())
           AND EXISTS (SELECT FROM pilot.memberships m WHERE m.workspace_id = workspaces.id));
CREATE POLICY private_dataset ON pilot.datasets FOR SELECT TO lumina_reader
    USING (owner_id = (SELECT auth.uid()) AND deleted_at IS NULL
           AND EXISTS (SELECT FROM pilot.workspaces w WHERE w.id = datasets.workspace_id));
CREATE POLICY visible_version ON pilot.versions FOR SELECT TO lumina_reader
    USING (EXISTS (SELECT FROM pilot.datasets d
        WHERE (d.workspace_id, d.id) = (versions.workspace_id, versions.dataset_id)));
CREATE POLICY visible_sales ON pilot.sales FOR SELECT TO lumina_reader
    USING (EXISTS (SELECT FROM pilot.versions v
        WHERE (v.workspace_id, v.dataset_id, v.revision) = (sales.workspace_id, sales.dataset_id, sales.revision)));
CREATE POLICY visible_run ON pilot.runs FOR SELECT TO lumina_reader
    USING (EXISTS (SELECT FROM pilot.versions v
        WHERE (v.workspace_id, v.dataset_id, v.revision) = (runs.workspace_id, runs.dataset_id, runs.revision)));
CREATE POLICY visible_output ON pilot.outputs FOR SELECT TO lumina_reader
    USING (EXISTS (SELECT FROM pilot.runs r
        WHERE (r.workspace_id, r.id) = (outputs.workspace_id, outputs.run_id)));
GRANT USAGE ON SCHEMA pilot TO lumina_reader;
GRANT SELECT ON pilot.workspaces, pilot.memberships, pilot.datasets, pilot.versions,
    pilot.sales, pilot.runs, pilot.outputs TO lumina_reader;
