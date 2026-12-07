"""Rezervuarning o'lchov holati (kalibrovka) serverga ko'chiriladi.

Shu paytgacha rezervuardagi mahsulot miqdori prototipda, brauzerda saqlanardi;
server esa qoldiqni faqat harakatlar jurnalidan hisoblardi. Natijada
Ma'lumotnomalardagi son va Boshqaruv panelidagi son bir-biriga mos kelmasdi.

Endi o'lchov natijasi rezervuar yozuvida turadi va qoldiq quyidagicha
hisoblanadi:

    qoldiq = oxirgi o'lchovdagi sof og'irlik
             + o'lchovdan keyingi kirimlar
             - o'lchovdan keyingi chiqimlar

Operator smena oxirida rezervuarni qo'lda o'lchab, yangi qiymatni kiritadi —
shunda hisob yangi o'lchovdan boshlanadi.

Qo'shiladigan ustunlar:
  measured_level_cm  — umumiy sath, sm
  measured_volume_l  — umumiy hajm, litr
  measured_net_l     — mahsulotning sof hajmi, litr
  measured_net_kg    — mahsulotning sof og'irligi, kg
  measured_density   — o'lchov paytidagi zichlik, kg/l
  measured_at        — o'lchov vaqti (shundan keyingi harakatlar qo'shiladi)
  capacity_label     — rezervuar hajmining belgisi, masalan "V-1000"

Revision ID: 0005_tank_measurement
Revises: 0004_ref_details
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_tank_measurement"
down_revision = "0004_ref_details"
branch_labels = None
depends_on = None

SCHEMA = "neftbaza"

COLUMNS = (
    ("measured_level_cm", sa.Numeric(10, 2), "Umumiy sath, sm"),
    ("measured_volume_l", sa.Numeric(14, 3), "Umumiy hajm, litr"),
    ("measured_net_l", sa.Numeric(14, 3), "Mahsulotning sof hajmi, litr"),
    ("measured_net_kg", sa.Numeric(14, 3), "Mahsulotning sof og'irligi, kg"),
    ("measured_density", sa.Numeric(9, 4), "O'lchov paytidagi zichlik, kg/l"),
    ("capacity_label", sa.String(40), "Rezervuar hajmi belgisi, masalan V-1000"),
)


def upgrade() -> None:
    for name, type_, comment in COLUMNS:
        op.add_column(
            "tanks",
            sa.Column(name, type_, nullable=True, comment=comment),
            schema=SCHEMA,
        )
    op.add_column(
        "tanks",
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True,
                  comment="O'lchov vaqti; qoldiq shundan keyingi harakatlar bilan hisoblanadi"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("tanks", "measured_at", schema=SCHEMA)
    for name, _type, _comment in reversed(COLUMNS):
        op.drop_column("tanks", name, schema=SCHEMA)
