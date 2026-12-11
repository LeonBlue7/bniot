"""add is_system_admin to users table

Revision ID: e3f5a6b7c8d9
Revises: d2f4a5b6c7e8
Create Date: 2026-12-11 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'e3f5a6b7c8d9'
down_revision = 'd2f4a5b6c7e8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 添加 is_system_admin 字段，默认 false（普通租户管理员）
    op.add_column(
        'users',
        sa.Column('is_system_admin', sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.drop_column('users', 'is_system_admin')
