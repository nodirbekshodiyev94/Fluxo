"""Hujjat modelini kengaytirish: nakladnoy va fakt miqdorlari, transport ma'lumotlari, me'yorlar.

Nima qilinadi:
  1. Zichlik birligi kg/m3 dan kg/l ga o'tkaziladi (0.833 ko'rinishida — ishda shunday ishlatiladi).
  2. Hujjat sarlavhasiga TTN, yuk holati, transport va qurilma maydonlari qo'shiladi.
  3. Hujjat qatoriga nakladnoy va fakt miqdorlari hamda hisoblangan natijalar qo'shiladi.
  4. Ikkita yangi spravochnik: me'yoriy yo'qotish va yordamchi ro'yxatlar
     (avtomobil, pritsep, haydovchi, yo'nalish, viloyat).

Revision ID: 0003_document_details
Revises: 0002_document_operation
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_document_details"
down_revision = "0002_document_operation"
branch_labels = None
depends_on = None

SCHEMA = "neftbaza"

# Hujjat sarlavhasidagi yangi maydonlar: (nomi, turi, izoh)
DOCUMENT_COLUMNS = [
    ("ref_number", sa.Text(), "TTN / nakladnoy / order raqami"),
    ("ref_date", sa.Date(), "TTN yoki nakladnoy sanasi"),
    ("cargo_status", sa.Text(), "Yuk holati: on_road (yo'lda) yoki arrived (yetib kelgan)"),
    ("from_place", sa.Text(), "Jo'natish joyi"),
    ("destination", sa.Text(), "Yo'nalish (manzil)"),
    ("region", sa.Text(), "Viloyat"),
    ("auto_number", sa.Text(), "Avtomobil raqami"),
    ("trailer_number", sa.Text(), "Pritsep raqami"),
    ("driver", sa.Text(), "Haydovchi F.I.Sh."),
    ("wagon_number", sa.Text(), "Vagon raqami"),
    ("wagon_type", sa.Text(), "Vagon tipi"),
    ("tare_kg", sa.Numeric(14, 3), "Vagon tarasi, kg"),
    ("tonnage", sa.Numeric(14, 3), "Vagon tonnaji"),
    ("invoice_net_kg", sa.Numeric(14, 3), "Nakladnoy bo'yicha netto, kg"),
    ("date_departed", sa.Date(), "Yo'lga chiqqan sana"),
    ("date_arrived", sa.Date(), "Yetib kelgan sana"),
    ("installation_name", sa.Text(), "Qurilma nomi"),
    ("cause_type", sa.Text(), "Sabab turi (ortiqcha/kamomad uchun)"),
    ("note", sa.Text(), "Izoh"),
]

# Hujjat qatoridagi yangi maydonlar
LINE_COLUMNS = [
    ("doc_density", sa.Numeric(9, 4), "Nakladnoy bo'yicha zichlik, kg/l"),
    ("doc_volume_l", sa.Numeric(14, 3), "Nakladnoy bo'yicha miqdor, litr"),
    ("fact_mass_kg", sa.Numeric(14, 3), "Fakt bo'yicha miqdor, kg"),
    ("fact_density", sa.Numeric(9, 4), "Fakt bo'yicha zichlik, kg/l"),
    ("fact_volume_l", sa.Numeric(14, 3), "Fakt bo'yicha miqdor, litr"),
    ("fill_height_mm", sa.Integer(), "Vagondagi quyilish balandligi, mm"),
    ("temperature_c", sa.Numeric(5, 2), "Harorat, °C"),
    ("diff_kg", sa.Numeric(14, 3), "Farq: fakt - nakladnoy, kg"),
    ("norm_pct", sa.Numeric(6, 3), "Qo'llanilgan me'yor, %"),
    ("tolerance_kg", sa.Numeric(14, 3), "Ruxsat etilgan chegara, kg"),
    ("shortage_surplus_kg", sa.Numeric(14, 3), "Me'yordan ortiq kamomad (-) / ortiqcha (+), kg"),
    ("accepted_kg", sa.Numeric(14, 3), "Qoldiqqa yoziladigan miqdor, kg"),
]


def upgrade() -> None:
    # --- 1. Zichlik: kg/m3 -> kg/l -------------------------------------
    # Eski cheklov zichlikni butun son sifatida kutadi, avval uni olib tashlaymiz
    op.execute(f"ALTER TABLE {SCHEMA}.products DROP CONSTRAINT IF EXISTS products_density_check")
    op.execute(f"ALTER TABLE {SCHEMA}.measurements DROP CONSTRAINT IF EXISTS measurements_density_check")
    op.alter_column("products", "density", type_=sa.Numeric(9, 4),
                    comment="Zichlik, kg/l", schema=SCHEMA)
    op.alter_column("measurements", "density", type_=sa.Numeric(9, 4),
                    comment="Zichlik, kg/l", schema=SCHEMA)
    # 745 -> 0.745. 10 dan kichik qiymatlar allaqachon kg/l da deb hisoblanadi.
    op.execute(f"UPDATE {SCHEMA}.products SET density = density / 1000 WHERE density >= 10")
    op.execute(f"UPDATE {SCHEMA}.measurements SET density = density / 1000 WHERE density >= 10")
    op.create_check_constraint("products_density_check", "products",
                               "density > 0 AND density < 10", schema=SCHEMA)
    op.create_check_constraint("measurements_density_check", "measurements",
                               "density IS NULL OR (density > 0 AND density < 10)", schema=SCHEMA)

    # --- 2. Hujjat sarlavhasi ------------------------------------------
    for name, type_, comment in DOCUMENT_COLUMNS:
        op.add_column("documents", sa.Column(name, type_, nullable=True, comment=comment),
                      schema=SCHEMA)
    op.create_check_constraint(
        "documents_cargo_status_check", "documents",
        "cargo_status IS NULL OR cargo_status IN ('on_road', 'arrived')", schema=SCHEMA)

    # --- 3. Hujjat qatori ----------------------------------------------
    for name, type_, comment in LINE_COLUMNS:
        op.add_column("document_lines", sa.Column(name, type_, nullable=True, comment=comment),
                      schema=SCHEMA)

    # --- 4. Me'yoriy yo'qotish spravochnigi -----------------------------
    op.create_table(
        "loss_norms",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("depot_id", sa.Integer(), sa.ForeignKey(f"{SCHEMA}.depots.id"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey(f"{SCHEMA}.products.id"), nullable=False),
        sa.Column("percent", sa.Numeric(6, 3), nullable=False),
        sa.CheckConstraint("percent >= 0 AND percent <= 100", name="loss_norms_percent_check"),
        sa.UniqueConstraint("depot_id", "product_id", name="loss_norms_unique"),
        schema=SCHEMA,
        comment="Mahsulot bo'yicha ruxsat etilgan yo'qotish me'yori, %",
    )

    # --- 5. Yordamchi ro'yxatlar (avto, pritsep, haydovchi, joy, viloyat) ---
    op.create_table(
        "lookup_values",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.CheckConstraint(
            "kind IN ('auto', 'trailer', 'driver', 'place', 'region', 'installation')",
            name="lookup_values_kind_check"),
        sa.UniqueConstraint("kind", "value", name="lookup_values_unique"),
        schema=SCHEMA,
        comment="Oddiy ro'yxatlar: avtomobil, pritsep, haydovchi, joy, viloyat, qurilma",
    )


def downgrade() -> None:
    op.drop_table("lookup_values", schema=SCHEMA)
    op.drop_table("loss_norms", schema=SCHEMA)

    for name, _type, _comment in LINE_COLUMNS:
        op.drop_column("document_lines", name, schema=SCHEMA)

    op.drop_constraint("documents_cargo_status_check", "documents", type_="check", schema=SCHEMA)
    for name, _type, _comment in DOCUMENT_COLUMNS:
        op.drop_column("documents", name, schema=SCHEMA)

    op.execute(f"ALTER TABLE {SCHEMA}.products DROP CONSTRAINT IF EXISTS products_density_check")
    op.execute(f"ALTER TABLE {SCHEMA}.measurements DROP CONSTRAINT IF EXISTS measurements_density_check")
    op.execute(f"UPDATE {SCHEMA}.products SET density = density * 1000 WHERE density < 10")
    op.execute(f"UPDATE {SCHEMA}.measurements SET density = density * 1000 WHERE density < 10")
    op.alter_column("products", "density", type_=sa.Numeric(8, 3), comment="Zichlik, kg/m3",
                    schema=SCHEMA)
    op.alter_column("measurements", "density", type_=sa.Numeric(8, 3), comment="Zichlik, kg/m3",
                    schema=SCHEMA)
    op.create_check_constraint("products_density_check", "products", "density > 0", schema=SCHEMA)
    op.create_check_constraint("measurements_density_check", "measurements", "density > 0",
                               schema=SCHEMA)
