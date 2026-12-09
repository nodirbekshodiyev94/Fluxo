"""ORM modellari. Hozircha endpointlar uchun kerakli 12 ta jadval.

Jadvallar SQL skript orqali yaratilgan, shuning uchun bu yerda faqat
ularni Python klasslariga "bog'laymiz". CHECK, trigger va indekslar
bazaning o'zida turibdi, ularni bu yerda takrorlash shart emas.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Identity, Numeric, SmallInteger, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Depot(Base):
    __tablename__ = "depots"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    code: Mapped[str]
    name: Mapped[str]
    address: Mapped[str | None]
    is_active: Mapped[bool]


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    code: Mapped[str]
    name: Mapped[str]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    depot_id: Mapped[int | None] = mapped_column(ForeignKey("depots.id"))
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    login: Mapped[str]
    full_name: Mapped[str]
    is_active: Mapped[bool]
    # password_hash ataylab bog'lanmagan: kod uni tasodifan javobga qo'shib yubormasin


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    code_1c: Mapped[str]
    name: Mapped[str]
    density: Mapped[Decimal] = mapped_column(Numeric(9, 4))        # kg/l
    # Neftbazaga biriktirilgan nomenklatura; bo'sh bo'lsa barcha bazalarda
    depot_id: Mapped[int | None] = mapped_column(ForeignKey("depots.id"))
    is_active: Mapped[bool] = mapped_column(server_default="true")


class Counterparty(Base):
    __tablename__ = "counterparties"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    code_1c: Mapped[str]
    name: Mapped[str]
    inn: Mapped[str | None]
    kind: Mapped[str]                                 # supplier | customer | carrier | mixed
    is_active: Mapped[bool] = mapped_column(server_default="true")


class Tank(Base):
    __tablename__ = "tanks"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    depot_id: Mapped[int] = mapped_column(ForeignKey("depots.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"))
    code: Mapped[str]
    capacity_l: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    kind: Mapped[str | None]                                      # RVS / RGS
    status: Mapped[str]
    # Oxirgi qo'lda o'lchov natijasi. Qoldiq shu qiymatdan boshlab,
    # measured_at dan keyingi harakatlar qo'shilib hisoblanadi.
    measured_level_cm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    measured_volume_l: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    measured_net_l: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    measured_net_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    measured_density: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    capacity_label: Mapped[str | None]
    # Vaqt mintaqasi bilan: qoldiq hisobida ledger vaqti bilan solishtiriladi
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TankCalibration(Base):
    __tablename__ = "tank_calibration"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    tank_id: Mapped[int] = mapped_column(ForeignKey("tanks.id"))
    level_mm: Mapped[int]
    volume_l: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    valid_from: Mapped[date]


class Shift(Base):
    __tablename__ = "shifts"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    depot_id: Mapped[int] = mapped_column(ForeignKey("depots.id"))
    opened_by: Mapped[int]
    closed_by: Mapped[int | None]
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str]
    # 0007 migratsiyasi: administrator yopilgan smenani shu vaqtgacha ochib bergan
    unlocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unlocked_by: Mapped[int | None]


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    doc_type: Mapped[str]
    operation: Mapped[str]            # auto, wagon, unit, transfer, surplus, shortage, blending
    number: Mapped[str]
    doc_date: Mapped[date]
    depot_id: Mapped[int] = mapped_column(ForeignKey("depots.id"))
    shift_id: Mapped[int]
    counterparty_id: Mapped[int | None]
    ttn_number: Mapped[str | None]
    status: Mapped[str] = mapped_column(server_default="draft")
    created_by: Mapped[int]

    # 0003 migratsiyasi: sarlavha tafsilotlari
    ref_number: Mapped[str | None]
    ref_date: Mapped[date | None]
    cargo_status: Mapped[str | None]                  # on_road | arrived
    from_place: Mapped[str | None]
    destination: Mapped[str | None]
    region: Mapped[str | None]
    auto_number: Mapped[str | None]
    trailer_number: Mapped[str | None]
    driver: Mapped[str | None]
    wagon_number: Mapped[str | None]
    wagon_type: Mapped[str | None]
    tare_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    tonnage: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    invoice_net_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    date_departed: Mapped[date | None]
    date_arrived: Mapped[date | None]
    installation_name: Mapped[str | None]
    cause_type: Mapped[str | None]
    note: Mapped[str | None]


class DocumentLine(Base):
    __tablename__ = "document_lines"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    tank_id: Mapped[int] = mapped_column(ForeignKey("tanks.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    direction: Mapped[int] = mapped_column(SmallInteger)          # +1 kirim, -1 chiqim
    doc_mass_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    calc_volume_l: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    calc_mass_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    no_measurements: Mapped[bool] = mapped_column(server_default="false")

    # 0003 migratsiyasi: nakladnoy va fakt miqdorlari, hisoblangan natijalar
    doc_density: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    doc_volume_l: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    fact_mass_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    fact_density: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    fact_volume_l: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    fill_height_mm: Mapped[int | None]
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    diff_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    norm_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    tolerance_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    shortage_surplus_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    accepted_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))


class LossNorm(Base):
    __tablename__ = "loss_norms"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    depot_id: Mapped[int] = mapped_column(ForeignKey("depots.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    percent: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    #: false — o'chirilgan (arxivda); hisobda faqat faol me'yor olinadi (T6)
    is_active: Mapped[bool] = mapped_column(server_default="true")


class LookupValue(Base):
    __tablename__ = "lookup_values"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    kind: Mapped[str]          # auto | trailer | driver | place | region | installation | organization
    value: Mapped[str]
    # Qo'shimcha izoh: avtomobil/pritsep uchun tashkilot, tashkilot uchun STIR
    note: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(server_default="true")


class Measurement(Base):
    __tablename__ = "measurements"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    tank_id: Mapped[int] = mapped_column(ForeignKey("tanks.id"))
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.id"))
    document_line_id: Mapped[int | None] = mapped_column(ForeignKey("document_lines.id"))
    kind: Mapped[str]                       # before_op, after_op, shift_open, ...
    level_mm: Mapped[int]
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    density: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))   # kg/l
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())


class MovementLedger(Base):
    __tablename__ = "movement_ledger"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    document_line_id: Mapped[int]
    tank_id: Mapped[int] = mapped_column(ForeignKey("tanks.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    shift_id: Mapped[int]
    volume_l: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    mass_kg: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    balance_after_kg: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())


class DiscrepancyApproval(Base):
    __tablename__ = "discrepancy_approvals"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    deviation_pct: Mapped[Decimal] = mapped_column(Numeric(7, 3))
    decision: Mapped[str]                   # approved / rejected
    reason: Mapped[str]
    decided_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    entity: Mapped[str]
    entity_id: Mapped[int]
    action: Mapped[str]
    reason: Mapped[str | None]
    changes: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
