import json
import logging
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import audio, script_writer, voice
from .config import Settings
from .db import DB
from .evolution import Evolution

log = logging.getLogger("pipeline")
MAX_TRANSCRIPT = 60_000


def resolve_group(s: Settings, evo: Evolution) -> str | None:
    if s.group_jid:
        return s.group_jid
    if s.group_name:
        return evo.find_group_jid(s.group_name)
    return None


def format_transcript(rows: list[tuple[str, str, int]], tz: str) -> str:
    zone = ZoneInfo(tz)
    lines = [
        f"[{datetime.fromtimestamp(ts, zone):%H:%M}] {sender}: {text}" for sender, text, ts in rows
    ]
    text = "\n".join(lines)
    return text[-MAX_TRANSCRIPT:]


def run_episode(s: Settings, db: DB, evo: Evolution, dry: bool = False, force: bool = False) -> dict:
    jid = resolve_group(s, evo)
    if not jid:
        return {"status": "sem_grupo"}

    end = int(time.time())
    start = db.last_window_end(jid) or end - 24 * 3600
    rows = db.messages_between(jid, start, end)
    if len(rows) < s.min_messages and not force:
        log.info("Só %d mensagens; não vou gerar episódio hoje.", len(rows))
        return {"status": "poucas_mensagens", "mensagens": len(rows)}

    transcript = format_transcript(rows, s.tz)
    turns = script_writer.write_script(transcript, s)

    day = datetime.now(ZoneInfo(s.tz)).strftime("%Y-%m-%d")
    out_dir = s.data_dir / "episodes" / day
    work = out_dir / "work"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "roteiro.json").write_text(
        json.dumps([t.__dict__ for t in turns], ensure_ascii=False, indent=2), encoding="utf-8"
    )

    wavs, engine = voice.synthesize(turns, s, work)
    ogg, mp3 = audio.build_episode(wavs, work, s.assets_dir, out_dir / "episodio")

    result = {
        "status": "gerado",
        "mensagens": len(rows),
        "voz": engine,
        "arquivo": str(ogg),
    }
    if dry:
        return result

    text_id = evo.send_text(jid, s.intro_text.format(podcast=s.podcast_name))
    audio_id = evo.send_audio(jid, ogg, mp3)
    for mid in (text_id, audio_id):
        if mid:
            db.ignore_message(mid, jid)
    db.add_episode(jid, start, end)
    db.purge_older_than(end - s.retention_days * 24 * 3600)
    result["status"] = "enviado"
    return result
