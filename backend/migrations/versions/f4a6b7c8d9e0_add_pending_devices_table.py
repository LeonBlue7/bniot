"""add pending_devices table

Revision ID: f4a6b7c8d9e0
Revises: e3f5a6b7c8d9
Create Date: 2026-12-11 11:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'f4a6b7c8d9e0'
down_revision = 'e3f5a6b7c8d9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'pending_devices',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('device_id', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='pending'),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('message_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_message_type', sa.String(length=20), nullable=True),
        sa.Column('protocol_version', sa.String(length=10), nullable=True),
        sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_device_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_device_id'], ['devices.id'], ondelete='SET NULL'),
        sa.UniqueConstraint('device_id', name='uq_pending_devices_device_id'),
    )
    op.create_index('idx_pending_devices_status', 'pending_devices', ['status'])
    op.create_index('idx_pending_devices_last_seen', 'pending_devices', ['last_seen_at'])


def downgrade() -> None:
    op.drop_index('idx_pending_devices_last_seen', table_name='pending_devices')
    op.drop_index('idx_pending_devices_status', table_name='pending_devices')
    op.drop_table('pending_devices')
