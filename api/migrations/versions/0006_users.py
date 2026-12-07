"""Foydalanuvchilarni boshqarish: mehmon roli, shaxsiy parol, ko'p bazali biriktiruv.

Uch o'zgarish:

  1. "guest" (Mehmon) roli qo'shiladi — faqat ko'rish huquqi bilan.

  2. users.shift_password_hash — smena ochish uchun shaxsiy parol.
     Bu kirish parolidan alohida: operator smenani ochganda o'zining
     shaxsiy parolini kiritadi, shunda smena haqiqatan o'sha odam
     tomonidan ochilgani tasdiqlanadi. Kirish paroli kabi shifrlanadi.

  3. user_depots — foydalanuvchi bir nechta neftbazada ishlashi mumkin.
     users.depot_id saqlanib qoladi va "asosiy baza" vazifasini bajaradi
     (yangi hujjat va smena shu bazada ochiladi), user_depots esa
     foydalanuvchi ko'ra oladigan barcha bazalar ro'yxati.
     Mavjud foydalanuvchilarning depot_id si avtomatik ko'chiriladi.

Revision ID: 0006_users
Revises: 0005_tank_measurement
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_users"
down_revision = "0005_tank_measurement"
branch_labels = None
depends_on = None

SCHEMA = "neftbaza"


def upgrade() -> None:
    # 1. Mehmon roli
    op.execute(f"""
        INSERT INTO {SCHEMA}.roles (code, name)
        SELECT 'guest', 'Mehmon'
        WHERE NOT EXISTS (SELECT 1 FROM {SCHEMA}.roles WHERE code = 'guest')
    """)

    # 2. Shaxsiy (smena) paroli
    op.add_column(
        "users",
        sa.Column("shift_password_hash", sa.Text, nullable=True,
                  comment="Smena ochish uchun shaxsiy parol (shifrlangan)"),
        schema=SCHEMA,
    )

    # 3. Ko'p bazali biriktiruv
    op.create_table(
        "user_depots",
        sa.Column("user_id", sa.Integer, nullable=False),
        sa.Column("depot_id", sa.Integer, nullable=False),
        sa.PrimaryKeyConstraint("user_id", "depot_id"),
        sa.ForeignKeyConstraint(["user_id"], [f"{SCHEMA}.users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["depot_id"], [f"{SCHEMA}.depots.id"]),
        schema=SCHEMA,
        comment="Foydalanuvchi ishlaydigan neftbazalar",
    )
    op.create_index("ix_user_depots_depot", "user_depots", ["depot_id"], schema=SCHEMA)

    # Mavjud biriktiruvlarni ko'chiramiz
    op.execute(f"""
        INSERT INTO {SCHEMA}.user_depots (user_id, depot_id)
        SELECT id, depot_id FROM {SCHEMA}.users WHERE depot_id IS NOT NULL
        ON CONFLICT DO NOTHING
    """)

    # Yangi jadvalga ilova roli uchun huquq
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.user_depots TO neftbaza_app")


def downgrade() -> None:
    op.drop_index("ix_user_depots_depot", "user_depots", schema=SCHEMA)
    op.drop_table("user_depots", schema=SCHEMA)
    op.drop_column("users", "shift_password_hash", schema=SCHEMA)
    op.execute(f"DELETE FROM {SCHEMA}.roles WHERE code = 'guest'")
