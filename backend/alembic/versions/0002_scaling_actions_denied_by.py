"""scaling_actions.denied_by

Audit trail for denied scaling intents: when the shield blocks an intent
(cooldown, replica bounds), the row now records WHICH invariant denied it,
instead of the reason surviving only in structured logs.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27 23:52:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain ADD COLUMN: natively supported by Postgres and sqlite (>=3.35),
    # and avoids batch_alter_table's table-copy reflection, which trips over
    # the async aiosqlite adapter (sqlalche.me/e/21/e3q8) in the sqlite sim.
    op.add_column(
        'scaling_actions',
        sa.Column('denied_by', sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('scaling_actions') as batch_op:
        batch_op.drop_column('denied_by')
