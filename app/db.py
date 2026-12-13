import sqlite3
import threading
import time
from pathlib import Path

GROUP_COLUMNS = (
    "enabled", "post_hour", "post_minute", "podcast_name", "host_a_name",
    "host_a_voice", "host_b_name", "host_b_voice", "intro_text",
)


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._c = sqlite3.connect(str(path), check_same_thread=False)
        self._c.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        with self._lock:
            version = self._c.execute("PRAGMA user_version").fetchone()[0]
            self._c.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages(
                    id TEXT PRIMARY KEY, group_jid TEXT NOT NULL, sender TEXT NOT NULL,
                    text TEXT NOT NULL, ts INTEGER NOT NULL, ignored INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS idx_msg ON messages(group_jid, ts);
                """
            )
            if version < 2:  # a versão 1 (um grupo só) não guardava nada que valha migrar
                self._c.execute("DROP TABLE IF EXISTS episodes")
            self._c.executescript(
                """
                CREATE TABLE IF NOT EXISTS groups(
                    jid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 0,
                    post_hour INTEGER NOT NULL DEFAULT 19, post_minute INTEGER NOT NULL DEFAULT 0,
                    podcast_name TEXT NOT NULL DEFAULT '',
                    host_a_name TEXT NOT NULL DEFAULT '', host_a_voice TEXT NOT NULL DEFAULT '',
                    host_b_name TEXT NOT NULL DEFAULT '', host_b_voice TEXT NOT NULL DEFAULT '',
                    intro_text TEXT NOT NULL DEFAULT '', last_auto_date TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS episodes(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, group_jid TEXT NOT NULL,
                    group_name TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL,
                    window_start INTEGER NOT NULL, window_end INTEGER NOT NULL,
                    messages INTEGER NOT NULL DEFAULT 0, engine TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
                    ogg_path TEXT NOT NULL DEFAULT '', mp3_path TEXT NOT NULL DEFAULT '',
                    sent INTEGER NOT NULL DEFAULT 0, trigger TEXT NOT NULL DEFAULT 'manual');
                """
            )
            self._c.execute("PRAGMA user_version=2")
            self._c.commit()

    # ---------- mensagens ----------
    def add_message(self, msg_id, group_jid, sender, text, ts) -> None:
        with self._lock:
            self._c.execute(
                "INSERT OR IGNORE INTO messages(id,group_jid,sender,text,ts) VALUES(?,?,?,?,?)",
                (msg_id, group_jid, sender, text, ts),
            )
            self._c.commit()

    def ignore_message(self, msg_id: str, group_jid: str) -> None:
        with self._lock:
            self._c.execute(
                "INSERT INTO messages(id,group_jid,sender,text,ts,ignored) VALUES(?,?,?,?,?,1) "
                "ON CONFLICT(id) DO UPDATE SET ignored=1",
                (msg_id, group_jid, "", "", int(time.time())),
            )
            self._c.commit()

    def messages_between(self, group_jid, start, end) -> list[tuple[str, str, int]]:
        with self._lock:
            rows = self._c.execute(
                "SELECT sender,text,ts FROM messages WHERE group_jid=? AND ignored=0 "
                "AND ts>=? AND ts<? ORDER BY ts",
                (group_jid, start, end),
            ).fetchall()
        return [(r["sender"], r["text"], r["ts"]) for r in rows]

    def count_messages_since(self, group_jid: str, since: int) -> int:
        with self._lock:
            return self._c.execute(
                "SELECT COUNT(*) FROM messages WHERE group_jid=? AND ignored=0 AND ts>=?",
                (group_jid, since),
            ).fetchone()[0]

    def purge_messages_older_than(self, ts: int) -> None:
        with self._lock:
            self._c.execute("DELETE FROM messages WHERE ts<?", (ts,))
            self._c.commit()

    # ---------- grupos ----------
    def get_group(self, jid: str) -> dict | None:
        with self._lock:
            r = self._c.execute("SELECT * FROM groups WHERE jid=?", (jid,)).fetchone()
        return dict(r) if r else None

    def list_groups(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._c.execute("SELECT * FROM groups ORDER BY name")]

    def enabled_jids(self) -> set[str]:
        with self._lock:
            return {r["jid"] for r in self._c.execute("SELECT jid FROM groups WHERE enabled=1")}

    def save_group(self, jid: str, name: str | None = None, **fields) -> dict:
        with self._lock:
            if not self.get_group(jid):
                self._c.execute("INSERT INTO groups(jid,name) VALUES(?,?)", (jid, name or ""))
            if name:
                self._c.execute("UPDATE groups SET name=? WHERE jid=?", (name, jid))
            for k, v in fields.items():
                if k in GROUP_COLUMNS:
                    self._c.execute(f"UPDATE groups SET {k}=? WHERE jid=?", (v, jid))
            self._c.commit()
        return self.get_group(jid)  # type: ignore[return-value]

    def set_last_auto(self, jid: str, day: str) -> None:
        with self._lock:
            self._c.execute("UPDATE groups SET last_auto_date=? WHERE jid=?", (day, jid))
            self._c.commit()

    # ---------- episódios ----------
    def add_episode(self, group_jid, group_name, start, end, trigger, status="gerando") -> int:
        with self._lock:
            cur = self._c.execute(
                "INSERT INTO episodes(group_jid,group_name,created_at,window_start,window_end,"
                "status,trigger) VALUES(?,?,?,?,?,?,?)",
                (group_jid, group_name, int(time.time()), start, end, status, trigger),
            )
            self._c.commit()
            return cur.lastrowid  # type: ignore[return-value]

    def update_episode(self, ep_id: int, **fields) -> None:
        allowed = {"messages", "engine", "status", "error", "ogg_path", "mp3_path", "sent"}
        with self._lock:
            for k, v in fields.items():
                if k in allowed:
                    self._c.execute(f"UPDATE episodes SET {k}=? WHERE id=?", (v, ep_id))
            self._c.commit()

    def get_episode(self, ep_id: int) -> dict | None:
        with self._lock:
            r = self._c.execute("SELECT * FROM episodes WHERE id=?", (ep_id,)).fetchone()
        return dict(r) if r else None

    def list_episodes(self, group_jid: str | None = None, limit: int = 100) -> list[dict]:
        sql, args = "SELECT * FROM episodes", []
        if group_jid:
            sql += " WHERE group_jid=?"
            args.append(group_jid)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return [dict(r) for r in self._c.execute(sql, args)]

    def last_sent_window_end(self, group_jid: str) -> int | None:
        with self._lock:
            r = self._c.execute(
                "SELECT MAX(window_end) FROM episodes WHERE group_jid=? AND sent=1", (group_jid,)
            ).fetchone()
        return r[0] if r and r[0] else None

    def delete_episode(self, ep_id: int) -> None:
        with self._lock:
            self._c.execute("DELETE FROM episodes WHERE id=? AND sent=0", (ep_id,))
            self._c.commit()

    def hide_episode_files(self, ep_id: int) -> None:
        self.update_episode(ep_id, ogg_path="", mp3_path="")

    def episodes_older_than(self, ts: int) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._c.execute(
                "SELECT * FROM episodes WHERE created_at<? AND (ogg_path!='' OR mp3_path!='')", (ts,))]
