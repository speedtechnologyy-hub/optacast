import asyncio
import hmac
import logging
import re
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from concurrent.futures import ThreadPoolExecutor

from . import auth, media, pipeline, public
from .config import get_settings
from .db import DB
from .evolution import Evolution
from .script_writer import TONES
from .schedule import is_due, skipped_today
from .webhook import parse_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")

S = get_settings()
db = DB(S.data_dir / "podcast.db")
evo = Evolution(S)
STATIC = Path(__file__).parent / "static"

VOICES = {
    "Puck": "Puck · animado", "Charon": "Charon · informativo", "Fenrir": "Fenrir · empolgado",
    "Orus": "Orus · firme", "Achird": "Achird · amigável", "Kore": "Kore · firme",
    "Zephyr": "Zephyr · brilhante", "Leda": "Leda · jovem", "Aoede": "Aoede · leve",
    "Sulafat": "Sulafat · acolhedora",
}
_wa_cache: dict = {"ts": 0.0, "groups": []}
_fails: dict[str, list[float]] = {}
_media_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="media")


# ---------------------------------------------------------------- agendador
RETRY_WAIT = 600  # segundos entre tentativas automáticas
AUTO_ATTEMPTS = 3
_OK = ("enviado", "poucas_mensagens", "ja_rodando", "grupo_desconhecido")


def _run_background(jid: str, send: bool, trigger: str, force: bool) -> None:
    try:
        res = pipeline.run_episode(S, db, evo, jid, send, trigger, force)
        log.info("Episódio %s: %s", jid, res)
    except Exception:  # noqa: BLE001
        log.exception("Falha no episódio de %s", jid)


def _alert(text: str) -> None:
    """Avisa o dono no próprio WhatsApp (ALERT_NUMBER, ou o número do bot)."""
    try:
        to = S.alert_number or evo.owner_jid()
        if not to:
            log.warning("sem destino para o alerta: %s", text)
            return
        evo.send_text(to, text)
    except Exception:  # noqa: BLE001
        log.exception("não consegui mandar o alerta")


def _auto_job(jid: str) -> None:
    """Episódio automático: se falhar, tenta de novo (só o envio, se o áudio já existe)."""
    name = (db.get_group(jid) or {}).get("name") or jid
    try:
        res = pipeline.run_episode(S, db, evo, jid, True, "auto", False)
    except Exception as e:  # noqa: BLE001
        log.exception("Falha no episódio automático de %s", jid)
        res = {"status": "erro", "erro": str(e)}
    for _attempt in range(2, AUTO_ATTEMPTS + 1):
        if res.get("status") in _OK:
            return
        log.warning("Episódio de %s falhou (%s); nova tentativa em %ds", name, res, RETRY_WAIT)
        time.sleep(RETRY_WAIT)
        try:
            if res.get("status") == "erro_envio" and res.get("episodio"):
                pipeline.send_episode(S, db, evo, res["episodio"])
                res = {"status": "enviado", "episodio": res["episodio"]}
            else:
                res = pipeline.run_episode(S, db, evo, jid, True, "auto", False)
        except Exception as e:  # noqa: BLE001
            log.exception("Nova tentativa falhou")
            res = {**res, "erro": str(e)}
    if res.get("status") not in _OK:
        _alert(
            f"⚠️ OptaCast: não consegui postar o episódio de hoje do grupo \"{name}\" depois de "
            f"{AUTO_ATTEMPTS} tentativas.\nMotivo: {str(res.get('erro', 'desconhecido'))[:200]}\n"
            "Abra o painel, vá em Histórico e gere de novo."
        )


async def _tick() -> None:
    now = datetime.now(ZoneInfo(S.tz))
    for g in db.list_groups():
        if is_due(g, now):
            db.set_last_auto(g["jid"], now.strftime("%Y-%m-%d"))
            threading.Thread(target=_auto_job, args=(g["jid"],), daemon=True).start()


def _nightly() -> None:
    pipeline.cleanup_old_episodes(S, db)
    try:
        db.backup(S.data_dir / "backups")
    except Exception:  # noqa: BLE001
        log.exception("backup do banco falhou")


@asynccontextmanager
async def lifespan(app: FastAPI):
    sched = AsyncIOScheduler(timezone=S.tz)
    sched.add_job(_tick, IntervalTrigger(minutes=1))
    sched.add_job(_nightly, CronTrigger(hour=3, minute=30))
    sched.start()
    log.info("Agendador ligado (fuso %s)", S.tz)
    yield
    sched.shutdown(wait=False)


app = FastAPI(lifespan=lifespan)
app.include_router(public.make_router(db, S))


# ---------------------------------------------------------------- webhook
def _check_secret(secret: str) -> None:
    if not S.webhook_secret or not hmac.compare_digest(secret, S.webhook_secret):
        raise HTTPException(404)


@app.post("/webhook/{secret}")
@app.post("/webhook/{secret}/{rest:path}")
async def webhook(secret: str, request: Request, rest: str = ""):
    _check_secret(secret)
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        return {"ok": False}
    enabled = db.enabled_jids()
    for m in parse_event(payload, S.owner_name):
        if m.group_jid in enabled:  # só guarda grupos ligados no painel
            db.add_message(m.msg_id, m.group_jid, m.sender, m.text, m.ts)
            if media.worth_processing(S, m):
                _media_pool.submit(media.process, S, db, evo, m)
    return {"ok": True}


@app.get("/health")
def health():
    return {"ok": True}


# ---------------------------------------------------------------- login
def require_login(request: Request) -> None:
    if not auth.check_token(request.cookies.get(auth.COOKIE), S.panel_password, S.webhook_secret):
        raise HTTPException(401, "Faça login")


@app.post("/api/login")
def login(request: Request, response: Response, body: dict = Body(...)):
    if not S.panel_password:
        raise HTTPException(503, "Defina PANEL_PASSWORD no .env para usar o painel.")
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip = fwd or (request.client.host if request.client else "?")
    recent = [t for t in _fails.get(ip, []) if time.time() - t < 600]
    if len(recent) >= 5:
        raise HTTPException(429, "Muitas tentativas. Espere alguns minutos.")
    if not hmac.compare_digest(str(body.get("password", "")), S.panel_password):
        _fails[ip] = recent + [time.time()]
        raise HTTPException(401, "Senha incorreta")
    response.set_cookie(
        auth.COOKIE, auth.make_token(S.panel_password, S.webhook_secret),
        max_age=auth.TTL, httponly=True, samesite="lax",
    )
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/me", dependencies=[Depends(require_login)])
def me():
    return {"ok": True, "tz": S.tz}


# ---------------------------------------------------------------- status / WhatsApp
def _fmt_time(g: dict) -> str:
    return f"{g['post_hour']:02d}:{g['post_minute']:02d}"


@app.get("/api/status", dependencies=[Depends(require_login)])
def status():
    try:
        state = evo.connection_state()
    except Exception as e:  # noqa: BLE001
        log.warning("estado da conexão: %s", e)
        state = "erro"
    groups = []
    for g in db.list_groups():
        if not g["enabled"]:
            continue
        since = db.last_sent_window_end(g["jid"]) or int(time.time()) - 24 * 3600
        groups.append({
            "jid": g["jid"], "name": g["name"] or g["jid"], "time": _fmt_time(g),
            "paused": skipped_today(g, datetime.now(ZoneInfo(S.tz))),
            "pending": db.count_messages_since(g["jid"], since),
            "running": pipeline.is_running(g["jid"]),
        })
    eps = db.list_episodes(limit=500)
    return {
        "connection": state, "groups": groups, "min_messages": S.min_messages,
        "episodes_total": len(eps), "episodes_sent": sum(1 for e in eps if e["sent"]),
        "last_episode": eps[0]["created_at"] if eps else None,
    }


@app.get("/api/connect/state", dependencies=[Depends(require_login)])
def connect_state():
    try:
        return {"state": evo.connection_state()}
    except Exception:  # noqa: BLE001
        return {"state": "erro"}


@app.post("/api/connect/qr", dependencies=[Depends(require_login)])
def connect_qr():
    try:
        return evo.connect_qr()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Não consegui falar com a Evolution: {e}")


# ---------------------------------------------------------------- grupos
def _wa_groups(refresh: bool) -> list[dict]:
    if refresh or time.time() - _wa_cache["ts"] > 120 or not _wa_cache["groups"]:
        _wa_cache["groups"] = evo.groups()
        _wa_cache["ts"] = time.time()
    return _wa_cache["groups"]


def _view(jid: str, name: str, size, g: dict | None) -> dict:
    g = g or {}
    return {
        "jid": jid, "name": name, "size": size, "enabled": bool(g.get("enabled")),
        "time": _fmt_time(g) if g else f"{S.post_hour:02d}:{S.post_minute:02d}",
        "podcast_name": g.get("podcast_name", ""), "host_a_name": g.get("host_a_name", ""),
        "host_a_voice": g.get("host_a_voice", ""), "host_b_name": g.get("host_b_name", ""),
        "host_b_voice": g.get("host_b_voice", ""), "intro_text": g.get("intro_text", ""),
        "running": pipeline.is_running(jid), "feed_token": g.get("feed_token", ""),
        "skip_days": [int(x) for x in str(g.get("skip_days") or "").split(",") if x.strip().isdigit()],
        "paused_today": bool(g) and skipped_today({"skip_date": g.get("skip_date", "")}, datetime.now(ZoneInfo(S.tz))),
        "tone": g.get("tone", ""), "text_summary": bool(g.get("text_summary")),
    }


@app.get("/api/groups", dependencies=[Depends(require_login)])
def groups(refresh: bool = False):
    error = None
    try:
        wa = _wa_groups(refresh)
    except Exception as e:  # noqa: BLE001
        wa, error = [], f"Não consegui listar os grupos: {e}"
    saved = {g["jid"]: g for g in db.list_groups()}
    out, seen = [], set()
    for w in wa:
        jid = w.get("id")
        if not jid:
            continue
        seen.add(jid)
        out.append(_view(jid, w.get("subject") or jid, w.get("size"), saved.get(jid)))
    for jid, g in saved.items():  # grupos salvos que a Evolution não listou agora
        if jid not in seen:
            out.append(_view(jid, g["name"] or jid, None, g))
    out.sort(key=lambda x: (not x["enabled"], x["name"].lower()))
    return {
        "groups": out, "error": error, "voices": VOICES,
        "defaults": {
            "time": f"{S.post_hour:02d}:{S.post_minute:02d}", "podcast_name": S.podcast_name,
            "host_a_name": S.host_a, "host_a_voice": S.host_a_voice,
            "host_b_name": S.host_b, "host_b_voice": S.host_b_voice, "intro_text": S.intro_text,
        },
    }


def _clean(body: dict) -> dict:
    out: dict = {}
    if "enabled" in body:
        out["enabled"] = 1 if body["enabled"] else 0
    if "time" in body:
        m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(body["time"]))
        if not m:
            raise HTTPException(400, "Horário inválido (use HH:MM)")
        out["post_hour"], out["post_minute"] = int(m[1]), int(m[2])
    limits = {"podcast_name": 60, "host_a_name": 30, "host_b_name": 30, "intro_text": 1500}
    for k, n in limits.items():
        if k in body:
            v = str(body[k]).strip()
            if len(v) > n:
                raise HTTPException(400, f"Texto muito grande em {k}")
            out[k] = v
    if "skip_days" in body:
        days = body["skip_days"]
        if not isinstance(days, list) or any(not isinstance(d, int) or not 0 <= d <= 6 for d in days):
            raise HTTPException(400, "Dias inválidos")
        out["skip_days"] = ",".join(str(d) for d in sorted(set(days)))
    if "tone" in body:
        tone = str(body["tone"]).strip()
        if tone and tone not in TONES:
            raise HTTPException(400, "Tom inválido")
        out["tone"] = tone
    if "text_summary" in body:
        out["text_summary"] = 1 if body["text_summary"] else 0
    if "pause_today" in body:
        out["skip_date"] = datetime.now(ZoneInfo(S.tz)).strftime("%Y-%m-%d") if body["pause_today"] else ""
    for k in ("host_a_voice", "host_b_voice"):
        if k in body:
            v = str(body[k]).strip()
            if v and v not in VOICES:
                raise HTTPException(400, "Voz inválida")
            out[k] = v
    return out


@app.put("/api/groups/{jid}", dependencies=[Depends(require_login)])
def save_group(jid: str, body: dict = Body(...)):
    fields = _clean(body)
    name = str(body.get("name") or "")[:120]
    if not name:
        known = next((w.get("subject") for w in _wa_cache["groups"] if w.get("id") == jid), "")
        name = known or ""
    g = db.save_group(jid, name or None, **fields)
    a = (g["host_a_name"] or S.host_a).lower()
    b = (g["host_b_name"] or S.host_b).lower()
    if a == b:
        raise HTTPException(400, "Os dois apresentadores precisam ter nomes diferentes")
    return _view(jid, g["name"] or jid, None, g)


@app.post("/api/groups/{jid}/run", dependencies=[Depends(require_login)])
def run_group(jid: str, send: bool = False):
    if not db.get_group(jid):
        raise HTTPException(404, "Ative o grupo antes de gerar")
    if pipeline.is_running(jid):
        raise HTTPException(409, "Já está gerando um episódio deste grupo")
    threading.Thread(target=_run_background, args=(jid, send, "manual", True), daemon=True).start()
    return {"ok": True}


@app.post("/api/groups/{jid}/feed", dependencies=[Depends(require_login)])
def make_feed(jid: str):
    if not db.get_group(jid):
        raise HTTPException(404, "Ative o grupo antes")
    return {"token": db.ensure_feed_token(jid)}


@app.get("/api/activity", dependencies=[Depends(require_login)])
def activity():
    out = []
    for g in db.list_groups():
        if g["enabled"]:
            out.append({"jid": g["jid"], "name": g["name"] or g["jid"], **db.activity(g["jid"], 7, S.tz)})
    return out


# ---------------------------------------------------------------- episódios
def _ep_view(e: dict) -> dict:
    has_audio = bool(e["mp3_path"]) and Path(e["mp3_path"]).exists()
    return {
        "id": e["id"], "group": e["group_name"] or e["group_jid"], "jid": e["group_jid"],
        "created_at": e["created_at"], "messages": e["messages"], "engine": e["engine"],
        "status": e["status"], "error": e["error"], "sent": bool(e["sent"]),
        "trigger": e["trigger"], "audio": f"/api/episodes/{e['id']}/audio" if has_audio else None,
        "share_token": e.get("share_token", "") if has_audio else "",
    }


@app.get("/api/episodes", dependencies=[Depends(require_login)])
def episodes(group: str | None = None):
    return [_ep_view(e) for e in db.list_episodes(group)]


@app.get("/api/episodes/{ep_id}/audio", dependencies=[Depends(require_login)])
def episode_audio(ep_id: int):
    e = db.get_episode(ep_id)
    if not e or not e["mp3_path"] or not Path(e["mp3_path"]).exists():
        raise HTTPException(404)
    return FileResponse(e["mp3_path"], media_type="audio/mpeg")


@app.delete("/api/episodes/{ep_id}", dependencies=[Depends(require_login)])
def delete_episode(ep_id: int):
    e = db.get_episode(ep_id)
    if not e:
        raise HTTPException(404)
    if e["sent"]:
        raise HTTPException(400, "Episódios já enviados ficam no histórico")
    for k in ("ogg_path", "mp3_path"):
        if e[k]:
            Path(e[k]).unlink(missing_ok=True)
    db.delete_episode(ep_id)
    return {"ok": True}


# ---------------------------------------------------------------- tela
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


@app.exception_handler(HTTPException)
async def http_error(_, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
