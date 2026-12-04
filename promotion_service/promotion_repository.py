"""Persistência de interesses de promoções em SQLite."""

import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB: Path = Path(__file__).resolve().parent / "promotion.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS interesses_cliente (
    client_id   TEXT    NOT NULL,
    categoria   TEXT    NOT NULL,
    criado_em   INTEGER NOT NULL,
    PRIMARY KEY (client_id, categoria)
);
CREATE INDEX IF NOT EXISTS idx_interesses_cliente_categoria ON interesses_cliente (categoria);
"""


def _now() -> int:
    return int(time.time() * 1000)


class PromotionRepository:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = str(db_path or os.getenv("PROMOTION_DB") or DEFAULT_DB)
        self._mem_conn: sqlite3.Connection | None = None
        if self.db_path == ":memory:":
            self._mem_conn = sqlite3.connect(":memory:", timeout=10, isolation_level=None, check_same_thread=False)
            self._mem_conn.row_factory = sqlite3.Row
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        if self._mem_conn is not None:
            return self._mem_conn
        conn = sqlite3.connect(self.db_path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def _close_quietly(self, conn: sqlite3.Connection) -> None:
        if self._mem_conn is None:
            try:
                conn.close()
            except Exception:
                pass

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            self._close_quietly(conn)

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            if self._mem_conn is None:
                conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
        finally:
            self._close_quietly(conn)

    def save_interests(self, client_id: str, categorias: list[str]) -> list[str]:
        """Salva (ou renova) as categorias de interesse de um cliente de forma atômica."""
        now = _now()
        cats_clean = sorted({c.strip() for c in categorias if c.strip()})
        with self._tx() as conn:
            for cat in cats_clean:
                conn.execute(
                    "INSERT INTO interesses_cliente (client_id, categoria, criado_em) VALUES (?, ?, ?) "
                    "ON CONFLICT(client_id, categoria) DO UPDATE SET criado_em = excluded.criado_em",
                    (client_id, cat, now),
                )
        return cats_clean

    def remove_interests(self, client_id: str, categorias: list[str] | None = None) -> int:
        """Remove as categorias informadas do cliente (ou todas, se None). Retorna quantas removeu."""
        with self._tx() as conn:
            if categorias is None:
                cur = conn.execute("DELETE FROM interesses_cliente WHERE client_id = ?", (client_id,))
            else:
                cats = [c.strip().lower() for c in categorias if c.strip()]
                cur = conn.execute(
                    f"DELETE FROM interesses_cliente WHERE client_id = ? "
                    f"AND LOWER(categoria) IN ({','.join('?' * len(cats))})",
                    (client_id, *cats),
                ) if cats else None
            return cur.rowcount if cur else 0

    def list_categories_with_subscribers(self) -> list[str]:
        """Retorna todas as categorias que possuem pelo menos um cliente inscrito."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT DISTINCT categoria FROM interesses_cliente ORDER BY categoria"
            ).fetchall()
            return [str(r["categoria"]) for r in rows]
        finally:
            self._close_quietly(conn)

    def get_interests(self, client_id: str) -> list[str]:
        """Retorna as categorias de interesse de um cliente."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT categoria FROM interesses_cliente WHERE client_id = ? ORDER BY categoria",
                (client_id,),
            ).fetchall()
            return [str(r["categoria"]) for r in rows]
        finally:
            self._close_quietly(conn)
