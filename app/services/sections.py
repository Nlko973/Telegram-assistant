from __future__ import annotations

from app.database.db import Database
from app.permissions.definitions import Role
from app.utils.time import utcnow_iso


SECTION_ACCESS_ROLES = ("guest", "approved", "premium")
MAX_SECTION_IMAGES = 10
ROLE_LEVELS = {
    Role.GUEST: 0,
    Role.APPROVED: 1,
    Role.PREMIUM: 2,
    Role.OWNER: 3,
}

DEFAULT_SECTIONS = [
    ("Базовые ссылки", "Пример базового раздела.", "guest"),
    ("Раздел для Approved", "Пример раздела для approved-пользователей.", "approved"),
    ("Приватный раздел", "Пример приватного раздела.", "premium"),
]


def normalize_access_role(access_role: str | None, is_premium: bool = False) -> str:
    if is_premium:
        return "premium"
    if access_role in SECTION_ACCESS_ROLES:
        return access_role
    return "guest"


def section_access_label(access_role: str | None) -> str:
    labels = {
        "guest": "Guest и выше",
        "approved": "Approved и выше",
        "premium": "Premium и владелец",
    }
    return labels.get(normalize_access_role(access_role), labels["guest"])


def can_role_access_section(role: Role, section: dict) -> bool:
    access_role = normalize_access_role(
        section.get("access_role"), bool(section.get("is_premium"))
    )
    required_role = Role.PREMIUM if access_role == "premium" else Role(access_role)
    return ROLE_LEVELS.get(role, -1) >= ROLE_LEVELS.get(required_role, 0)


async def ensure_default_sections(db: Database) -> None:
    row = await db.fetchone("SELECT COUNT(1) as count FROM sections")
    if row and row["count"] > 0:
        return
    now = utcnow_iso()
    await db.executemany(
        """
        INSERT INTO sections (title, content, is_premium, access_role, is_active, created_at, updated_at)
        VALUES (?, ?, ?, ?, 1, ?, ?)
        """,
        [
            (title, content, 1 if access_role == "premium" else 0, access_role, now, now)
            for title, content, access_role in DEFAULT_SECTIONS
        ],
    )


async def list_sections(db: Database, include_inactive: bool = False) -> list[dict]:
    if include_inactive:
        rows = await db.fetchall("SELECT * FROM sections ORDER BY id ASC")
    else:
        rows = await db.fetchall(
            "SELECT * FROM sections WHERE is_active = 1 ORDER BY id ASC"
        )
    return [dict(row) for row in rows]


async def get_section(db: Database, section_id: int) -> dict | None:
    row = await db.fetchone("SELECT * FROM sections WHERE id = ?", section_id)
    return dict(row) if row else None


async def list_section_images(db: Database, section_id: int) -> list[dict]:
    rows = await db.fetchall(
        """
        SELECT *
        FROM section_images
        WHERE section_id = ?
        ORDER BY sort_order ASC, id ASC
        """,
        section_id,
    )
    return [dict(row) for row in rows]


async def get_section_image(db: Database, image_id: int) -> dict | None:
    row = await db.fetchone("SELECT * FROM section_images WHERE id = ?", image_id)
    return dict(row) if row else None


async def count_section_images(db: Database, section_id: int) -> int:
    row = await db.fetchone(
        "SELECT COUNT(1) as count FROM section_images WHERE section_id = ?",
        section_id,
    )
    return int(row["count"]) if row else 0


async def add_section_image(
    db: Database,
    section_id: int,
    file_path: str,
    original_name: str | None,
    sort_order: int | None = None,
) -> int:
    if sort_order is None:
        row = await db.fetchone(
            "SELECT COALESCE(MAX(sort_order), 0) + 1 as next_order FROM section_images WHERE section_id = ?",
            section_id,
        )
        sort_order = int(row["next_order"]) if row else 1
    await db.execute(
        """
        INSERT INTO section_images (section_id, file_path, original_name, sort_order, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        section_id,
        file_path,
        original_name,
        sort_order,
        utcnow_iso(),
    )
    row = await db.fetchone("SELECT last_insert_rowid() as id")
    return int(row["id"]) if row else 0


async def update_section_image_file(
    db: Database, image_id: int, file_path: str, original_name: str | None
) -> dict | None:
    image = await get_section_image(db, image_id)
    if not image:
        return None
    await db.execute(
        """
        UPDATE section_images
        SET file_path = ?, original_name = ?
        WHERE id = ?
        """,
        file_path,
        original_name,
        image_id,
    )
    return image


async def update_section_images_order(
    db: Database, section_id: int, image_orders: dict[int, int]
) -> None:
    images = await list_section_images(db, section_id)
    normalized = []
    for image in images:
        image_id = int(image["id"])
        normalized.append((max(1, image_orders.get(image_id, image["sort_order"])), image_id))
    normalized.sort(key=lambda item: (item[0], item[1]))
    for index, (_, image_id) in enumerate(normalized, start=1):
        await db.execute(
            "UPDATE section_images SET sort_order = ? WHERE id = ? AND section_id = ?",
            index,
            image_id,
            section_id,
        )


async def delete_section_image(db: Database, image_id: int) -> dict | None:
    image = await get_section_image(db, image_id)
    if not image:
        return None
    await db.execute("DELETE FROM section_images WHERE id = ?", image_id)
    return image


async def delete_section(db: Database, section_id: int) -> dict | None:
    section = await get_section(db, section_id)
    if not section:
        return None
    await db.execute("DELETE FROM sections WHERE id = ?", section_id)
    return section


async def add_section(
    db: Database, title: str, content: str, access_role: str
) -> int:
    access_role = normalize_access_role(access_role)
    now = utcnow_iso()
    await db.execute(
        """
        INSERT INTO sections (title, content, is_premium, access_role, is_active, created_at, updated_at)
        VALUES (?, ?, ?, ?, 1, ?, ?)
        """,
        title,
        content,
        1 if access_role == "premium" else 0,
        access_role,
        now,
        now,
    )
    row = await db.fetchone("SELECT last_insert_rowid() as id")
    return int(row["id"]) if row else 0


async def update_section(
    db: Database, section_id: int, title: str, content: str, access_role: str
) -> None:
    access_role = normalize_access_role(access_role)
    await db.execute(
        """
        UPDATE sections
        SET title = ?, content = ?, is_premium = ?, access_role = ?, updated_at = ?
        WHERE id = ?
        """,
        title,
        content,
        1 if access_role == "premium" else 0,
        access_role,
        utcnow_iso(),
        section_id,
    )


async def toggle_section(db: Database, section_id: int, is_active: bool) -> None:
    await db.execute(
        """
        UPDATE sections
        SET is_active = ?, updated_at = ?
        WHERE id = ?
        """,
        1 if is_active else 0,
        utcnow_iso(),
        section_id,
    )
