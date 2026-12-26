"""Unapplied draft: device receipts and explicit device observation provenance.

No activation or qualification of the f4/a2m/a2n ancestry. Real PG catalogs,
constraint, concurrency and recovery tests are required before application.
"""

import sqlalchemy as sa
from alembic import op

revision = "a2f2026120601"
down_revision = "a2n2026112301"
branch_labels = None
depends_on = None


def upgrade():
    # Existing checks were unnamed. Require one catalog match per constrained
    # column and quote its name; never assume PostgreSQL-generated name suffixes.
    op.execute("""
    DO $$ DECLARE names text[]; source_col smallint; state_col smallint;
    BEGIN
      SELECT attnum INTO STRICT source_col FROM pg_attribute
        WHERE attrelid='public.monitoring_observations'::regclass AND attname='source';
      SELECT attnum INTO STRICT state_col FROM pg_attribute
        WHERE attrelid='public.monitoring_observations'::regclass AND attname='state';
      SELECT array_agg(conname) INTO names FROM pg_constraint
        WHERE conrelid='public.monitoring_observations'::regclass AND contype='c'
        AND conkey=ARRAY[source_col];
      IF COALESCE(cardinality(names),0) <> 1 THEN RAISE EXCEPTION 'Source constraint requires review'; END IF;
      EXECUTE format('ALTER TABLE public.monitoring_observations DROP CONSTRAINT %I',names[1]);
      SELECT array_agg(conname) INTO names FROM pg_constraint
        WHERE conrelid='public.monitoring_observations'::regclass AND contype='c'
        AND state_col=ANY(conkey);
      IF COALESCE(cardinality(names),0) <> 1 THEN RAISE EXCEPTION 'State constraint requires review'; END IF;
      EXECUTE format('ALTER TABLE public.monitoring_observations DROP CONSTRAINT %I',names[1]);
    END $$;
    """)
    op.create_check_constraint(
        "ck_observation_source_v2",
        "monitoring_observations",
        "source IN ('operator_import','device_agent')",
    )
    op.create_check_constraint(
        "ck_observation_shape_v2",
        "monitoring_observations",
        "(kind = 'usb' AND duration_seconds = 0 AND state IS NOT NULL AND ended_at IS NULL AND state IN ('attached','detached') AND identity IS NULL) OR (kind = 'activity' AND duration_seconds > 0 AND state IS NOT NULL AND ended_at IS NOT NULL AND state IN ('ACTIVE','IDLE','LOCKED','BREAK','OFFLINE','UNKNOWN') AND identity IS NULL) OR (kind IN ('application','domain') AND duration_seconds > 0 AND ended_at IS NOT NULL AND identity IS NOT NULL AND state IS NULL)",
    )
    op.create_table(
        "monitoring_device_receipts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("session_ref", sa.Uuid(), nullable=False),
        sa.Column("policy_epoch", sa.Integer(), nullable=False),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column(
            "observation_id",
            sa.Uuid(),
            sa.ForeignKey("monitoring_observations.id", ondelete="CASCADE"),
            unique=True,
        ),
        sa.Column(
            "screenshot_id",
            sa.Uuid(),
            sa.ForeignKey("monitoring_private_screenshots.id", ondelete="CASCADE"),
            unique=True,
        ),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("device_id", "kind", "event_id", name="uq_device_telemetry_event"),
        sa.CheckConstraint(
            "policy_epoch > 0 AND length(payload_digest) = 64", name="ck_telemetry_binding"
        ),
        sa.CheckConstraint("expires_at > received_at", name="ck_telemetry_expiry"),
        sa.CheckConstraint(
            "(kind='activity' AND observation_id IS NOT NULL AND screenshot_id IS NULL) OR (kind='screenshot' AND screenshot_id IS NOT NULL AND observation_id IS NULL)",
            name="ck_telemetry_target",
        ),
    )
    op.create_index(
        "ix_monitoring_device_receipts_device_id", "monitoring_device_receipts", ["device_id"]
    )
    op.create_index(
        "ix_monitoring_device_receipts_expires_at", "monitoring_device_receipts", ["expires_at"]
    )


def downgrade():
    raise RuntimeError("Device receipt/provenance recovery requires explicit archival review")
