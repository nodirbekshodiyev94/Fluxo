"""Boshlang'ich holat: database/schema.sql bilan yaratilgan sxema.

Bu migratsiya hech narsa o'zgartirmaydi. U faqat boshlang'ich nuqtani belgilaydi,
shundan keyingi barcha o'zgarishlar migratsiyalar orqali kiritiladi.

Revision ID: 0001_baseline
Create Date: 2026-12-02
"""
from alembic import op  # noqa: F401
import sqlalchemy as sa  # noqa: F401

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
