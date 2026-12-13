import dataclasses
import json
import logging
import re
import shutil
import threading
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from . import audio, script_writer, voice
from .config import Settings
from .db import DB
from .evolution import Evolution

log = logging.getLogger("pipeline")
MAX_TRANSCRIPT = 60_000
_running: set[str] = set()
_running_lock = threading.Lock()


def is_running(jid: str) -> bool:
    return jid in _running


def effective_settings(s: Settings, g: dict) -> Settings:
    """Aplica as configurações do grupo por cima das padrão (campo vazio = padrão)."""
    over = {}
    for field, key in (
        ("podcast_name", "podcast_name"), ("host_a", "host_a_name"), ("host_a_voice", "host_a_voice"),
        ("host_b", "host_b_name"), ("host_b_voice", "host_b_voice"), ("intro_text", "intro_text"),
    ):
        if g.get(key):
            over[field] = g[key]
    return dataclasses.replace(s, **over)


def compute_stats(rows, top: int = 3) -> dict:
    from collections import Counter

    c = Counter(who for who, _text, _ts in rows)
    return {"total": len(rows), "ranking": c.most_common(top)}


def format_transcript(rows, tz: str) -> str:
    zone = ZoneInfo(tz)
    lines = [f"[{datetime.fromtimestamp(ts, zone):%H:%M}] {who}: {text}" for who, text, ts in rows]
    return "\n".join(lines)[-MAX_TRANSCRIPT:]


def run_episode(s: Settings, db: DB, evo: Evolution, jid: str, send: bool,
                trigger: str = "manual", force: bool = False) -> dict:
    g = db.get_group(jid)
    if not g:
        return {"status": "grupo_desconhecido"}
    with _running_lock:
        if jid in _running:
            return {"status": "ja_rodando"}
        _running.add(jid)
    try:
        return _run(s, db, evo, g, send, trigger, force)
    finally:
        with _running_lock:
            _running.discard(jid)


def _run(s, db, evo, g, send, trigger, force) -> dict:
    jid = g["jid"]
    eff = effective_settings(s, g)
    end = int(time.time())
    # automático continua de onde o último parou; manual sempre olha as últimas 24h
    last = db.last_sent_window_end(jid) if trigger == "auto" else None
    start = last or end - 24 * 3600
    rows = db.messages_between(jid, start, end)
    if len(rows) < s.min_messages and not force:
        log.info("%s: só %d mensagens; sem episódio.", g["name"], len(rows))
        return {"status": "poucas_mensagens", "mensagens": len(rows)}

    ep_id = db.add_episode(jid, g["name"], start, end, trigger)
    db.update_episode(ep_id, messages=len(rows))
    work = None
    try:
        if not rows:
            raise RuntimeError("Nenhuma mensagem guardada ainda para este grupo.")
        turns = script_writer.write_script(
            format_transcript(rows, s.tz), eff, g["name"], compute_stats(rows),
            datetime.now(ZoneInfo(s.tz)).hour,
        )
        safe = re.sub(r"[^0-9A-Za-z]+", "_", jid)
        out_dir = s.data_dir / "episodes" / safe / f"{datetime.now(ZoneInfo(s.tz)):%Y%m%d-%H%M%S}"
        work = out_dir / "work"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "roteiro.json").write_text(
            json.dumps([t.__dict__ for t in turns], ensure_ascii=False, indent=2), encoding="utf-8")
        wavs, engine = voice.synthesize(turns, eff, work)
        ogg, mp3 = audio.build_episode(
            wavs, work, s.assets_dir, out_dir / "episodio", s.bg_music, s.bg_volume
        )
        db.update_episode(ep_id, engine=engine, ogg_path=str(ogg), mp3_path=str(mp3), status="gerado")
        if send:
            text_id = evo.send_text(jid, eff.intro_text.replace("{podcast}", eff.podcast_name))
            audio_id = evo.send_audio(jid, ogg, mp3)
            for mid in (text_id, audio_id):
                if mid:
                    db.ignore_message(mid, jid)
            db.update_episode(ep_id, status="enviado", sent=1)
            db.purge_messages_older_than(end - s.retention_days * 24 * 3600)
        return {"status": "enviado" if send else "gerado", "episodio": ep_id, "voz": engine}
    except Exception as e:  # noqa: BLE001
        log.exception("Falha ao gerar episódio")
        db.update_episode(ep_id, status="erro", error=str(e)[:300])
        return {"status": "erro", "erro": str(e)[:300]}
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)


def cleanup_old_episodes(s: Settings, db: DB) -> None:
    cutoff = int(time.time()) - s.episode_retention_days * 24 * 3600
    for ep in db.episodes_older_than(cutoff):
        for key in ("ogg_path", "mp3_path"):
            if ep[key]:
                try:
                    p = Path(ep[key])
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
        db.hide_episode_files(ep["id"])
