"""Smena moduli: yopilgan smenani vaqtincha ochib berish serverda saqlanadi.

Avval administratorning "ruxsat berish" tugmasi faqat brauzer xotirasiga
yozardi — boshqa kompyuterda yoki sahifa yangilanganda ruxsat yo'qolardi,
server esa yopilgan smenaga hujjat yozishni baribir rad etardi.

Ikki o'zgarish:

  1. shifts.unlocked_until / unlocked_by — ruxsat qachongacha amal qiladi va
     uni kim bergan. Muddat o'tgach smena o'z-o'zidan qulflanadi: alohida
     "yopish" jarayoni kerak emas, chunki har bir tekshiruv vaqtni now()
     bilan solishtiradi. Ruxsat tarixi audit_log da saqlanadi.

  2. check_shift_open() triggeri — yopilgan, lekin ruxsat muddati hali
     tugamagan smenaga provodkani ham qabul qiladi. Busiz ochib berilgan
     smenaga unutilgan hujjatni kiritib bo'lmasdi: hujjat yaratilardi,
     lekin provodkada baza uni rad etardi.

Revision ID: 0007_shift_unlock
Revises: 0006_users
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_shift_unlock"
down_revision = "0006_users"
branch_labels = None
depends_on = None

SCHEMA = "neftbaza"

# Trigger funksiyasining yangi ko'rinishi
NEW_CHECK = f"""
CREATE OR REPLACE FUNCTION {SCHEMA}.check_shift_open() RETURNS trigger
LANGUAGE plpgsql
SET search_path = neftbaza, public
AS $$
BEGIN
  -- Ochiq smenaga, yoki administrator vaqtincha ochib bergan yopiq smenaga
  -- (ruxsat muddati tugamagan bo'lsa) provodka qilish mumkin
  IF NOT EXISTS (
    SELECT 1 FROM shifts
     WHERE id = NEW.shift_id
       AND (status = 'open'
            OR (status = 'closed' AND unlocked_until > now()))
  ) THEN
    RAISE EXCEPTION 'Smena % yopilgan — provodka taqiqlangan. '
                    'Administrator smenani vaqtincha ochib berishi kerak', NEW.shift_id;
  END IF;
  RETURN NEW;
END $$;
"""

# 0006 gacha bo'lgan asl ko'rinish (database/schema.sql dagidek) — downgrade uchun
OLD_CHECK = f"""
CREATE OR REPLACE FUNCTION {SCHEMA}.check_shift_open() RETURNS trigger
LANGUAGE plpgsql
SET search_path = neftbaza, public
AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM shifts WHERE id = NEW.shift_id AND status = 'open') THEN
    RAISE EXCEPTION 'Smena % yopilgan — provodka taqiqlangan', NEW.shift_id;
  END IF;
  RETURN NEW;
END $$;
"""


def upgrade() -> None:
    op.add_column(
        "shifts",
        sa.Column("unlocked_until", sa.DateTime(timezone=True), nullable=True,
                  comment="Yopilgan smena shu vaqtgacha tahrirlashga ochiq"),
        schema=SCHEMA,
    )
    op.add_column(
        "shifts",
        sa.Column("unlocked_by", sa.Integer, nullable=True,
                  comment="Ruxsat bergan administrator"),
        schema=SCHEMA,
    )
    op.create_foreign_key(
        "shifts_unlocked_by_fkey", "shifts", "users",
        ["unlocked_by"], ["id"], source_schema=SCHEMA, referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )
    # Ruxsat faqat yopilgan smenada ma'noga ega: ochiq smena baribir ochiq
    op.create_check_constraint(
        "shifts_unlock_only_closed", "shifts",
        "unlocked_until IS NULL OR status = 'closed'",
        schema=SCHEMA,
    )
    op.execute(NEW_CHECK)


def downgrade() -> None:
    op.execute(OLD_CHECK)
    op.drop_constraint("shifts_unlock_only_closed", "shifts", schema=SCHEMA, type_="check")
    op.drop_constraint("shifts_unlocked_by_fkey", "shifts", schema=SCHEMA, type_="foreignkey")
    op.drop_column("shifts", "unlocked_by", schema=SCHEMA)
    op.drop_column("shifts", "unlocked_until", schema=SCHEMA)
