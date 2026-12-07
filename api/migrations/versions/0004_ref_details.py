"""Spravochniklarni prototip modeliga moslash.

Prototipda bor, API da yo'q bo'lgan maydonlar qo'shiladi — ularsiz
Ma'lumotnomalar sahifasidagi ma'lumot saqlanmay yo'qolardi:

  1. tanks.kind          — rezervuar turi (RVS / RGS)
  2. products.depot_id   — nomenklatura neftbazaga biriktiriladi
                           (bo'sh bo'lsa barcha bazalarda ko'rinadi)
  3. lookup_values.note  — ro'yxat yozuviga qo'shimcha izoh.
                           Avtomobil va pritsep uchun — tashkilot nomi,
                           tashkilot uchun — STIR (INN).
  4. products.is_active, counterparties.is_active — arxivga olish uchun.
     Bu yozuvlar o'chirilmaydi, chunki ular eski hujjatlarga bog'langan:
     arxivga olinganda yangi hujjatlarda tanlanmaydi, lekin tarix buzilmaydi.

Shuningdek lookup_values ga "organization" turi qo'shiladi: prototipdagi
Tashkilotlar spravochnigi shu orqali saqlanadi, alohida jadval ochmasdan.

Revision ID: 0004_ref_details
Revises: 0003_document_details
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_ref_details"
down_revision = "0003_document_details"
branch_labels = None
depends_on = None

SCHEMA = "neftbaza"


def upgrade() -> None:
    op.add_column(
        "tanks",
        sa.Column("kind", sa.String(20), nullable=True,
                  comment="Rezervuar turi: RVS, RGS va hokazo"),
        schema=SCHEMA,
    )
    op.add_column(
        "products",
        sa.Column("depot_id", sa.Integer, nullable=True,
                  comment="Biriktirilgan neftbaza; bo'sh bo'lsa — barcha bazalarda"),
        schema=SCHEMA,
    )
    op.create_foreign_key(
        "products_depot_id_fkey", "products", "depots",
        ["depot_id"], ["id"],
        source_schema=SCHEMA, referent_schema=SCHEMA,
    )
    op.add_column(
        "lookup_values",
        sa.Column("note", sa.String(200), nullable=True,
                  comment="Qo'shimcha izoh: avtomobil/pritsep uchun tashkilot, "
                          "tashkilot uchun STIR"),
        schema=SCHEMA,
    )
    for table in ("products", "counterparties"):
        op.add_column(
            table,
            sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true(),
                      comment="Arxivga olinmagan yozuv yangi hujjatlarda tanlanadi"),
            schema=SCHEMA,
        )

    # Ro'yxat turlariga "organization" qo'shiladi: prototipdagi Tashkilotlar
    # spravochnigi shu turda saqlanadi.
    op.drop_constraint("lookup_values_kind_check", "lookup_values",
                       schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "lookup_values_kind_check", "lookup_values",
        "kind IN ('auto','trailer','driver','place','region','installation','organization')",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("lookup_values_kind_check", "lookup_values",
                       schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "lookup_values_kind_check", "lookup_values",
        "kind IN ('auto','trailer','driver','place','region','installation')",
        schema=SCHEMA,
    )
    for table in ("counterparties", "products"):
        op.drop_column(table, "is_active", schema=SCHEMA)
    op.drop_column("lookup_values", "note", schema=SCHEMA)
    op.drop_constraint("products_depot_id_fkey", "products",
                       schema=SCHEMA, type_="foreignkey")
    op.drop_column("products", "depot_id", schema=SCHEMA)
    op.drop_column("tanks", "kind", schema=SCHEMA)
