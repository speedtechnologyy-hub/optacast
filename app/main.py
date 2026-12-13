import asyncio
import hmac
import logging
from collections import Counter
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, HTTPException, Request

from . import pipeline
from .config import get_settings
from .db import DB
from .evolution import Evolution
from .webhook import parse_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")

S = get_settings()
db = DB(S.data_dir / "podcast.db")
evo = Evolution(S)
_seen_groups: Counter = Counter()
_group_jid: str | None = S.group_jid or None


def _check(secret: str) -> None:
    if not S.webhook_secret or not hmac.compare_digest(secret, S.webhook_secret):
        raise HTTPException(404)


async def _daily_job() -> None:
    try:
        res = await asyncio.to_thread(pipeline.run_episode, S, db, evo)
        log.info("Episódio diário: %s", res)
    except Exception:  # noqa: BLE001
        log.exception("Falha ao gerar o episódio diário")


@asynccontextmanager
async def lifespan(app: FastAPI):
    sched = AsyncIOScheduler(timezone=S.tz)
    sched.add_job(_daily_job, CronTrigger(hour=S.post_hour, minute=S.post_minute, timezone=S.tz))
    sched.start()
    log.info("Agendado para %02d:%02d (%s)", S.post_hour, S.post_minute, S.tz)
    yield
    sched.shutdown(wait=False)


app = FastAPI(lifespan=lifespan)


@app.get("/")
def health():
    return {"ok": True}


@app.post("/webhook/{secret}")
@app.post("/webhook/{secret}/{rest:path}")
async def webhook(secret: str, request: Request, rest: str = ""):
    _check(secret)
    global _group_jid
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        return {"ok": False}
    if _group_jid is None and S.group_name:
        _group_jid = await asyncio.to_thread(pipeline.resolve_group, S, evo)
    for m in parse_event(payload, S.owner_name):
        if _group_jid is None:
            _seen_groups[m.group_jid] += 1
            if _seen_groups[m.group_jid] in (1, 10, 50):
                log.info(
                    "Grupo visto: %s (%d msgs). Coloque em GROUP_JID para ativar.",
                    m.group_jid,
                    _seen_groups[m.group_jid],
                )
            continue
        if m.group_jid == _group_jid:  # só guarda o grupo configurado
            db.add_message(m.msg_id, m.group_jid, m.sender, m.text, m.ts)
    return {"ok": True}


@app.get("/groups/{secret}")
def groups(secret: str):
    """Lista os grupos da instância, para você copiar o GROUP_JID."""
    _check(secret)
    return [{"nome": g.get("subject"), "jid": g.get("id")} for g in evo.groups()]


@app.post("/run/{secret}")
async def run_now(secret: str, dry: bool = True, force: bool = True):
    """Teste manual. Por padrão só gera o áudio (dry=true) e NÃO manda no grupo."""
    _check(secret)
    return await asyncio.to_thread(pipeline.run_episode, S, db, evo, dry, force)
