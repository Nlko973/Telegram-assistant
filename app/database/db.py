from __future__ import annotations

import aiosqlite

from app.database.schema import SCHEMA_SQL


class Database:
    def __init__(self, path: str) -> None:
        self._path = path
        self._conn: aiosqlite.Connection | None = None

    @property
    def connection(self) -> aiosqlite.Connection:
        if not self._conn:
            raise RuntimeError("Database connection is not initialized.")
        return self._conn

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    async def init_schema(self) -> None:
        await self.connection.executescript(SCHEMA_SQL)
        await self.connection.commit()

    async def execute(self, query: str, *params: object) -> None:
        await self.connection.execute(query, params)
        await self.connection.commit()

    async def fetchone(self, query: str, *params: object) -> aiosqlite.Row | None:
        async with self.connection.execute(query, params) as cursor:
            return await cursor.fetchone()

    async def fetchall(self, query: str, *params: object) -> list[aiosqlite.Row]:
        async with self.connection.execute(query, params) as cursor:
            return await cursor.fetchall()

    async def executemany(self, query: str, params: list[tuple[object, ...]]) -> None:
        await self.connection.executemany(query, params)
        await self.connection.commit()
