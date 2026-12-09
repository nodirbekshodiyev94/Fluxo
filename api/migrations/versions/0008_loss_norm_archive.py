"""Me'yoriy yo'qotishni o'chirish — arxivlash (T6).

Avval interfeysda o'chirilgan me'yor serverda qolardi (DELETE yo'q edi) va
keyingi yuklashda qaytib chiqardi. Jismonan o'chirish ham to'g'ri emas:
me'yor kim tomonidan, qachon olib tashlanganini audit jurnali bilan birga
ko'rish kerak. Shuning uchun loss_norms jadvaliga is_active ustuni qo'shiladi.

  * Mavjud qatorlar o'zgarmaydi — hammasi faol (standart qiymat true).
  * Eski hujjatlar ta'sirlanmaydi: qo'llangan foiz hujjat qatorida (norm_pct).
  * downgrade ustunni olib tashlaydi.

Revision ID: 0008_loss_norm_archive
Revises: 0007_shift_unlock
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_loss_norm_archive"
down_revision = "0007_shift_unlock"
branch_labels = None
depends_on = None

SCHEMA = "neftbaza"


def upgrade() -> None:
    op.add_column(
        "loss_norms",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("loss_norms", "is_active", schema=SCHEMA)
