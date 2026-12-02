"""Hujjatlarga operatsiya turi qo'shiladi (Автотранспорт, Вагон, установка va h.k.).

Nega kerak: hisobotlar operatsiya turiga qarab ajraladi.
  - "Поставки и отгрузки" — faqat tashqi harakat (avtotransport, vagon)
  - "Переработка"        — faqat ustanovka bilan harakat
  - Излишки / Недостача  — inventarizatsiya tuzatishlari, alohida ko'rsatiladi

doc_type ro'yxati o'zgarmaydi: yo'nalish (kirim/chiqim) o'z joyida qoladi,
operatsiya esa alohida ustunda saqlanadi.

Revision ID: 0002_document_operation
Revises: 0001_baseline
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_document_operation"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

SCHEMA = "neftbaza"

# Operatsiya qaysi hujjat turi bilan birga kelishi mumkinligini baza o'zi tekshiradi
OPERATION_CHECK = """
    (doc_type IN ('receipt', 'shipment') AND operation IN ('auto', 'wagon', 'unit'))
 OR (doc_type = 'transfer'  AND operation = 'transfer')
 OR (doc_type = 'inventory' AND operation IN ('surplus', 'shortage'))
 OR (doc_type = 'blending'  AND operation = 'blending')
"""


def upgrade() -> None:
    # 1-qadam: ustunni NULL ruxsat bilan qo'shamiz (mavjud qatorlar buzilmasin)
    op.add_column(
        "documents",
        sa.Column("operation", sa.Text(), nullable=True,
                  comment="Operatsiya turi: auto, wagon, unit, transfer, surplus, shortage, blending"),
        schema=SCHEMA,
    )

    # 2-qadam: eski hujjatlarga mos qiymat yozamiz.
    # Avvalgi hujjatlar avtotransport bilan kiritilgan deb hisoblanadi.
    op.execute(f"""
        UPDATE {SCHEMA}.documents SET operation = CASE doc_type
            WHEN 'transfer'  THEN 'transfer'
            WHEN 'inventory' THEN 'surplus'
            WHEN 'blending'  THEN 'blending'
            ELSE 'auto'
        END
        WHERE operation IS NULL
    """)

    # 3-qadam: endi majburiy qilamiz va tekshiruvni yoqamiz
    op.alter_column("documents", "operation", nullable=False, schema=SCHEMA)
    op.create_check_constraint("documents_operation_check", "documents",
                               OPERATION_CHECK, schema=SCHEMA)

    # Hisobotlar sana va operatsiya bo'yicha so'raydi — indeks qo'shamiz
    op.create_index("documents_date_operation_idx", "documents",
                    ["depot_id", "doc_date", "operation"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("documents_date_operation_idx", "documents", schema=SCHEMA)
    op.drop_constraint("documents_operation_check", "documents",
                       type_="check", schema=SCHEMA)
    op.drop_column("documents", "operation", schema=SCHEMA)
