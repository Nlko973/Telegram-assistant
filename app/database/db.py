from __future__ import annotations

import asyncio
from pathlib import Path
import shutil
import sqlite3
import tempfile

import aiosqlite

from app.database.schema import SCHEMA_SQL


class Database:
    def __init__(self, path: str) -> None:
        self._path = path
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    @property
    def path(self) -> str:
        return self._path

    @property
    def connection(self) -> aiosqlite.Connection:
        if not self._conn:
            raise RuntimeError("Database connection is not initialized.")
        return self._conn

    async def connect(self) -> None:
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    async def init_schema(self) -> None:
        async with self._lock:
            await self._init_schema_unlocked()

    async def _init_schema_unlocked(self) -> None:
        await self.connection.executescript(SCHEMA_SQL)
        await self._migrate_schema()
        await self.connection.commit()

    async def _migrate_schema(self) -> None:
        async with self.connection.execute("PRAGMA table_info(sections)") as cursor:
            columns = {row["name"] for row in await cursor.fetchall()}
        if "access_role" not in columns:
            await self.connection.execute(
                "ALTER TABLE sections ADD COLUMN access_role TEXT NOT NULL DEFAULT 'guest'"
            )
            await self.connection.execute(
                "UPDATE sections SET access_role = CASE WHEN is_premium = 1 THEN 'premium' ELSE 'guest' END"
            )

    async def execute(self, query: str, *params: object) -> None:
        async with self._lock:
            await self.connection.execute(query, params)
            await self.connection.commit()

    async def fetchone(self, query: str, *params: object) -> aiosqlite.Row | None:
        async with self._lock:
            async with self.connection.execute(query, params) as cursor:
                return await cursor.fetchone()

    async def fetchall(self, query: str, *params: object) -> list[aiosqlite.Row]:
        async with self._lock:
            async with self.connection.execute(query, params) as cursor:
                return await cursor.fetchall()

    async def executemany(self, query: str, params: list[tuple[object, ...]]) -> None:
        async with self._lock:
            await self.connection.executemany(query, params)
            await self.connection.commit()

    async def backup_to(self, target_path: str | Path) -> None:
        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        async with self._lock:
            await self.connection.commit()
            backup_connection = await aiosqlite.connect(target)
            try:
                await self.connection.backup(backup_connection)
            finally:
                await backup_connection.close()

    async def replace_from(self, source_path: str | Path) -> None:
        source = Path(source_path)
        self._validate_backup(source)
        destination = Path(self._path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        backup_path = destination.with_suffix(destination.suffix + ".before-restore")

        async with self._lock:
            if self._conn:
                await self._conn.close()
                self._conn = None
            if destination.exists():
                shutil.copy2(destination, backup_path)
            try:
                shutil.copy2(source, destination)
                await self.connect()
                await self._init_schema_unlocked()
            except Exception:
                if self._conn:
                    await self._conn.close()
                    self._conn = None
                if backup_path.exists():
                    shutil.copy2(backup_path, destination)
                await self.connect()
                await self._init_schema_unlocked()
                raise
            finally:
                if backup_path.exists():
                    backup_path.unlink()

    def _validate_backup(self, source: Path) -> None:
        required_tables = {
            "users",
            "permissions",
            "messages",
            "message_links",
            "conversations",
            "bans",
            "audit_logs",
            "settings",
            "media",
            "access_requests",
            "sections",
        }
        if not source.is_file():
            raise ValueError("Backup file is missing.")
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_db = Path(tmp_dir) / "uploaded.db"
            shutil.copy2(source, temp_db)
            connection = sqlite3.connect(temp_db)
            try:
                integrity = connection.execute("PRAGMA integrity_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise ValueError("SQLite integrity check failed.")
                rows = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
                tables = {row[0] for row in rows}
                missing = required_tables - tables
                if missing:
                    raise ValueError(
                        "Backup does not match this application schema."
                    )
            finally:
                connection.close()
