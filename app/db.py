import sqlite3
import threading
import time
from pathlib import Path


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._c = sqlite3.connect(str(path), check_same_thread=False)
        self._c.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages(
                id TEXT PRIMARY KEY,
                group_jid TEXT NOT NULL,
                sender TEXT NOT NULL,
                text TEXT NOT NULL,
                ts INTEGER NOT NULL,
                ignored INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_msg ON messages(group_jid, ts);
            CREATE TABLE IF NOT EXISTS episodes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_jid TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                window_end INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            """
        )

    def add_message(self, msg_id: str, group_jid: str, sender: str, text: str, ts: int) -> None:
        with self._lock:
            self._c.execute(
                "INSERT OR IGNORE INTO messages(id,group_jid,sender,text,ts) VALUES(?,?,?,?,?)",
                (msg_id, group_jid, sender, text, ts),
            )
            self._c.commit()

    def ignore_message(self, msg_id: str, group_jid: str) -> None:
        """Marca uma mensagem (ex.: o próprio podcast enviado) para não entrar em resumos."""
        with self._lock:
            self._c.execute(
                "INSERT INTO messages(id,group_jid,sender,text,ts,ignored) VALUES(?,?,?,?,?,1) "
                "ON CONFLICT(id) DO UPDATE SET ignored=1",
                (msg_id, group_jid, "", "", int(time.time())),
            )
            self._c.commit()

    def messages_between(self, group_jid: str, start: int, end: int) -> list[tuple[str, str, int]]:
        with self._lock:
            rows = self._c.execute(
                "SELECT sender,text,ts FROM messages WHERE group_jid=? AND ignored=0 "
                "AND ts>=? AND ts<? ORDER BY ts",
                (group_jid, start, end),
            ).fetchall()
        return rows

    def last_window_end(self, group_jid: str) -> int | None:
        with self._lock:
            row = self._c.execute(
                "SELECT MAX(window_end) FROM episodes WHERE group_jid=?", (group_jid,)
            ).fetchone()
        return row[0] if row and row[0] else None

    def add_episode(self, group_jid: str, start: int, end: int) -> None:
        with self._lock:
            self._c.execute(
                "INSERT INTO episodes(group_jid,window_start,window_end,created_at) VALUES(?,?,?,?)",
                (group_jid, start, end, int(time.time())),
            )
            self._c.commit()

    def purge_older_than(self, ts: int) -> None:
        with self._lock:
            self._c.execute("DELETE FROM messages WHERE ts<?", (ts,))
            self._c.commit()
