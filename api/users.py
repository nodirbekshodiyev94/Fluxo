"""Foydalanuvchilarni boshqarish: yaratish, tahrirlash, parollar, bazaga biriktirish.

Qoidalar:

  * Parollar shifrlangan holda saqlanadi va ORQAGA O'GIRILMAYDI.
    Administrator parolni TIKLAY oladi (yangisini qo'yadi), lekin eskisini
    ko'ra olmaydi. Yangi parol javobda bir marta qaytariladi — administrator
    uni foydalanuvchiga yetkazadi.

  * Ikki xil parol bor:
      login paroli   — tizimga kirish uchun, kamida 8 belgi
      shaxsiy parol  — smena ochish uchun, aniq 5 ta raqam

  * Foydalanuvchi O'CHIRILMAYDI, arxivga olinadi (is_active=false).
    Uning nomi eski hujjatlar va smenalarda qolishi kerak.

  * Oxirgi faol administratorni arxivga olish yoki rolini o'zgartirish
    mumkin emas — aks holda tizimga kirish yo'li yopiladi.
"""
import secrets
import string

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, get_current_user, hash_password, require_admin, verify_password
from common import db_error_text
from archive import restore_conflict
from database import get_session
from models import AuditLog, Depot, Role, User

router = APIRouter(prefix="/users", tags=["users"])

#: Kirish paroli uchun eng kam uzunlik
PASSWORD_MIN = 8
#: Shaxsiy (smena) paroli — aniq shuncha raqam
SHIFT_PASSWORD_DIGITS = 5

ROLE_CODES = ("admin", "operator", "guest")


def audit(user: CurrentUser, entity_id: int, action: str, changes: dict) -> AuditLog:
    return AuditLog(user_id=user.id, entity="users", entity_id=entity_id,
                    action=action, changes=changes)


def random_password(length: int = 10) -> str:
    """Tasodifiy parol: o'qilishi oson, chalkashtiradigan belgilarsiz."""
    alphabet = "".join(c for c in string.ascii_letters + string.digits
                       if c not in "Il1O0")
    return "".join(secrets.choice(alphabet) for _ in range(length))


# ---------------------------------------------------------------------------
# Modellar
# ---------------------------------------------------------------------------
class UserIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    login: str = Field(min_length=3, max_length=60,
                       pattern=r"^[A-Za-z0-9._-]+$",
                       description="Faqat lotin harflari, raqam, nuqta, chiziqcha")
    password: str | None = Field(default=None, min_length=PASSWORD_MIN, max_length=100,
                                 description=f"Kamida {PASSWORD_MIN} belgi; "
                                             f"ko'rsatilmasa tizim o'zi yaratadi")
    role: str = Field(description=" | ".join(ROLE_CODES))
    depot_id: int | None = Field(default=None, description="Asosiy neftbaza")
    depot_ids: list[int] = Field(default_factory=list,
                                 description="Ishlaydigan barcha neftbazalar")
    shift_password: str | None = Field(
        default=None, description=f"Smena paroli — aniq {SHIFT_PASSWORD_DIGITS} ta raqam")


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    login: str | None = Field(default=None, min_length=3, max_length=60,
                              pattern=r"^[A-Za-z0-9._-]+$")
    role: str | None = None
    depot_id: int | None = None
    depot_ids: list[int] | None = None
    is_active: bool | None = None


class PasswordResetIn(BaseModel):
    password: str | None = Field(default=None, min_length=PASSWORD_MIN, max_length=100,
                                 description="Ko'rsatilmasa tizim tasodifiy parol yaratadi")


class ShiftPasswordIn(BaseModel):
    shift_password: str | None = Field(
        default=None, description=f"Aniq {SHIFT_PASSWORD_DIGITS} ta raqam; "
                                  f"ko'rsatilmasa tizim o'zi yaratadi")


class ChangePasswordIn(BaseModel):
    """Foydalanuvchi o'z parolini o'zgartiradi — eski parolni bilishi shart."""
    old_password: str
    new_password: str = Field(min_length=PASSWORD_MIN, max_length=100)


class UserOut(BaseModel):
    id: int
    full_name: str
    login: str
    role: str
    depot_id: int | None
    depot_ids: list[int]
    depots: list[str]
    is_active: bool
    #: Shaxsiy parol o'rnatilganmi (parolning o'zi hech qachon qaytarilmaydi)
    has_shift_password: bool


class CreatedUserOut(UserOut):
    """Yaratishdan keyin parollar BIR MARTA qaytariladi."""
    password: str
    shift_password: str


# ---------------------------------------------------------------------------
# Yordamchilar
# ---------------------------------------------------------------------------
def check_shift_password(value: str) -> str:
    if not (value.isdigit() and len(value) == SHIFT_PASSWORD_DIGITS):
        raise HTTPException(
            422, f"Shaxsiy parol aniq {SHIFT_PASSWORD_DIGITS} ta raqamdan iborat bo'lishi kerak")
    return value


async def role_id_by_code(session: AsyncSession, code: str) -> int:
    if code not in ROLE_CODES:
        raise HTTPException(422, f"Noma'lum rol: {code}. Mumkin: {', '.join(ROLE_CODES)}")
    role_id = await session.scalar(select(Role.id).where(Role.code == code))
    if role_id is None:
        raise HTTPException(422, f"\"{code}\" roli bazada topilmadi")
    return role_id


async def check_depots(session: AsyncSession, ids: list[int]) -> list[int]:
    """Neftbazalar mavjudligini tekshiradi va takrorlarni olib tashlaydi."""
    unique = list(dict.fromkeys(i for i in ids if i is not None))
    if not unique:
        return []
    found = set((await session.scalars(
        select(Depot.id).where(Depot.id.in_(unique)))).all())
    missing = [i for i in unique if i not in found]
    if missing:
        raise HTTPException(404, f"Neftbaza topilmadi: {', '.join(map(str, missing))}")
    return unique


async def set_user_depots(session: AsyncSession, user_id: int, ids: list[int]) -> None:
    await session.execute(
        text("DELETE FROM neftbaza.user_depots WHERE user_id = :u"), {"u": user_id})
    for depot_id in ids:
        await session.execute(
            text("INSERT INTO neftbaza.user_depots (user_id, depot_id) VALUES (:u, :d)"),
            {"u": user_id, "d": depot_id})


async def active_admin_count(session: AsyncSession, exclude_id: int | None = None) -> int:
    stmt = (select(func.count()).select_from(User)
            .join(Role, Role.id == User.role_id)
            .where(Role.code == "admin", User.is_active.is_(True)))
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    return await session.scalar(stmt) or 0


async def user_out(session: AsyncSession, user: User) -> UserOut:
    role = await session.scalar(select(Role.code).where(Role.id == user.role_id))
    rows = (await session.execute(
        text("""SELECT ud.depot_id, d.name FROM neftbaza.user_depots ud
                JOIN neftbaza.depots d ON d.id = ud.depot_id
                WHERE ud.user_id = :u ORDER BY d.name"""),
        {"u": user.id})).all()
    has_shift = await session.scalar(
        text("SELECT shift_password_hash IS NOT NULL FROM neftbaza.users WHERE id = :u"),
        {"u": user.id})
    return UserOut(
        id=user.id, full_name=user.full_name, login=user.login, role=role or "",
        depot_id=user.depot_id, depot_ids=[r[0] for r in rows],
        depots=[r[1] for r in rows], is_active=user.is_active,
        has_shift_password=bool(has_shift),
    )


# ---------------------------------------------------------------------------
# Endpointlar
# ---------------------------------------------------------------------------
@router.get("", response_model=list[UserOut])
async def list_users(include_archived: bool = False,
                     session: AsyncSession = Depends(get_session),
                     admin: CurrentUser = Depends(require_admin)):
    """Foydalanuvchilar ro'yxati. Parollar hech qachon qaytarilmaydi."""
    stmt = select(User).order_by(User.full_name)
    if not include_archived:
        stmt = stmt.where(User.is_active.is_(True))
    rows = (await session.scalars(stmt)).all()
    return [await user_out(session, u) for u in rows]


@router.post("", response_model=CreatedUserOut, status_code=201)
async def create_user(data: UserIn,
                      session: AsyncSession = Depends(get_session),
                      admin: CurrentUser = Depends(require_admin)):
    """Yangi foydalanuvchi yaratadi.

    Parollar javobda BIR MARTA qaytariladi — ularni foydalanuvchiga yetkazing,
    chunki keyin ko'rish imkoni bo'lmaydi (faqat tiklash mumkin).
    """
    password = data.password or random_password()
    shift_password = (check_shift_password(data.shift_password) if data.shift_password
                      else "".join(secrets.choice(string.digits)
                                   for _ in range(SHIFT_PASSWORD_DIGITS)))
    try:
        async with session.begin():
            role_id = await role_id_by_code(session, data.role)

            # Shu login arxivlangan foydalanuvchida bo'lishi mumkin — unda
            # yangisini yaratish o'rniga eskisini qaytarish kerakligini aytamiz.
            existing = await session.scalar(
                select(User).where(func.lower(User.login) == data.login.strip().lower()))
            if existing is not None:
                raise HTTPException(
                    409,
                    f"\"{existing.login}\" logini band"
                    + (f" (arxivlangan \"{existing.full_name}\" foydalanuvchisida). "
                       f"Uni qaytarish uchun arxivdan chiqaring yoki boshqa login tanlang"
                       if not existing.is_active else ""))
            depot_ids = await check_depots(
                session, (data.depot_ids or []) + ([data.depot_id] if data.depot_id else []))
            primary = data.depot_id or (depot_ids[0] if depot_ids else None)

            # password_hash ustuni majburiy, lekin ORM modelida ataylab yo'q
            # (javobga tasodifan tushib qolmasligi uchun) — shuning uchun
            # yozuv to'g'ridan-to'g'ri SQL bilan qo'shiladi.
            new_id = await session.scalar(
                text("""INSERT INTO neftbaza.users
                            (full_name, login, role_id, depot_id, is_active,
                             password_hash, shift_password_hash)
                        VALUES (:n, :l, :r, :d, true, :p, :s)
                        RETURNING id"""),
                {"n": data.full_name.strip(), "l": data.login.strip().lower(),
                 "r": role_id, "d": primary,
                 "p": hash_password(password), "s": hash_password(shift_password)})

            await set_user_depots(session, new_id, depot_ids)
            user = await session.scalar(select(User).where(User.id == new_id))
            session.add(audit(admin, user.id, "user_created",
                              {"login": user.login, "role": data.role,
                               "depot_ids": depot_ids}))
            await session.flush()
            result = await user_out(session, user)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return CreatedUserOut(**result.model_dump(),
                          password=password, shift_password=shift_password)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(user_id: int, data: UserPatch,
                      session: AsyncSession = Depends(get_session),
                      admin: CurrentUser = Depends(require_admin)):
    """Foydalanuvchi ma'lumotlarini o'zgartiradi yoki arxivga oladi."""
    try:
        async with session.begin():
            user = await session.scalar(
                select(User).where(User.id == user_id).with_for_update())
            if user is None:
                raise HTTPException(404, f"{user_id} raqamli foydalanuvchi topilmadi")

            current_role = await session.scalar(select(Role.code).where(Role.id == user.role_id))
            changes: dict = {}

            if data.full_name is not None and data.full_name.strip() != user.full_name:
                changes["full_name"] = {"old": user.full_name, "new": data.full_name.strip()}
                user.full_name = data.full_name.strip()

            if data.login is not None and data.login.strip().lower() != user.login:
                changes["login"] = {"old": user.login, "new": data.login.strip().lower()}
                user.login = data.login.strip().lower()

            if data.role is not None and data.role != current_role:
                # Oxirgi administratorning rolini pasaytirib bo'lmaydi
                if current_role == "admin" and await active_admin_count(session, user.id) == 0:
                    raise HTTPException(
                        409, "Bu tizimdagi yagona administrator — rolini o'zgartirib bo'lmaydi")
                changes["role"] = {"old": current_role, "new": data.role}
                user.role_id = await role_id_by_code(session, data.role)

            if data.is_active is not None and data.is_active != user.is_active:
                if not data.is_active and current_role == "admin" \
                        and await active_admin_count(session, user.id) == 0:
                    raise HTTPException(
                        409, "Bu tizimdagi yagona administrator — arxivga olib bo'lmaydi")
                changes["is_active"] = {"old": user.is_active, "new": data.is_active}
                user.is_active = data.is_active

            if data.depot_ids is not None:
                depot_ids = await check_depots(session, data.depot_ids)
                await set_user_depots(session, user.id, depot_ids)
                changes["depot_ids"] = depot_ids

            # T1: arxivdan qaytarilayotgan foydalanuvchining bazalari faol bo'lishi kerak
            # (bazalar shu so'rovda o'zgargan bo'lsa — yangilari tekshiriladi)
            if changes.get("is_active", {}).get("new") is True:
                await restore_conflict(session, "users", user)
                if user.depot_id not in depot_ids:
                    user.depot_id = depot_ids[0] if depot_ids else None

            if data.depot_id is not None and data.depot_id != user.depot_id:
                await check_depots(session, [data.depot_id])
                changes["depot_id"] = {"old": user.depot_id, "new": data.depot_id}
                user.depot_id = data.depot_id
                # Asosiy baza ro'yxatda ham bo'lsin
                await session.execute(
                    text("""INSERT INTO neftbaza.user_depots (user_id, depot_id)
                            VALUES (:u, :d) ON CONFLICT DO NOTHING"""),
                    {"u": user.id, "d": data.depot_id})

            if changes:
                session.add(audit(admin, user.id, "user_updated", changes))
            await session.flush()
            result = await user_out(session, user)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


@router.post("/{user_id}/password")
async def reset_password(user_id: int, data: PasswordResetIn,
                         session: AsyncSession = Depends(get_session),
                         admin: CurrentUser = Depends(require_admin)):
    """Kirish parolini tiklaydi. Yangi parol javobda bir marta qaytariladi."""
    password = data.password or random_password()
    async with session.begin():
        user = await session.scalar(select(User).where(User.id == user_id))
        if user is None:
            raise HTTPException(404, f"{user_id} raqamli foydalanuvchi topilmadi")
        await session.execute(
            text("UPDATE neftbaza.users SET password_hash = :p WHERE id = :id"),
            {"p": hash_password(password), "id": user_id})
        session.add(audit(admin, user_id, "password_reset", {"login": user.login}))
    return {"user_id": user_id, "login": user.login, "password": password,
            "message": "Parol tiklandi. Uni foydalanuvchiga yetkazing — "
                       "bu parol boshqa ko'rsatilmaydi"}


@router.post("/{user_id}/shift-password")
async def reset_shift_password(user_id: int, data: ShiftPasswordIn,
                               session: AsyncSession = Depends(get_session),
                               admin: CurrentUser = Depends(require_admin)):
    """Smena ochish uchun shaxsiy parolni tiklaydi."""
    value = (check_shift_password(data.shift_password) if data.shift_password
             else "".join(secrets.choice(string.digits) for _ in range(SHIFT_PASSWORD_DIGITS)))
    async with session.begin():
        user = await session.scalar(select(User).where(User.id == user_id))
        if user is None:
            raise HTTPException(404, f"{user_id} raqamli foydalanuvchi topilmadi")
        await session.execute(
            text("UPDATE neftbaza.users SET shift_password_hash = :p WHERE id = :id"),
            {"p": hash_password(value), "id": user_id})
        session.add(audit(admin, user_id, "shift_password_reset", {"login": user.login}))
    return {"user_id": user_id, "login": user.login, "shift_password": value,
            "message": "Shaxsiy parol tiklandi. Uni foydalanuvchiga yetkazing"}


@router.post("/me/change-password", include_in_schema=False)
@router.post("/change-password")
async def change_own_password(data: ChangePasswordIn,
                              session: AsyncSession = Depends(get_session),
                              user: CurrentUser = Depends(get_current_user)):
    """Foydalanuvchi o'z parolini o'zgartiradi — eski parolni kiritish sharti bilan."""
    async with session.begin():
        row = (await session.execute(
            text("SELECT password_hash FROM neftbaza.users WHERE id = :id"),
            {"id": user.id})).first()
        if row is None or not verify_password(data.old_password, row.password_hash):
            raise HTTPException(403, "Eski parol noto'g'ri")
        if data.old_password == data.new_password:
            raise HTTPException(422, "Yangi parol eskisidan farq qilishi kerak")
        await session.execute(
            text("UPDATE neftbaza.users SET password_hash = :p WHERE id = :id"),
            {"p": hash_password(data.new_password), "id": user.id})
        session.add(AuditLog(user_id=user.id, entity="users", entity_id=user.id,
                             action="password_changed", changes={"self": True}))
    return {"message": "Parol o'zgartirildi"}
