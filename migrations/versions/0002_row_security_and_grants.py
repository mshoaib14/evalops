"""Row security per organization, immutability triggers, run claiming and role grants.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TENANT_TABLES = (
    "projects",
    "project_members",
    "api_keys",
    "datasets",
    "dataset_versions",
    "evaluation_cases",
    "case_payloads",
    "integrations",
    "judges",
    "judge_calibrations",
    "suites",
    "experiments",
    "experiment_runs",
    "evaluation_results",
    "human_reviews",
    "baselines",
    "quality_gates",
    "gate_evaluations",
    "traces",
    "trace_spans",
    "model_prices",
    "audit_events",
)
CURRENT_ORGANIZATION = "NULLIF(current_setting('app.current_organization', true), '')::uuid"
API_KEY_PREFIX = "NULLIF(current_setting('app.api_key_prefix', true), '')"
OWNER, APP, WORKER = "evalops_owner", "evalops_app", "evalops_worker"

# Rows that are written once and never changed.
IMMUTABLE = ("evaluation_cases", "case_payloads", "judges", "evaluation_results", "audit_events")

APP_GRANTS = {
    "SELECT, INSERT, UPDATE, DELETE": (
        "projects",
        "project_members",
        "api_keys",
        "datasets",
        "dataset_versions",
        "integrations",
        "judge_calibrations",
        "suites",
        "experiments",
        "experiment_runs",
        "human_reviews",
        "baselines",
        "quality_gates",
        "gate_evaluations",
        "traces",
        "trace_spans",
        "model_prices",
    ),
    "SELECT, INSERT, DELETE": ("case_payloads",),
    "SELECT, INSERT": ("organizations", "evaluation_cases", "judges", "evaluation_results", "audit_events"),
}
WORKER_GRANTS = {
    "SELECT": (
        "projects",
        "datasets",
        "dataset_versions",
        "evaluation_cases",
        "case_payloads",
        "integrations",
        "judges",
        "suites",
        "model_prices",
    ),
    "SELECT, UPDATE": ("experiments", "experiment_runs"),
    "SELECT, INSERT": ("evaluation_results", "traces", "trace_spans", "audit_events"),
}

CLAIM_RUNS = """
CREATE FUNCTION claim_runs(p_worker text, p_limit integer, p_lease_seconds integer)
RETURNS TABLE (run_id uuid, organization_id uuid)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    WITH locked AS (
        SELECT r.id, r.experiment_id, r.created_at, e.max_concurrency
        FROM experiment_runs r JOIN experiments e ON e.id = r.experiment_id
        WHERE e.status IN ('QUEUED', 'RUNNING', 'CANCELLING')
          AND ((r.status = 'PENDING' AND r.available_at <= now())
               OR (r.status IN ('CLAIMED', 'EVALUATING') AND r.lease_expires_at < now()))
        ORDER BY r.created_at
        LIMIT p_limit * 4
        FOR UPDATE OF r SKIP LOCKED
    ), active AS (
        SELECT a.experiment_id, count(*) AS n
        FROM experiment_runs a
        WHERE a.status IN ('CLAIMED', 'EXECUTING', 'EVALUATING') AND a.lease_expires_at >= now()
          AND a.experiment_id IN (SELECT experiment_id FROM locked)
        GROUP BY a.experiment_id
    ), chosen AS (
        SELECT ranked.id FROM (
            SELECT l.id, l.created_at,
                   row_number() OVER (PARTITION BY l.experiment_id ORDER BY l.created_at) AS position,
                   l.max_concurrency - coalesce(active.n, 0) AS room
            FROM locked l LEFT JOIN active USING (experiment_id)
        ) ranked
        WHERE ranked.position <= ranked.room
        ORDER BY ranked.created_at
        LIMIT p_limit
    )
    UPDATE experiment_runs r
    SET status = CASE WHEN r.status = 'EVALUATING' THEN 'EVALUATING' ELSE 'CLAIMED' END,
        lease_owner = p_worker,
        lease_expires_at = now() + make_interval(secs => p_lease_seconds)
    FROM chosen
    WHERE r.id = chosen.id
    RETURNING r.id, r.organization_id
$$
"""

# A run whose lease expired while calling the application is retried only when that is safe.
SWEEP_RUNS = """
CREATE FUNCTION sweep_expired_runs()
RETURNS TABLE (run_id uuid, organization_id uuid, experiment_id uuid, status text)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    UPDATE experiment_runs r
    SET status = CASE
            WHEN r.side_effects = 'unsafe' THEN 'UNKNOWN_OUTCOME'
            WHEN r.attempts >= e.max_attempts THEN 'FAILED'
            ELSE 'PENDING' END,
        error = CASE
            WHEN r.side_effects = 'unsafe' THEN 'worker stopped during an unsafe call; not retried'
            WHEN r.attempts >= e.max_attempts THEN 'worker stopped; no attempts left'
            ELSE r.error END,
        finished_at = CASE WHEN r.side_effects = 'unsafe' OR r.attempts >= e.max_attempts THEN now() END,
        lease_owner = NULL,
        lease_expires_at = NULL
    FROM experiments e
    WHERE e.id = r.experiment_id AND r.status = 'EXECUTING' AND r.lease_expires_at < now()
    RETURNING r.id, r.organization_id, r.experiment_id, r.status
$$
"""


def _row_security() -> None:
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (organization_id = {CURRENT_ORGANIZATION}) WITH CHECK (organization_id = {CURRENT_ORGANIZATION})"
        )
    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON organizations "
        f"USING (id = {CURRENT_ORGANIZATION}) WITH CHECK (id = {CURRENT_ORGANIZATION})"
    )
    # Before the tenant is known, an API key can be looked up by its public prefix, and only that row.
    op.execute(f"CREATE POLICY key_lookup ON api_keys FOR SELECT USING (key_prefix = {API_KEY_PREFIX})")
    # The claim and sweep functions run as the owner and must see every organization's runs.
    for table in ("experiments", "experiment_runs"):
        op.execute(f"CREATE POLICY owner_scheduling ON {table} TO {OWNER} USING (true) WITH CHECK (true)")


def _immutability() -> None:
    op.execute(
        """
        CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% rows cannot be changed', TG_TABLE_NAME;
        END
        $$
        """
    )
    for table in IMMUTABLE:
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION refuse_change()"
        )
    op.execute(
        "CREATE TRIGGER audit_events_no_delete BEFORE DELETE ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION refuse_change()"
    )
    op.execute(
        "CREATE TRIGGER audit_events_no_truncate BEFORE TRUNCATE ON audit_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()"
    )


def _grant(role: str, grants: dict[str, tuple[str, ...]]) -> str:
    lines = [f"GRANT USAGE ON SCHEMA public TO {role};"]
    lines += [f"GRANT {privileges} ON {', '.join(tables)} TO {role};" for privileges, tables in grants.items()]
    return "\n".join(lines)


def _grants() -> None:
    op.execute(CLAIM_RUNS)
    op.execute(SWEEP_RUNS)
    op.execute("REVOKE ALL ON FUNCTION claim_runs(text, integer, integer), sweep_expired_runs() FROM PUBLIC")
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP}') THEN
                {_grant(APP, APP_GRANTS)}
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{WORKER}') THEN
                {_grant(WORKER, WORKER_GRANTS)}
                GRANT SELECT ON organizations TO {WORKER};
                GRANT EXECUTE ON FUNCTION claim_runs(text, integer, integer), sweep_expired_runs() TO {WORKER};
            END IF;
        END
        $$
        """
    )


def upgrade() -> None:
    _row_security()
    _immutability()
    _grants()


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS sweep_expired_runs()")
    op.execute("DROP FUNCTION IF EXISTS claim_runs(text, integer, integer)")
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_truncate ON audit_events")
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_delete ON audit_events")
    for table in IMMUTABLE:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
    op.execute("DROP FUNCTION IF EXISTS refuse_change()")
    for table in ("experiments", "experiment_runs"):
        op.execute(f"DROP POLICY IF EXISTS owner_scheduling ON {table}")
    op.execute("DROP POLICY IF EXISTS key_lookup ON api_keys")
    for table in (*TENANT_TABLES, "organizations"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
