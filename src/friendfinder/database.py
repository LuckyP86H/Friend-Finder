"""A two-method database interface, with the D1 implementation the Worker uses.

The API depends on `Database`, not on D1, so tests can pass an ordinary SQLite database.
"""

from typing import Any, Protocol

Row = dict[str, Any]


class Conflict(Exception):
    """A uniqueness constraint rejected the write."""


class Database(Protocol):
    async def all(self, sql: str, *params: str | int) -> list[Row]: ...

    async def run(self, sql: str, *params: str | int) -> int:
        """Execute a write and return the number of rows it changed."""
        ...


class D1Database:
    def __init__(self, binding: Any) -> None:
        self._d1 = binding

    async def _execute(self, sql: str, params: tuple[str | int, ...]) -> Any:
        statement = self._d1.prepare(sql)
        if params:
            statement = statement.bind(*params)
        try:
            return await statement.run()
        except Exception as error:
            if "UNIQUE constraint failed" in str(error):
                raise Conflict from error
            raise

    async def all(self, sql: str, *params: str | int) -> list[Row]:
        result = await self._execute(sql, params)
        return [dict(row) for row in result.results]

    async def run(self, sql: str, *params: str | int) -> int:
        result = await self._execute(sql, params)
        return int(result.meta.changes)
