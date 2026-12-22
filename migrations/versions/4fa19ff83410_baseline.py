"""baseline

Revision ID: 4fa19ff83410
Revises:
Create Date: 2026-12-22 14:50:47.041045

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4fa19ff83410"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "monitor_state",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "stores",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("store_code", sa.String(length=32), nullable=False),
        sa.Column("pc_name", sa.String(length=64), nullable=True),
        sa.Column("ip_local", sa.String(length=64), nullable=True),
        sa.Column("ip_tunnel", sa.String(length=64), nullable=True),
        sa.Column("wan_dns", sa.String(length=255), nullable=True),
        sa.Column("region", sa.String(length=64), nullable=True),
        sa.Column("area", sa.String(length=128), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("geocode_address", sa.Text(), nullable=True),
        sa.Column("geocode_status", sa.String(length=32), nullable=True),
        sa.Column("geocode_error", sa.Text(), nullable=True),
        sa.Column("geocoded_at", sa.DateTime(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_stores_area"), "stores", ["area"], unique=False)
    op.create_index(op.f("ix_stores_geocode_status"), "stores", ["geocode_status"], unique=False)
    op.create_index(op.f("ix_stores_id"), "stores", ["id"], unique=False)
    op.create_index(op.f("ix_stores_ip_tunnel"), "stores", ["ip_tunnel"], unique=False)
    op.create_index(op.f("ix_stores_region"), "stores", ["region"], unique=False)
    op.create_index(op.f("ix_stores_store_code"), "stores", ["store_code"], unique=True)
    op.create_index(op.f("ix_stores_wan_dns"), "stores", ["wan_dns"], unique=False)
    op.create_table(
        "incidents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=False),
        sa.Column("incident_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("alert_sent", sa.Boolean(), nullable=False),
        sa.Column("recovery_sent", sa.Boolean(), nullable=False),
        sa.Column("alert_sent_at", sa.DateTime(), nullable=True),
        sa.Column("last_reminder_at", sa.DateTime(), nullable=True),
        sa.Column("reminder_count", sa.Integer(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_incidents_incident_type"), "incidents", ["incident_type"], unique=False)
    op.create_index(op.f("ix_incidents_status"), "incidents", ["status"], unique=False)
    op.create_index(op.f("ix_incidents_store_id"), "incidents", ["store_id"], unique=False)
    op.create_table(
        "store_status",
        sa.Column("store_id", sa.Integer(), nullable=False),
        sa.Column("wan_status", sa.String(length=16), nullable=False),
        sa.Column("tunnel_status", sa.String(length=16), nullable=False),
        sa.Column("overall_status", sa.String(length=16), nullable=False),
        sa.Column("wan_fail_count", sa.Integer(), nullable=False),
        sa.Column("tunnel_fail_count", sa.Integer(), nullable=False),
        sa.Column("wan_success_count", sa.Integer(), nullable=False),
        sa.Column("tunnel_success_count", sa.Integer(), nullable=False),
        sa.Column("wan_down_window", sa.Text(), nullable=False),
        sa.Column("tunnel_down_window", sa.Text(), nullable=False),
        sa.Column("last_check_at", sa.DateTime(), nullable=True),
        sa.Column("last_changed_at", sa.DateTime(), nullable=True),
        sa.Column("last_alert_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
        ),
        sa.PrimaryKeyConstraint("store_id"),
    )
    op.create_index(op.f("ix_store_status_overall_status"), "store_status", ["overall_status"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_store_status_overall_status"), table_name="store_status")
    op.drop_table("store_status")
    op.drop_index(op.f("ix_incidents_store_id"), table_name="incidents")
    op.drop_index(op.f("ix_incidents_status"), table_name="incidents")
    op.drop_index(op.f("ix_incidents_incident_type"), table_name="incidents")
    op.drop_table("incidents")
    op.drop_index(op.f("ix_stores_wan_dns"), table_name="stores")
    op.drop_index(op.f("ix_stores_store_code"), table_name="stores")
    op.drop_index(op.f("ix_stores_region"), table_name="stores")
    op.drop_index(op.f("ix_stores_ip_tunnel"), table_name="stores")
    op.drop_index(op.f("ix_stores_id"), table_name="stores")
    op.drop_index(op.f("ix_stores_geocode_status"), table_name="stores")
    op.drop_index(op.f("ix_stores_area"), table_name="stores")
    op.drop_table("stores")
    op.drop_table("monitor_state")
