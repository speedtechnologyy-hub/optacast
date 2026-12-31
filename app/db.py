import secrets
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .textutil import phone_digits, phone_variants

GROUP_COLUMNS = (
    "enabled", "post_hour", "post_minute", "podcast_name", "host_a_name",
    "host_a_voice", "host_b_name", "host_b_voice", "intro_text",
    "skip_days", "skip_date", "tone", "text_summary", "review", "sfx_mode", "pace", "account", "spoken_name", "pronunciations", "about", "jornal",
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
            self._c.executescript(
                """
                CREATE TABLE IF NOT EXISTS memory(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, group_jid TEXT NOT NULL,
                    created_at INTEGER NOT NULL, note TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS idx_mem ON memory(group_jid, created_at);
                """
            )
            if version < 4:  # só acrescenta colunas: nada do que já existe é perdido
                for stmt in (
                    "ALTER TABLE episodes ADD COLUMN share_token TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE groups ADD COLUMN feed_token TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE groups ADD COLUMN skip_days TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE groups ADD COLUMN skip_date TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE groups ADD COLUMN tone TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE groups ADD COLUMN text_summary INTEGER NOT NULL DEFAULT 0",
                ):
                    try:
                        self._c.execute(stmt)
                    except sqlite3.OperationalError:
                        pass
            self._c.execute(
                "CREATE TABLE IF NOT EXISTS people(pid TEXT PRIMARY KEY, name TEXT NOT NULL, updated_at INTEGER NOT NULL)"
            )
            self._c.execute("CREATE TABLE IF NOT EXISTS nicknames(pid TEXT PRIMARY KEY, name TEXT NOT NULL)")
            self._c.execute("CREATE TABLE IF NOT EXISTS seen(id TEXT NOT NULL, src TEXT NOT NULL, "
                            "group_jid TEXT NOT NULL, ts INTEGER NOT NULL, PRIMARY KEY(id, src))")
            try:  # quem mandou (identificador), para o nome escolhido no painel valer sempre; só acrescenta coluna
                self._c.execute("ALTER TABLE messages ADD COLUMN pid TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError:
                pass
            try:  # episódio que o dono curtiu: vira modelo de estilo dos próximos (só do mesmo grupo)
                self._c.execute("ALTER TABLE episodes ADD COLUMN liked INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:
                pass
            try:  # jornal do dia em imagem, junto com o áudio
                self._c.execute("ALTER TABLE groups ADD COLUMN jornal INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:
                pass
            try:  # quem é quem no grupo, escrito pelo dono (só vale para este grupo)
                self._c.execute("ALTER TABLE groups ADD COLUMN about TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError:
                pass
            try:  # ritmo da fala: "" = natural, "medio", "rapido"
                self._c.execute("ALTER TABLE groups ADD COLUMN pace TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError:
                pass
            try:  # sons de efeito: "" = de vez em quando, "nunca" = sem som
                self._c.execute("ALTER TABLE groups ADD COLUMN sfx_mode TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError:
                pass
            try:  # revisar antes de enviar (por grupo); só acrescenta coluna
                self._c.execute("ALTER TABLE groups ADD COLUMN review INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:
                pass
            self._c.execute(
                "CREATE TABLE IF NOT EXISTS accounts(instance TEXT PRIMARY KEY, label TEXT NOT NULL, "
                "created_at INTEGER NOT NULL)"
            )
            if version < 5:
                try:  # '' = número principal (o do .env)
                    self._c.execute("ALTER TABLE groups ADD COLUMN account TEXT NOT NULL DEFAULT ''")
                except sqlite3.OperationalError:
                    pass
            if version < 6:
                try:
                    self._c.execute("ALTER TABLE groups ADD COLUMN spoken_name TEXT NOT NULL DEFAULT ''")
                except sqlite3.OperationalError:
                    pass
            if version < 7:
                try:
                    self._c.execute("ALTER TABLE groups ADD COLUMN pronunciations TEXT NOT NULL DEFAULT ''")
                except sqlite3.OperationalError:
                    pass
            for r in self._c.execute("SELECT id FROM episodes WHERE share_token=''").fetchall():
                self._c.execute(
                    "UPDATE episodes SET share_token=? WHERE id=?", (secrets.token_urlsafe(12), r["id"])
                )
            self._c.execute("PRAGMA user_version=7")
            self._c.commit()

    def fail_orphans(self) -> int:
        """Episódios que ficaram "gerando" porque o sistema reiniciou no meio viram erro.
        Se era um episódio automático, o grupo volta a ficar "devendo" o de hoje (roda de novo dentro da janela)."""
        with self._lock:
            auto = [r[0] for r in self._c.execute(
                "SELECT DISTINCT group_jid FROM episodes WHERE status='gerando' AND trigger='auto'").fetchall()]
            n = self._c.execute(
                "UPDATE episodes SET status='erro', error='Interrompido: o sistema reiniciou antes de terminar. "
                "Gere de novo.' WHERE status='gerando'"
            ).rowcount
            for jid in auto:
                self._c.execute("UPDATE groups SET last_auto_date='' WHERE jid=?", (jid,))
            self._c.commit()
        return n

    # ---------- mensagens ----------
    def add_message(self, msg_id, group_jid, sender, text, ts, pid="") -> None:
        with self._lock:
            self._c.execute(
                "INSERT OR IGNORE INTO messages(id,group_jid,sender,text,ts,pid) VALUES(?,?,?,?,?,?)",
                (msg_id, group_jid, sender, text, ts, pid),
            )
            self._c.commit()

    def mark_seen(self, msg_id: str, src: str, group_jid: str, ts: int) -> None:
        """Anota por qual motor ("evo" ou "waha") cada mensagem chegou, para comparar os dois."""
        with self._lock:
            self._c.execute("INSERT OR IGNORE INTO seen(id,src,group_jid,ts) VALUES(?,?,?,?)",
                            (msg_id, src, group_jid, ts))
            self._c.commit()

    def engine_compare(self, since_ts: int, grace_s: int = 600) -> dict:
        """Quantas mensagens cada motor recebeu e quantas o WAHA viu que a Evolution nunca entregou."""
        now = int(time.time())
        with self._lock:
            def n(q, *a):
                return self._c.execute(q, a).fetchone()[0]
            return {
                "evo": n("SELECT COUNT(*) FROM seen WHERE src='evo' AND ts>=?", since_ts),
                "waha": n("SELECT COUNT(*) FROM seen WHERE src='waha' AND ts>=?", since_ts),
                "evo_perdeu": n("SELECT COUNT(*) FROM seen w WHERE w.src='waha' AND w.ts>=? AND w.ts<? AND NOT EXISTS("
                                "SELECT 1 FROM seen e WHERE e.id=w.id AND e.src='evo')", since_ts, now - grace_s),
                "waha_perdeu": n("SELECT COUNT(*) FROM seen e WHERE e.src='evo' AND e.ts>=? AND e.ts<? AND NOT EXISTS("
                                 "SELECT 1 FROM seen w WHERE w.id=e.id AND w.src='waha')", since_ts, now - grace_s),
            }

    def get_person(self, pid: str) -> str:
        with self._lock:
            if not pid.startswith("tel:"):  # apelido que você definiu no painel vence qualquer outro nome
                n = self._c.execute("SELECT name FROM nicknames WHERE pid=?", (pid,)).fetchone()
                if n:
                    return n["name"]
            r = self._c.execute("SELECT name FROM people WHERE pid=?", (pid,)).fetchone()
        name = r["name"] if r else ""
        if not pid.startswith("tel:") and phone_digits(name):
            return ""  # "nome" que é só número não é nome (lixo de versões antigas)
        if not any(c.isalnum() for c in name):
            return ""  # perfil só com símbolo ou emoji não dá para falar: segue para agenda, etiqueta ou final do número
        return name

    def set_nickname(self, pid: str, name: str) -> None:
        name = " ".join(name.split())[:60]
        with self._lock:
            if name:
                self._c.execute("INSERT INTO nicknames(pid,name) VALUES(?,?) "
                                "ON CONFLICT(pid) DO UPDATE SET name=excluded.name", (pid, name))
            else:
                self._c.execute("DELETE FROM nicknames WHERE pid=?", (pid,))
            self._c.commit()

    def list_nicknames(self) -> dict:
        with self._lock:
            return {r["pid"]: r["name"] for r in self._c.execute("SELECT pid,name FROM nicknames")}

    def message_times(self, group_jid: str, since_ts: int) -> list[int]:
        with self._lock:
            return [r["ts"] for r in self._c.execute(
                "SELECT ts FROM messages WHERE group_jid=? AND ts>? AND ignored=0", (group_jid, since_ts))]

    def name_by_phone(self, phone: str) -> str:
        """Nome de quem tem esse telefone. A pessoa pode estar guardada só pelo identificador interno do WhatsApp:
        nesse caso acha o identificador pelo telefone e usa o nome dele."""
        for p in phone_variants(phone):
            if nm := self.get_person(p):
                return nm
            with self._lock:
                rows = self._c.execute("SELECT pid FROM people WHERE pid LIKE 'tel:%' AND name=? "
                                       "ORDER BY updated_at DESC", (p,)).fetchall()
            for r in rows:
                if nm := self.get_person(r["pid"][4:]):
                    return nm
        return ""

    def set_person(self, pid: str, name: str) -> None:
        if not pid.startswith("tel:") and name.replace("+", "").replace(" ", "").isdigit():
            return
        with self._lock:
            self._c.execute(
                "INSERT INTO people(pid,name,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(pid) DO UPDATE SET name=excluded.name, updated_at=excluded.updated_at",
                (pid, name, int(time.time())))
            self._c.commit()

    def live_messages(self, group_jid: str, since_ts: int) -> list:
        """(quem, texto, ts) do que chegou pelo WhatsApp, sem as importadas de arquivo."""
        with self._lock:
            return [tuple(r) for r in self._c.execute(
                "SELECT sender, text, ts FROM messages WHERE group_jid=? AND ts>=? AND id NOT LIKE 'imp-%'",
                (group_jid, since_ts)).fetchall()]

    def reconcile_imported(self) -> tuple[int, int]:
        """Conserta o que já foi importado: esconde a mensagem que também chegou ao vivo e dá à importada o mesmo nome
        que a pessoa tem ao vivo. Cada grupo é tratado sozinho. Devolve (repetidas, nomes acertados)."""
        from .chatimport import match_live
        hidden = renamed = 0
        with self._lock:
            jids = [r[0] for r in self._c.execute("SELECT DISTINCT group_jid FROM messages WHERE id LIKE 'imp-%'")]
        for jid in jids:
            with self._lock:
                imp = [tuple(r) for r in self._c.execute(
                    "SELECT id,ts,sender,text FROM messages WHERE group_jid=? AND id LIKE 'imp-%' AND ignored=0 ORDER BY ts", (jid,))]
            dup, alias = match_live(self.live_messages(jid, 0), [r[1:] for r in imp])
            with self._lock:
                for i, (mid, _ts, who, _t) in enumerate(imp):
                    if i in dup:
                        self._c.execute("UPDATE messages SET ignored=1 WHERE id=?", (mid,))
                        hidden += 1
                    elif who in alias:
                        self._c.execute("UPDATE messages SET sender=? WHERE id=?", (alias[who], mid))
                        renamed += 1
                self._c.commit()
        return hidden, renamed

    def count_message(self, msg_id: str) -> int:
        with self._lock:
            return self._c.execute("SELECT COUNT(*) FROM messages WHERE id=?", (msg_id,)).fetchone()[0]

    def update_message_text(self, msg_id: str, text: str) -> None:
        with self._lock:
            self._c.execute("UPDATE messages SET text=? WHERE id=?", (text, msg_id))
            self._c.commit()

    def ignore_message(self, msg_id: str, group_jid: str) -> None:
        with self._lock:
            self._c.execute(
                "INSERT INTO messages(id,group_jid,sender,text,ts,ignored) VALUES(?,?,?,?,?,1) "
                "ON CONFLICT(id) DO UPDATE SET ignored=1",
                (msg_id, group_jid, "", "", int(time.time())),
            )
            self._c.commit()

    def audio_ids(self, group_jid: str, start: int, end: int) -> list[tuple[str, int]]:
        """(id da mensagem, hora) dos áudios transcritos do período."""
        with self._lock:
            return [(r["id"], r["ts"]) for r in self._c.execute(
                "SELECT id,ts FROM messages WHERE group_jid=? AND ignored=0 AND ts>=? AND ts<? AND text LIKE '[áudio] %' ORDER BY ts",
                (group_jid, start, end))]

    def messages_between(self, group_jid, start, end) -> list[tuple[str, str, int]]:
        with self._lock:
            rows = self._c.execute(
                "SELECT sender,text,ts,pid FROM messages WHERE group_jid=? AND ignored=0 "
                "AND ts>=? AND ts<? ORDER BY ts",
                (group_jid, start, end),
            ).fetchall()
        who, ids = self._chosen_names(group_jid), None
        out = []
        for r in rows:
            name = who(r["sender"], r["pid"])
            if not any(c.isalnum() for c in name):  # nome só com símbolo: usa o identificador para achar outro nome
                if ids is None:
                    ids = self._pid_by_name(group_jid)
                name = r["pid"] or ids.get(r["sender"]) or name
            out.append((name, r["text"], r["ts"]))
        return out

    def _pid_by_name(self, group_jid: str) -> dict[str, str]:
        """Nome do perfil -> identificador, só quando não há dúvida (mensagens antigas e importadas não têm identificador)."""
        out: dict[str, set] = {}
        with self._lock:
            mine = self._c.execute("SELECT DISTINCT sender,pid FROM messages WHERE group_jid=? AND pid!=''", (group_jid,)).fetchall()
            known = self._c.execute("SELECT name,pid FROM people WHERE pid NOT LIKE '%:%' AND LENGTH(pid)>=14").fetchall()
        for r in mine:
            out.setdefault(r["sender"], set()).add(r["pid"])
        for r in known:
            if r["name"] not in {m["sender"] for m in mine}:
                out.setdefault(r["name"], set()).add(r["pid"])
        return {n: next(iter(p)) for n, p in out.items() if len(p) == 1}

    def _chosen_names(self, group_jid: str):
        """Devolve uma função (remetente, identificador) -> nome: o que você cadastrou no painel vence qualquer outro."""
        nick = self.list_nicknames()
        if not nick:
            return lambda sender, pid: sender
        ids = self._pid_by_name(group_jid)

        def name(sender: str, pid: str) -> str:
            pid = pid or ids.get(sender) or phone_digits(sender)
            if not pid:
                return sender
            tel = self.get_person("tel:" + pid)
            for k in [pid, *(phone_variants(tel) if tel else phone_variants(pid))]:
                if k in nick:
                    return nick[k]
            return sender
        return name

    def recent_people(self, group_jid: str, since_ts: int) -> list[tuple[str, str, int, str]]:
        """(identificador, nome guardado, quantas mensagens, exemplo) de quem falou no grupo desde since_ts."""
        ids = self._pid_by_name(group_jid)
        with self._lock:
            rows = self._c.execute("SELECT sender,pid,text FROM messages WHERE group_jid=? AND ts>? AND ignored=0",
                                   (group_jid, since_ts)).fetchall()
        out: dict[str, list] = {}
        for r in rows:
            pid = r["pid"] or ids.get(r["sender"]) or phone_digits(r["sender"]) or (
                "" if any(c.isalnum() for c in r["sender"]) else r["sender"])
            if not pid:
                continue
            o = out.setdefault(pid, [r["sender"], 0, ""])
            o[1] += 1
            if phone_digits(o[0]) and not phone_digits(r["sender"]):
                o[0] = r["sender"]
            if len(r["text"]) > len(o[2]):
                o[2] = r["text"]
        return sorted(((p, o[0], o[1], o[2][:90]) for p, o in out.items()), key=lambda x: -x[2])

    def last_incoming(self, group_jid: str, exclude_sender: str) -> tuple[int, int]:
        """(hora da última mensagem de OUTRA pessoa, quantas houve nas 48 h antes dela)."""
        with self._lock:
            r = self._c.execute(
                "SELECT MAX(ts) FROM messages WHERE group_jid=? AND ignored=0 AND sender<>? AND sender<>'Você'",
                (group_jid, exclude_sender)).fetchone()[0]
            if not r:
                return 0, 0
            n = self._c.execute(
                "SELECT COUNT(*) FROM messages WHERE group_jid=? AND ignored=0 AND sender<>? AND ts>?",
                (group_jid, exclude_sender, r - 48 * 3600)).fetchone()[0]
        return int(r), int(n)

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

    def enabled_map(self) -> dict[str, str]:
        """jid -> número (instância) dos grupos ligados; '' = o principal."""
        with self._lock:
            return {r["jid"]: r["account"] for r in self._c.execute("SELECT jid,account FROM groups WHERE enabled=1")}

    # ---------- números (contas de WhatsApp) ----------
    def list_accounts(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._c.execute("SELECT * FROM accounts ORDER BY created_at")]

    def add_account(self, instance: str, label: str) -> None:
        with self._lock:
            self._c.execute(
                "INSERT OR REPLACE INTO accounts(instance,label,created_at) VALUES(?,?,?)",
                (instance, label, int(time.time())),
            )
            self._c.commit()

    def remove_account(self, instance: str) -> None:
        with self._lock:
            self._c.execute("DELETE FROM accounts WHERE instance=?", (instance,))
            self._c.commit()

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
                "status,trigger,share_token) VALUES(?,?,?,?,?,?,?,?)",
                (group_jid, group_name, int(time.time()), start, end, status, trigger,
                 secrets.token_urlsafe(12)),
            )
            self._c.commit()
            return cur.lastrowid  # type: ignore[return-value]

    def update_episode(self, ep_id: int, **fields) -> None:
        allowed = {"messages", "engine", "status", "error", "ogg_path", "mp3_path", "sent", "liked"}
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

    def get_episode_by_token(self, token: str) -> dict | None:
        if not token:
            return None
        with self._lock:
            r = self._c.execute("SELECT * FROM episodes WHERE share_token=?", (token,)).fetchone()
        return dict(r) if r else None

    # ---------- feed RSS ----------
    def ensure_feed_token(self, jid: str) -> str:
        with self._lock:
            r = self._c.execute("SELECT feed_token FROM groups WHERE jid=?", (jid,)).fetchone()
            if r and r["feed_token"]:
                return r["feed_token"]
            tok = secrets.token_urlsafe(16)
            self._c.execute("UPDATE groups SET feed_token=? WHERE jid=?", (tok, jid))
            self._c.commit()
            return tok

    def group_by_feed_token(self, token: str) -> dict | None:
        if not token:
            return None
        with self._lock:
            r = self._c.execute("SELECT * FROM groups WHERE feed_token=?", (token,)).fetchone()
        return dict(r) if r else None

    # ---------- memória dos episódios (piadas internas, assuntos) ----------
    def add_memory(self, jid: str, note: str, keep: int = 30) -> None:
        note = note.strip()
        if not note:
            return
        with self._lock:
            self._c.execute(
                "INSERT INTO memory(group_jid,created_at,note) VALUES(?,?,?)",
                (jid, int(time.time()), note[:600]),
            )
            self._c.execute(
                "DELETE FROM memory WHERE group_jid=? AND id NOT IN "
                "(SELECT id FROM memory WHERE group_jid=? ORDER BY id DESC LIMIT ?)",
                (jid, jid, keep),
            )
            self._c.commit()

    def recent_memory(self, jid: str, days: int = 14, limit: int = 5) -> list[str]:
        since = int(time.time()) - days * 86400
        with self._lock:
            rows = self._c.execute(
                "SELECT note FROM memory WHERE group_jid=? AND created_at>=? "
                "ORDER BY id DESC LIMIT ?", (jid, since, limit)).fetchall()
        return [r["note"] for r in reversed(rows)]

    # ---------- atividade (painel) ----------
    def activity(self, jid: str, days: int, tz: str) -> dict:
        zone = ZoneInfo(tz)
        now = datetime.now(zone)
        start = int((now.replace(hour=0, minute=0, second=0, microsecond=0)).timestamp()) - (days - 1) * 86400
        rows = self.messages_between(jid, start, int(time.time()) + 60)
        by_day: dict[str, int] = {}
        for i in range(days):
            d = datetime.fromtimestamp(start + i * 86400 + 3600, zone)
            by_day[d.strftime("%d/%m")] = 0
        hours = [0] * 24
        who: dict[str, int] = {}
        for sender, _text, ts in rows:
            dt = datetime.fromtimestamp(ts, zone)
            k = dt.strftime("%d/%m")
            if k in by_day:
                by_day[k] += 1
            hours[dt.hour] += 1
            who[sender] = who.get(sender, 0) + 1
        ranking = sorted(who.items(), key=lambda kv: -kv[1])[:5]
        return {
            "days": [{"d": k, "n": v} for k, v in by_day.items()], "hours": hours,
            "ranking": [{"who": w, "n": n} for w, n in ranking], "total": len(rows),
        }

    # ---------- backup ----------
    def backup(self, dest_dir: Path, keep: int = 7) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"optacast-{datetime.now():%Y%m%d}.db"
        with self._lock:
            out = sqlite3.connect(str(dest))
            try:
                self._c.backup(out)
            finally:
                out.close()
        for old in sorted(dest_dir.glob("optacast-*.db"))[:-keep]:
            old.unlink(missing_ok=True)
        return dest
