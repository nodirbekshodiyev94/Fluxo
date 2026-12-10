"""Smena endpointlari: ochish, yopish, vaqtincha ochib berish va ro'yxat.

Smena — bu ish navbati. Har bir smena bitta neftbazaga tegishli: hujjat
rezervuar turgan bazaning smenasiga yoziladi. Bazadagi trigger yopilgan
smenaga provodka qilishni taqiqlaydi, shuning uchun operator avval smenani
ochishi kerak.

Qabul qilingan qoidalar:

  * Bitta bazada bir vaqtda bitta ochiq smena (bazadagi unikal indeks).
  * Bitta operatorda bir vaqtda bitta ochiq smena — bir nechta bazaga
    biriktirilgan bo'lsa ham. Smena jismoniy navbatchilik: ikkinchi bazada
    ishlash uchun avval birinchisini yopadi. Administratorga bu cheklov
    qo'yilmaydi — u bazalarni nazorat qiladi va navbatchi emas.
  * Operator smenani 5 raqamli shaxsiy paroli bilan ochadi. Parol serverda
    tekshiriladi. Ketma-ket noto'g'ri urinishlar cheklanadi: 5 raqamni
    terib topishning oldi olinadi.
  * Administrator yopilgan smenani belgilangan muddatga ochib beradi.
    Muddat o'tgach smena o'z-o'zidan qulflanadi; administrator uni
    oldinroq ham qulflay oladi.
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, get_current_user, require_admin, verify_password
from common import apply_depot_filter, db_error_text, resolve_depot, status_text
from database import get_session
from models import AuditLog, Depot, Document, Measurement, Shift, Tank, User

router = APIRouter(prefix="/shifts", tags=["shifts"])

# Smenani yopishga xalaqit beradigan holatlar: tugallanmagan hujjatlar
UNFINISHED_STATUSES = ("draft", "pending_approval")

#: Shaxsiy parolni necha marta noto'g'ri kiritish mumkin ...
SHIFT_PASSWORD_ATTEMPTS = 5
#: ... shuncha daqiqa ichida. Keyin shu vaqt o'tguncha kutish kerak.
SHIFT_PASSWORD_WINDOW_MIN = 15

#: Vaqtincha ochib berish muddati chegaralari, daqiqa.
#: Yuqori chegara — bitta smena davomiyligi: ruxsat unutilib, kunlab
#: ochiq qolib ketmasin.
UNLOCK_MIN_MINUTES = 1
UNLOCK_MAX_MINUTES = 8 * 60


def shift_writable():
    """SQL sharti: smenaga hozir hujjat yozish mumkinmi.

    Ochiq smena — ha. Yopilgan smena — faqat administrator ochib bergan va
    muddati tugamagan bo'lsa. Bazadagi check_shift_open() triggeri ham xuddi
    shu shartni tekshiradi; vaqt ham bazaning now() siga solishtiriladi,
    shuning uchun server va baza soatlari farqi natijaga ta'sir qilmaydi.
    """
    # coalesce: unlocked_until bo'sh bo'lsa solishtirish NULL beradi, bizga esa
    # aniq true/false kerak (NULL "yo'q" degani emas va tekshiruvdan sirg'alib o'tadi)
    return or_(
        Shift.status == "open",
        and_(Shift.status == "closed",
             func.coalesce(Shift.unlocked_until > func.now(), False)),
    )


class MeasurementIn(BaseModel):
    tank_id: int
    level_mm: int = Field(ge=0, description="O'lchangan sath, mm")
    density: float | None = Field(default=None, gt=0, lt=10,
                                 description="Zichlik, kg/l (masalan, 0.745)")
    temperature_c: float | None = Field(default=None, ge=-60, le=100)


class ShiftOpenIn(BaseModel):
    depot_id: int | None = Field(
        default=None,
        description="Neftbaza. Foydalanuvchiga bitta baza biriktirilgan bo'lsa, bo'sh qoldiring",
    )
    shift_password: str | None = Field(
        default=None, description="Operator uchun majburiy: 5 raqamli shaxsiy parol")
    measurements: list[MeasurementIn] = Field(
        default_factory=list,
        description="Smena boshidagi zamerlar (ixtiyoriy)",
    )


class ShiftCloseIn(BaseModel):
    measurements: list[MeasurementIn] = Field(
        default_factory=list,
        description="Smena oxiridagi zamerlar (ixtiyoriy)",
    )


class ShiftUnlockIn(BaseModel):
    minutes: int = Field(
        ge=UNLOCK_MIN_MINUTES, le=UNLOCK_MAX_MINUTES,
        description=f"Necha daqiqaga ochiladi ({UNLOCK_MIN_MINUTES}–{UNLOCK_MAX_MINUTES})")


class ShiftOut(BaseModel):
    shift_id: int
    depot_id: int
    depot_name: str = ""
    status: str
    opened_at: datetime
    opened_by: str
    opened_by_id: int | None = None
    closed_at: datetime | None = None
    closed_by: str | None = None
    #: Yopilgan smena shu vaqtgacha tahrirlashga ochiq (muddati o'tgan bo'lsa — null)
    unlocked_until: datetime | None = None
    unlocked_by: str | None = None
    documents_total: int = 0
    documents_unfinished: int = 0


async def user_name(session: AsyncSession, user_id: int | None) -> str | None:
    if user_id is None:
        return None
    return await session.scalar(select(User.full_name).where(User.id == user_id))


async def depot_name(session: AsyncSession, depot_id: int) -> str:
    return await session.scalar(select(Depot.name).where(Depot.id == depot_id)) or str(depot_id)


async def document_counts(session: AsyncSession, shift_id: int) -> tuple[int, int]:
    """Smenadagi hujjatlar soni va ulardan nechtasi tugallanmagani."""
    total = await session.scalar(
        select(func.count()).select_from(Document).where(Document.shift_id == shift_id)
    )
    unfinished = await session.scalar(
        select(func.count()).select_from(Document).where(
            Document.shift_id == shift_id,
            Document.status.in_(UNFINISHED_STATUSES),
        )
    )
    return total or 0, unfinished or 0


async def shifts_out(session: AsyncSession, shift_ids: list[int]) -> list[ShiftOut]:
    """Smenalarni javob ko'rinishiga keltiradi — ismlar va hujjatlar soni bilan.

    Hammasi bitta so'rovda olinadi: ro'yxatda yuzta smena bo'lsa ham
    har biri uchun alohida so'rov ketmasin.
    """
    if not shift_ids:
        return []
    opener = User.__table__.alias("opener")
    closer = User.__table__.alias("closer")
    unlocker = User.__table__.alias("unlocker")
    counts = (
        select(Document.shift_id,
               func.count().label("total"),
               func.count().filter(Document.status.in_(UNFINISHED_STATUSES)).label("unfinished"))
        .where(Document.shift_id.in_(shift_ids))
        .group_by(Document.shift_id)
        .subquery()
    )
    # Muddati o'tgan ruxsat ko'rsatilmaydi: smena amalda qulflangan
    active_until = case((Shift.unlocked_until > func.now(), Shift.unlocked_until))
    rows = (await session.execute(
        select(Shift, Depot.name.label("depot_name"),
               opener.c.full_name.label("opened_name"),
               closer.c.full_name.label("closed_name"),
               unlocker.c.full_name.label("unlocked_name"),
               active_until.label("active_until"),
               func.coalesce(counts.c.total, 0).label("total"),
               func.coalesce(counts.c.unfinished, 0).label("unfinished"))
        .join(Depot, Depot.id == Shift.depot_id)
        .outerjoin(opener, opener.c.id == Shift.opened_by)
        .outerjoin(closer, closer.c.id == Shift.closed_by)
        .outerjoin(unlocker, unlocker.c.id == Shift.unlocked_by)
        .outerjoin(counts, counts.c.shift_id == Shift.id)
        .where(Shift.id.in_(shift_ids))
        .order_by(Shift.id.desc())
    )).all()
    return [
        ShiftOut(
            shift_id=r.Shift.id,
            depot_id=r.Shift.depot_id,
            depot_name=r.depot_name,
            status=r.Shift.status,
            opened_at=r.Shift.opened_at,
            opened_by=r.opened_name or "",
            opened_by_id=r.Shift.opened_by,
            closed_at=r.Shift.closed_at,
            closed_by=r.closed_name,
            unlocked_until=r.active_until,
            unlocked_by=r.unlocked_name if r.active_until else None,
            documents_total=r.total,
            documents_unfinished=r.unfinished,
        )
        for r in rows
    ]


async def shift_out(session: AsyncSession, shift: Shift) -> ShiftOut:
    """Bitta smena uchun shifts_out."""
    return (await shifts_out(session, [shift.id]))[0]


async def save_measurements(session: AsyncSession, shift_id: int, depot_id: int,
                            kind: str, items: list[MeasurementIn]) -> None:
    """Zamerlarni saqlaydi. Rezervuar shu neftbazaga tegishli bo'lishi shart."""
    if not items:
        return
    tank_ids = {m.tank_id for m in items}
    rows = (await session.execute(
        select(Tank.id, Tank.depot_id).where(Tank.id.in_(tank_ids))
    )).all()
    found = {r.id: r.depot_id for r in rows}

    missing = tank_ids - found.keys()
    if missing:
        raise HTTPException(404, f"Rezervuar topilmadi: {sorted(missing)}")
    foreign = [tid for tid, did in found.items() if did != depot_id]
    if foreign:
        raise HTTPException(422, f"Rezervuar boshqa neftbazaga tegishli: {sorted(foreign)}")

    for m in items:
        session.add(Measurement(
            tank_id=m.tank_id,
            shift_id=shift_id,
            kind=kind,
            level_mm=m.level_mm,
            density=m.density,
            temperature_c=m.temperature_c,
        ))


async def verify_shift_password(session: AsyncSession, user: CurrentUser,
                                password: str | None) -> None:
    """Operatorning shaxsiy parolini tekshiradi.

    Noto'g'ri urinish audit jurnaliga yoziladi va shu yozuvlar bo'yicha
    urinishlar soni cheklanadi. Yozuv alohida tranzaksiyada saqlanadi:
    xato bilan tugaydigan so'rov uni bekor qilib yubormasligi kerak.
    """
    if not password:
        raise HTTPException(422, "Smena ochish uchun shaxsiy parolni kiriting")

    async with session.begin():
        stored = await session.scalar(
            text("SELECT shift_password_hash FROM neftbaza.users WHERE id = :u"),
            {"u": user.id})
        # Oxirgi muvaffaqiyatli ochilishdan keyingi va oyna ichidagi xatolar
        failures = await session.scalar(text("""
            SELECT count(*) FROM neftbaza.audit_log
             WHERE user_id = :u AND action = 'shift_password_failed'
               AND created_at > greatest(
                     now() - make_interval(mins => :w),
                     coalesce((SELECT max(created_at) FROM neftbaza.audit_log
                                WHERE user_id = :u AND action = 'shift_opened'),
                              '-infinity'::timestamptz))
        """), {"u": user.id, "w": SHIFT_PASSWORD_WINDOW_MIN})

    if failures >= SHIFT_PASSWORD_ATTEMPTS:
        raise HTTPException(
            429, f"Shaxsiy parol {SHIFT_PASSWORD_ATTEMPTS} marta noto'g'ri kiritildi. "
                 f"{SHIFT_PASSWORD_WINDOW_MIN} daqiqadan keyin qayta urinib ko'ring "
                 f"yoki administratorga murojaat qiling")
    if not stored:
        raise HTTPException(
            409, "Sizga shaxsiy (smena) parol berilmagan. Administratorga murojaat qiling")

    if not verify_password(password, stored):
        async with session.begin():
            session.add(AuditLog(user_id=user.id, entity="users", entity_id=user.id,
                                 action="shift_password_failed",
                                 changes={"attempt": failures + 1}))
        left = SHIFT_PASSWORD_ATTEMPTS - failures - 1
        raise HTTPException(
            403, "Shaxsiy parol noto'g'ri"
                 + (f" (yana {left} ta urinish qoldi)" if left > 0 else ""))


@router.post("/open", response_model=ShiftOut, status_code=201)
async def open_shift(data: ShiftOpenIn,
                     session: AsyncSession = Depends(get_session),
                     user: CurrentUser = Depends(get_current_user)):
    """Neftbazada yangi smena ochadi.

    Operator shaxsiy parolini kiritadi va bir vaqtda faqat bitta smenaga
    ega bo'ladi. Bitta neftbazada bir vaqtda faqat bitta ochiq smena
    bo'lishi mumkin (buni bazadagi unikal indeks ham kafolatlaydi).
    """
    is_operator = user.role == "operator"
    if is_operator:
        await verify_shift_password(session, user, data.shift_password)

    try:
        async with session.begin():
            depot_id = await resolve_depot(session, user, data.depot_id)

            if is_operator:
                # Bir vaqtda kelgan ikki so'rov ikkala bazada ham smena ochib
                # qo'ymasligi uchun shu operator bo'yicha navbatga qo'yamiz
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext('fluxo_shift_open'), :u)"),
                    {"u": user.id})
                own = await session.scalar(
                    select(Shift).where(Shift.opened_by == user.id, Shift.status == "open"))
                if own is not None:
                    raise HTTPException(
                        409,
                        f"Sizda \"{await depot_name(session, own.depot_id)}\" bazasida "
                        f"{own.id}-smena ochiq. Yangi smena ochishdan oldin uni yoping")

            open_shift_row = await session.scalar(
                select(Shift).where(Shift.depot_id == depot_id, Shift.status == "open")
            )
            if open_shift_row is not None:
                raise HTTPException(
                    409,
                    f"\"{await depot_name(session, depot_id)}\" bazasida "
                    f"{open_shift_row.id}-smena allaqachon ochiq "
                    f"({await user_name(session, open_shift_row.opened_by)}). Avval uni yoping",
                )

            shift = Shift(depot_id=depot_id, opened_by=user.id, status="open")
            session.add(shift)
            await session.flush()          # shift.id ni olish uchun
            await session.refresh(shift)   # opened_at ning haqiqiy qiymati

            await save_measurements(session, shift.id, depot_id, "shift_open", data.measurements)

            session.add(AuditLog(
                user_id=user.id,
                entity="shifts",
                entity_id=shift.id,
                action="shift_opened",
                changes={"depot_id": depot_id, "measurements": len(data.measurements),
                         "password_checked": is_operator},
            ))
            result = await shift_out(session, shift)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return result


@router.post("/close", response_model=ShiftOut)
async def close_shift(data: ShiftCloseIn,
                      depot_id: int | None = None,
                      session: AsyncSession = Depends(get_session),
                      user: CurrentUser = Depends(get_current_user)):
    """Ochiq smenani yopadi.

    Tugallanmagan hujjat (draft yoki pending_approval) qolgan bo'lsa, smena
    yopilmaydi: avval ularni provodka qilish yoki bekor qilish kerak.
    """
    try:
        async with session.begin():
            resolved_depot = await resolve_depot(session, user, depot_id)

            shift = await session.scalar(
                select(Shift)
                .where(Shift.depot_id == resolved_depot, Shift.status == "open")
                .with_for_update()
            )
            if shift is None:
                raise HTTPException(409, "Neftbazada ochiq smena yo'q")

            total, unfinished = await document_counts(session, shift.id)
            if unfinished:
                # Qaysi hujjatlar to'sib turgani — raqami, muallifi va holati bilan:
                # smena egasi kimga murojaat qilishni darhol biladi (S15)
                rows = (await session.execute(
                    select(Document.number, User.full_name, Document.status)
                    .join(User, User.id == Document.created_by)
                    .where(Document.shift_id == shift.id,
                           Document.status.in_(UNFINISHED_STATUSES))
                    .order_by(Document.id).limit(5))).all()
                listing = ", ".join(f"{r.number} ({r.full_name}, {status_text(r.status)})"
                                    for r in rows)
                if unfinished > len(rows):
                    listing += f" va yana {unfinished - len(rows)} ta"
                raise HTTPException(
                    409,
                    f"Smenada {unfinished} ta tugallanmagan hujjat bor: {listing}. "
                    f"Ularni o'tkazma qiling yoki bekor qiling, so'ng smenani yoping",
                )

            await save_measurements(session, shift.id, resolved_depot,
                                    "shift_close", data.measurements)

            shift.status = "closed"
            shift.closed_by = user.id
            shift.closed_at = func.now()
            await session.flush()
            await session.refresh(shift)   # closed_at ning haqiqiy qiymatini olamiz

            session.add(AuditLog(
                user_id=user.id,
                entity="shifts",
                entity_id=shift.id,
                action="shift_closed",
                changes={"documents": total, "measurements": len(data.measurements)},
            ))
            result = await shift_out(session, shift)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return result


async def admin_shift(session: AsyncSession, shift_id: int) -> Shift:
    """Administrator amali uchun smenani bloklab o'qiydi."""
    shift = await session.scalar(
        select(Shift).where(Shift.id == shift_id).with_for_update())
    if shift is None:
        raise HTTPException(404, f"{shift_id}-smena topilmadi")
    return shift


@router.post("/{shift_id}/unlock", response_model=ShiftOut)
async def unlock_shift(shift_id: int, data: ShiftUnlockIn,
                       session: AsyncSession = Depends(get_session),
                       admin: CurrentUser = Depends(require_admin)):
    """Yopilgan smenani belgilangan muddatga ochib beradi.

    Shu muddat ichida operator smenaga "kirib" unutilgan hujjatni kiritishi
    mumkin. Muddat tugashi bilan smena o'z-o'zidan qulflanadi. Qayta
    chaqirilsa, muddat hozirgi vaqtdan boshlab yangidan hisoblanadi.
    """
    try:
        async with session.begin():
            shift = await admin_shift(session, shift_id)
            if shift.status != "closed":
                raise HTTPException(409, f"{shift.id}-smena ochiq — ruxsat berish shart emas")

            shift.unlocked_until = func.now() + timedelta(minutes=data.minutes)
            shift.unlocked_by = admin.id
            await session.flush()
            await session.refresh(shift)

            session.add(AuditLog(
                user_id=admin.id, entity="shifts", entity_id=shift.id,
                action="shift_unlocked",
                changes={"minutes": data.minutes,
                         "unlocked_until": shift.unlocked_until.isoformat()},
            ))
            result = await shift_out(session, shift)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


@router.post("/{shift_id}/lock", response_model=ShiftOut)
async def lock_shift(shift_id: int,
                     session: AsyncSession = Depends(get_session),
                     admin: CurrentUser = Depends(require_admin)):
    """Ochib berilgan smenani muddatidan oldin qulflaydi.

    Smenada tugallanmagan hujjat qolsa ham qulflanadi: qoralama qoldiqqa
    ta'sir qilmaydi, uni bekor qilish yoki smenani qayta ochib provodka
    qilish mumkin. Ularning soni javobda ko'rsatiladi.
    """
    try:
        async with session.begin():
            shift = await admin_shift(session, shift_id)
            if shift.status != "closed":
                raise HTTPException(409, f"{shift.id}-smena ochiq — uni \"Smenani yopish\" bilan yoping")

            was_until = shift.unlocked_until
            shift.unlocked_until = None
            shift.unlocked_by = None
            await session.flush()

            result = await shift_out(session, shift)
            session.add(AuditLog(
                user_id=admin.id, entity="shifts", entity_id=shift.id,
                action="shift_locked",
                changes={"was_until": was_until.isoformat() if was_until else None,
                         "unfinished": result.documents_unfinished},
            ))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


@router.get("/current", response_model=ShiftOut)
async def current_shift(depot_id: int | None = None,
                        session: AsyncSession = Depends(get_session),
                        user: CurrentUser = Depends(get_current_user)):
    """Neftbazadagi hozirgi ochiq smena. Ochiq smena bo'lmasa — 404."""
    resolved_depot = await resolve_depot(session, user, depot_id)
    shift = await session.scalar(
        select(Shift).where(Shift.depot_id == resolved_depot, Shift.status == "open")
    )
    if shift is None:
        raise HTTPException(404, "Neftbazada ochiq smena yo'q")
    return await shift_out(session, shift)


@router.get("", response_model=list[ShiftOut])
async def list_shifts(depot_id: int | None = None,
                      limit: int = 20,
                      session: AsyncSession = Depends(get_session),
                      user: CurrentUser = Depends(get_current_user)):
    """Oxirgi smenalar ro'yxati (yangisidan eskisiga).

    Ochiq va hozir ochib berilgan smenalar limitdan qat'i nazar har doim
    ro'yxatga kiradi: interfeys ularni eski smenalar orasida yo'qotmasin.
    """
    limit = max(1, min(limit, 200))

    base = apply_depot_filter(select(Shift), Shift.depot_id, user, depot_id)
    recent = (await session.scalars(base.order_by(Shift.id.desc()).limit(limit))).all()
    active = (await session.scalars(
        base.where(or_(Shift.status == "open", Shift.unlocked_until > func.now()))
    )).all()

    ids = sorted({s.id for s in [*recent, *active]}, reverse=True)
    return await shifts_out(session, ids)
