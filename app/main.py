import asyncio
import hmac
import json
from urllib.parse import quote
import logging
import re
import subprocess
import threading
import time
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from concurrent.futures import ThreadPoolExecutor

from . import rate, auth, chatimport, media, pipeline, public, sync
from .config import get_settings
from .db import DB
from .evolution import Evolution
from .human import explain
from . import human, keys, sounds
from .script_writer import TONES
from .schedule import is_due, next_run, skipped_today
from .textutil import phone_digits, strip_emoji
from .webhook import parse_event
from . import waha
from .waha import Waha, WahaMedia, parse_waha

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")

S = get_settings()
db = DB(S.data_dir / "podcast.db")
evo = Evolution(S)
STATIC = Path(__file__).parent / "static"
keys.load(S.data_dir)
sync.contact_lookup = lambda pid, phone: Waha(S).saved_contact(pid, phone) if Waha(S).configured else ""
try:
    _fixed = db.reconcile_imported()
    if any(_fixed):
        log.info("importadas: %d repetidas escondidas, %d com o nome acertado", *_fixed)
except Exception:  # noqa: BLE001
    log.exception("não consegui conferir as mensagens importadas")
if db.fail_orphans():
    logging.getLogger("main").warning("Episódios interrompidos por reinício foram marcados como erro.")

VOICES = {
    "Puck": "Puck · animado", "Charon": "Charon · informativo", "Fenrir": "Fenrir · empolgado",
    "Orus": "Orus · firme", "Achird": "Achird · amigável", "Kore": "Kore · firme",
    "Zephyr": "Zephyr · brilhante", "Leda": "Leda · jovem", "Aoede": "Aoede · leve",
    "Sulafat": "Sulafat · acolhedora",
}
_wa_cache: dict[str, dict] = {}  # instância -> {"ts", "groups"}
_fails: dict[str, list[float]] = {}


def _evo(instance: str | None = None):
    """Cliente da Evolution para um número; vazio = o principal."""
    return evo.for_instance(instance or S.evolution_instance)


def _accounts() -> list[dict]:
    """Todos os números: o principal (do .env) primeiro, depois os cadastrados no painel."""
    stored = {a["instance"]: a["label"] for a in db.list_accounts()}
    main_acc = {"instance": S.evolution_instance, "label": stored.get(S.evolution_instance, "Número principal"),
                "default": True}
    return [main_acc] + [{**a, "default": False} for a in db.list_accounts()
                         if a["instance"] != S.evolution_instance]


def _of(g: dict | None) -> str:
    return (g or {}).get("account") or S.evolution_instance


def _scope(account: str | None) -> str | None:
    return _known(account) if account else None


def _label(instance: str | None) -> str:
    inst = instance or S.evolution_instance
    return next((a["label"] for a in _accounts() if a["instance"] == inst), inst)
_media_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="media")


# ---------------------------------------------------------------- agendador
RETRY_WAIT = 600  # segundos entre tentativas automáticas
AUTO_ATTEMPTS = 3
_OK = ("enviado", "poucas_mensagens", "ja_rodando", "grupo_desconhecido", "revisar")


def _run_background(jid: str, send: bool, trigger: str, force: bool, start: int = 0, picks=None, wanted=None) -> None:
    try:
        res = pipeline.run_episode(S, db, evo, jid, send, trigger, force, start, picks, wanted)
        log.info("Episódio %s: %s", jid, res)
    except Exception:  # noqa: BLE001
        log.exception("Falha no episódio de %s", jid)


def _friendly(e: Exception) -> str:
    """Erro técnico -> frase que o dono entende."""
    t = str(e).lower()
    if any(k in t for k in ("400", "500", "502", "503", "connect", "timeout", "timed out", "forbidden", "404")):
        return "o WhatsApp deste número está desconectado ou fora do ar. Abra Ajustes > WhatsApp e conecte."
    return "algo deu errado ao falar com o WhatsApp. Tente de novo em instantes."


def _alert(text: str) -> None:
    """Avisa o dono no WhatsApp (ALERT_NUMBER, ou o número do próprio bot). Tenta cada número cadastrado até
    um funcionar: se o principal estiver desconectado, o aviso sai por outro que esteja conectado."""
    for a in _accounts():
        try:
            e = _evo(a["instance"])
            to = S.alert_number or e.owner_jid()
            if not to:
                continue
            e.send_text(to, text)
            return
        except Exception:  # noqa: BLE001
            log.warning("aviso não saiu pelo número %s; tentando outro", a["instance"])
    log.warning("não consegui mandar o alerta por nenhum número: %s", text)


def _auto_job(jid: str) -> None:
    """Episódio automático: se falhar, tenta de novo (só o envio, se o áudio já existe)."""
    name = (db.get_group(jid) or {}).get("name") or jid
    try:
        res = pipeline.run_episode(S, db, evo, jid, True, "auto", False)
    except Exception as e:  # noqa: BLE001
        log.exception("Falha no episódio automático de %s", jid)
        res = {"status": "erro", "erro": str(e)}
    if res.get("status") == "revisar":
        _alert(f"🎧 OptaCast: o episódio de hoje do grupo \"{strip_emoji(name)}\" está pronto e esperando você. "
               "Abra o painel, vá em Episódios, ouça e toque em Enviar ao grupo.")
        return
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
            "Abra o painel, vá em Episódios e toque em Enviar ao grupo. Se o WhatsApp só caiu, eu envio sozinho quando ele voltar."
        )


async def _tick() -> None:
    now = datetime.now(ZoneInfo(S.tz))
    for g in db.list_groups():
        # se você está gerando um para ouvir bem nessa hora, espera terminar (sem perder o automático)
        if is_due(g, now) and not pipeline.is_running(g["jid"]):
            db.set_last_auto(g["jid"], now.strftime("%Y-%m-%d"))
            threading.Thread(target=_auto_job, args=(g["jid"],), daemon=True).start()


def _sync_all(since_hours: int = 3) -> None:
    """A cada 5 min confere no histórico da Evolution se não ficou mensagem para trás."""
    since = int(time.time()) - (since_hours * 3600)
    for g in db.list_groups():
        if g.get("enabled"):
            try:
                sync.backfill(S, db, _evo(g.get("account") or None), g, since)
            except Exception:  # noqa: BLE001
                log.exception("sincronização do grupo %s falhou", g.get("name"))


_last_restart: dict[str, float] = {}
_down_since: dict[str, float] = {}
_down_alerted: set[str] = set()


def _conn_monitor() -> None:
    """Vigia cada número do WhatsApp. Fora há 10+ min: avisa por outro número que esteja conectado; ao voltar,
    avisa quanto tempo ficou fora. Quedas curtas (que se resolvem sozinhas) não geram aviso."""
    now = time.time()
    _waha_keep_alive()
    states = {}
    for a in _accounts():
        try:
            states[a["instance"]] = (a["label"], _evo(a["instance"]).connection_state())
        except Exception:  # noqa: BLE001
            states[a["instance"]] = (a["label"], "erro")
    for inst, (label, st) in states.items():
        if st == "open":
            t0 = _down_since.pop(inst, None)
            if inst in _down_alerted:
                _down_alerted.discard(inst)
                mins = int((now - (t0 or now)) // 60)
                _alert(f"✅ O WhatsApp {label} voltou a conectar (ficou fora ~{mins} min).")
            continue
        t0 = _down_since.setdefault(inst, now)
        if now - t0 >= 600 and inst not in _down_alerted:
            _down_alerted.add(inst)
            other = next((i for i, (_, s2) in states.items() if i != inst and s2 == "open"), None)
            if other and S.alert_number:
                try:
                    _evo(other).send_text(S.alert_number, f"⚠️ O WhatsApp {label} está desconectado há {int((now - t0) // 60)} min. "
                                          "Abra o painel > Ajustes > WhatsApp.")
                except Exception:  # noqa: BLE001
                    log.exception("não consegui avisar sobre a queda")


    try:
        _deliver_pending({i for i, (_, st) in states.items() if st == "open"})
    except Exception:  # noqa: BLE001
        log.exception("não consegui enviar o episódio pendente")


PENDING_HOURS = 5


def _deliver_pending(open_instances: set[str]) -> None:
    """O automático ficou pronto mas o WhatsApp estava fora: envia sozinho quando ele volta (mesmo dia, até 5 h)."""
    now = datetime.now(ZoneInfo(S.tz))
    for g in db.list_groups():
        if not g.get("enabled") or _of(g) not in open_instances or pipeline.is_running(g["jid"]):
            continue
        eps = db.list_episodes(g["jid"], limit=20)
        e = next((x for x in eps if x["trigger"] == "auto"), None)
        if not e or e["sent"] or e["status"] != "gerado" or "enviar" not in (e["error"] or ""):
            continue
        made = datetime.fromtimestamp(e["created_at"], ZoneInfo(S.tz))
        age = time.time() - e["created_at"]
        if made.date() != now.date() or not 1800 < age < PENDING_HOURS * 3600:  # antes de 30 min o _auto_job ainda tenta
            continue
        if any(x["sent"] and x["created_at"] > e["created_at"] for x in eps) or g.get("skip_date") == now.strftime("%Y-%m-%d"):
            continue  # você já enviou outro, ou pausou hoje
        pipeline.send_episode(S, db, evo, e["id"])
        log.info("episódio pendente de %s enviado depois que o WhatsApp voltou", g.get("name"))


_waha_cache: dict = {"t": 0.0, "v": {}}
_waha_tried = 0.0
_waha_down = {"since": 0.0, "told": 0.0}


def _waha_status() -> dict:
    """Estado da conexão reserva (guardado por 15 s para o painel não ficar consultando toda hora)."""
    w = Waha(S)
    if not w.configured:
        return {"configured": False, "status": "OFF"}
    if time.time() - _waha_cache["t"] > 15:
        _waha_cache.update(t=time.time(), v={"configured": True, **w.status()})
    return _waha_cache["v"]


def _waha_keep_alive() -> None:
    """A conexão reserva já ligada parou (ex.: o servidor reiniciou): liga de novo, no máximo 1x a cada 10 min."""
    global _waha_tried
    try:
        st = _waha_status()
        if st.get("status") in ("WORKING", "OFF"):
            _waha_down["since"] = 0.0
        else:  # fora há 15 min: avisa no WhatsApp (no máximo 1x a cada 12 h)
            t = time.time()
            _waha_down["since"] = _waha_down["since"] or t
            if t - _waha_down["since"] > 900 and t - _waha_down["told"] > 12 * 3600:
                _waha_down["told"] = t
                _alert("⚠️ OptaCast: a conexão reserva do WhatsApp caiu, e é ela que garante que nenhuma mensagem se perca. "
                       "Abra o painel > Ajustes > WhatsApp e toque em Conectar.")
        if st.get("exists") and st.get("status") in ("STOPPED", "FAILED") and time.time() - _waha_tried > 600:
            _waha_tried = time.time()
            Waha(S).start()
            _waha_cache["t"] = 0
    except Exception:  # noqa: BLE001
        log.exception("não consegui religar a conexão reserva")


def _backup_healthy() -> bool:
    """A reserva está conectada E recebeu mensagem nas últimas 6 h: silêncio no grupo é silêncio mesmo."""
    return _waha_status().get("status") == "WORKING" and db.engine_compare(int(time.time()) - 6 * 3600)["waha"] > 0


def _watchdog() -> None:
    """Se um grupo movimentado fica 2 h+ mudo de dia, reinicia SÓ a instância dele (no máx. 1x a cada 3 h)."""
    now = time.time()
    if not (9 <= datetime.now(ZoneInfo(S.tz)).hour < 23) or _backup_healthy():
        return
    for g in db.list_groups():
        if not g.get("enabled"):
            continue
        inst = _of(g)
        last, n = db.last_incoming(g["jid"], S.owner_name)
        silent = bool(last and n >= 30 and now - last > 2 * 3600)
        drop, recent, base = rate.rate_drop(db.message_times(g["jid"], int(now) - 7 * 86400), S.tz, now)
        if not (silent or drop):
            continue
        if now - _last_restart.get(inst, 0) < 3 * 3600:
            continue
        _last_restart[inst] = now
        why = (f"ficou {int((now - last) // 3600)} h sem mensagens" if silent
               else f"só {recent} mensagens nas últimas 2 h (o normal é ~{base})")
        try:
            _evo(inst).restart()
            log.warning("watchdog: %s %s; reiniciei a instância %s", g.get("name"), why, inst)
            _alert(f"⚠️ OptaCast: no grupo \"{strip_emoji(g.get('name') or '')}\" {why}. O WhatsApp pode estar "
                   "perdendo mensagens. Reiniciei a conexão automaticamente. Se continuar, abra o painel > Ajustes > "
                   "WhatsApp. As mensagens perdidas podem ser recuperadas com Exportar conversa > Importar.")
        except Exception:  # noqa: BLE001
            log.exception("watchdog: não consegui reiniciar a instância %s", inst)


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
    sched.add_job(_sync_all, IntervalTrigger(minutes=5), max_instances=1, coalesce=True)
    sched.add_job(_watchdog, IntervalTrigger(minutes=10), max_instances=1, coalesce=True)
    sched.add_job(_conn_monitor, IntervalTrigger(minutes=2), max_instances=1, coalesce=True)
    sched.add_job(_nightly, CronTrigger(hour=3, minute=30))
    sched.start()
    threading.Thread(target=_sync_all, args=(26,), daemon=True).start()  # ao ligar, recupera as últimas 26 h
    log.info("Agendador ligado (fuso %s)", S.tz)
    yield
    sched.shutdown(wait=False)


app = FastAPI(lifespan=lifespan)
app.include_router(public.make_router(db, S))
app.mount("/static", StaticFiles(directory=STATIC), name="static")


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
    amap = db.enabled_map()
    if rest.startswith("waha"):  # segundo motor (WAHA): só guarda o que chegou, sem enviar nada
        got = parse_waha(payload, S.owner_name)
        _waha_last.update(t=int(time.time()), event=str(payload.get("event")), n=_waha_last.get("n", 0) + 1,
                          lido=len(got), de=str((payload.get("payload") or {}).get("from") or "")[-12:],
                          grupo_ligado=any(m.group_jid in amap for m in got))
        for m in got:
            if m.group_jid not in amap or m.from_me and not m.text:
                continue
            db.mark_seen(m.msg_id, "waha", m.group_jid, m.ts)
            acct = amap[m.group_jid] or S.evolution_instance
            db.add_message(m.msg_id, m.group_jid, sync.learn_and_resolve(db, _evo(acct), m), m.text, m.ts, "" if m.from_me else m.pid)
            if media.worth_processing(S, m):
                _media_pool.submit(media.process, S, db, WahaMedia(S, payload), m)
            waha.keep_sample(S.data_dir / "waha_samples.json", payload)
        return {"ok": True}
    inst = str(payload.get("instance") or "")
    log.info("webhook recebido: evento=%s instância=%s", payload.get("event"), inst)
    for m in parse_event(payload, S.owner_name):
        if m.group_jid not in amap:  # só guarda grupos ligados no painel
            continue
        acct = amap[m.group_jid] or S.evolution_instance
        if inst and inst != acct:  # o mesmo grupo visto por outro número: ignora (evita duplicar)
            continue
        db.mark_seen(m.msg_id, "evo", m.group_jid, m.ts)
        db.add_message(m.msg_id, m.group_jid, sync.learn_and_resolve(db, _evo(acct), m), m.text, m.ts, "" if m.from_me else m.pid)
        if media.worth_processing(S, m):
            _media_pool.submit(media.process, S, db, _evo(acct), m)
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
def status(account: str | None = None):
    scope = _scope(account)
    accounts = []
    for a in _accounts():
        try:
            st = _evo(a["instance"]).connection_state()
        except Exception as e:  # noqa: BLE001
            log.warning("estado da conexão (%s): %s", a["instance"], e)
            st = "erro"
        accounts.append({"instance": a["instance"], "label": a["label"], "state": st})
    states = {a["instance"]: a["state"] for a in accounts}
    now, now_dt = int(time.time()), datetime.now(ZoneInfo(S.tz))
    backup = _waha_status()
    healthy = _backup_healthy()
    today = now_dt.strftime("%Y-%m-%d")
    groups, problems, down = [], [], set()
    for g in db.list_groups():
        if not g["enabled"] or (scope and _of(g) != scope):
            continue
        name = strip_emoji(g["name"] or g["jid"])
        last_end = db.last_sent_window_end(g["jid"])
        since = max(last_end or 0, now - 48 * 3600) if last_end else now - 86400
        last, n = db.last_incoming(g["jid"], S.owner_name)
        nxt = next_run(g, now_dt)
        eps = db.list_episodes(g["jid"], limit=20)
        groups.append({
            "jid": g["jid"], "name": name, "time": _fmt_time(g), "account": _label(g.get("account")),
            "paused": skipped_today(g, now_dt), "paused_today": g.get("skip_date") == today,
            "next": int(nxt.timestamp()) if nxt else None, "review": bool(g.get("review")),
            "pending": db.count_messages_since(g["jid"], since), "since": since, "after_last": bool(last_end),
            "day": db.count_messages_since(g["jid"], now - 86400),
            "last_msg_min": (now - last) // 60 if last else None,
            "running": pipeline.is_running(g["jid"]), "stage": pipeline.stage(g["jid"]),
            "last_sent": next((_ep_view(e) for e in eps if e["sent"]), None),
            "waiting": next((_ep_view(e) for e in eps if e["status"] == "revisar" and not e["sent"]), None),
        })
        if states.get(_of(g)) not in ("open", None):
            down.add(_of(g))
            continue
        auto = next((e for e in eps if e["trigger"] == "auto"), None)
        if (auto and not auto["sent"] and auto["status"] in ("gerado", "erro") and auto["error"]
                and datetime.fromtimestamp(auto["created_at"], ZoneInfo(S.tz)).strftime("%Y-%m-%d") == today
                and not any(e["sent"] and e["created_at"] > auto["created_at"] for e in eps)):
            problems.append({"title": f"O episódio de hoje não foi enviado ({name})",
                             "text": explain(auto["error"]), "go": "episodes", "label": "Ver episódio"})
        if healthy:
            continue
        silent = bool(9 <= now_dt.hour < 23 and last and n >= 30 and now - last > 4 * 3600)
        drop, recent, base = rate.rate_drop(db.message_times(g["jid"], now - 7 * 86400), S.tz)
        if silent or drop:
            what = f"Nenhuma mensagem há {(now - last) // 3600} h" if silent else f"Só {recent} mensagens em 2 h (o normal é {round(base)})"
            problems.append({"title": f"Mensagens podem estar se perdendo ({name})", "text": what + ". Confira a conexão.",
                             "go": "settings/whatsapp", "label": "Ver conexão"})
    for inst in sorted(down):
        extra = ("As mensagens continuam sendo guardadas pela conexão reserva, mas nada é enviado ao grupo."
                 if healthy else "Enquanto isso, nada é guardado nem enviado.")
        problems.insert(0, {"title": f"WhatsApp desconectado ({_label(inst)})", "text": extra,
                            "go": "settings/whatsapp", "label": "Conectar"})
    if backup.get("configured") and backup.get("status") != "WORKING":
        problems.append({"title": "A conexão reserva está desligada",
                         "text": "Sem ela, mensagens podem se perder quando a principal falha.",
                         "go": "settings/whatsapp", "label": "Ligar"})
    bk = sorted((S.data_dir / "backups").glob("optacast-*.db")) if (S.data_dir / "backups").exists() else []
    return {
        "problems": problems, "accounts": accounts, "groups": groups, "min_messages": S.min_messages,
        "connection": accounts[0]["state"], "backup_connection": backup.get("status", "OFF"),
        "backup_h": int((time.time() - bk[-1].stat().st_mtime) // 3600) if bk else None,
    }


@app.get("/api/connect/state", dependencies=[Depends(require_login)])
def connect_state(instance: str | None = None):
    try:
        return {"state": _evo(_known(instance)).connection_state()}
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        return {"state": "erro"}


@app.post("/api/connect/qr", dependencies=[Depends(require_login)])
def connect_qr(instance: str | None = None):
    try:
        return _evo(_known(instance)).connect_qr()
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Não consegui falar com a Evolution: {e}")


@app.post("/api/connect/relink", dependencies=[Depends(require_login)])
def connect_relink(instance: str | None = None):
    """Refaz a conexão deste número: desconecta e já devolve um QR novo (cura a sessão que ficou 'surda')."""
    ev = _evo(_known(instance))
    try:
        ev.logout()
        qr: dict = {}
        for _ in range(6):
            time.sleep(1.5)
            qr = ev.connect_qr()
            if qr.get("base64") or qr.get("pairingCode"):
                break
        return qr
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Não consegui refazer a conexão: {e}")


def _known(instance: str | None) -> str:
    inst = instance or S.evolution_instance
    if inst not in {a["instance"] for a in _accounts()}:
        raise HTTPException(404, "Número desconhecido")
    return inst


@app.get("/api/accounts", dependencies=[Depends(require_login)])
def accounts():
    return [{"instance": a["instance"], "label": a["label"], "default": a["default"]} for a in _accounts()]


@app.post("/api/accounts", dependencies=[Depends(require_login)])
def add_account(body: dict = Body(...)):
    label = str(body.get("label") or "").strip()[:40]
    if not label:
        raise HTTPException(400, "Dê um apelido para o número (ex.: Comercial)")
    if len(_accounts()) >= 5:
        raise HTTPException(400, "Limite de 5 números")
    if label.lower() in {a["label"].lower() for a in _accounts()}:
        raise HTTPException(400, "Já existe um número com esse apelido")
    slug = re.sub(r"[^A-Za-z0-9]+", "", label)[:20] or "num"
    name = f"OptaCast-{slug}"
    taken = {a["instance"] for a in _accounts()}
    n = 2
    while name in taken:
        name, n = f"OptaCast-{slug}{n}", n + 1
    hook = f"{S.internal_url}/webhook/{quote(S.webhook_secret, safe='')}"
    try:
        res = evo.create_instance(name, hook)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"A Evolution não criou o número: {e}")
    db.add_account(name, label)
    return {"instance": name, "label": label, "default": False, **res}


@app.put("/api/accounts/{instance}", dependencies=[Depends(require_login)])
def rename_account(instance: str, body: dict = Body(...)):
    _known(instance)
    label = str(body.get("label") or "").strip()[:40]
    if not label:
        raise HTTPException(400, "Dê um apelido para o número")
    if label.lower() in {a["label"].lower() for a in _accounts() if a["instance"] != instance}:
        raise HTTPException(400, "Já existe um número com esse apelido")
    db.add_account(instance, label)
    return {"instance": instance, "label": label}


@app.delete("/api/accounts/{instance}", dependencies=[Depends(require_login)])
def remove_account(instance: str):
    if instance == S.evolution_instance:
        raise HTTPException(400, "O número principal não pode ser removido")
    _known(instance)
    if any(g["enabled"] and _of(g) == instance for g in db.list_groups()):
        raise HTTPException(400, "Desligue os grupos deste número antes de remover")
    db.remove_account(instance)  # só tira do painel; a instância na Evolution fica como está
    return {"ok": True}


# ---------------------------------------------------------------- grupos
def _wa_groups(instance: str, refresh: bool) -> list[dict]:
    c = _wa_cache.get(instance)
    if refresh or not c or time.time() - c["ts"] > 120 or not c["groups"]:
        c = _wa_cache[instance] = {"groups": _evo(instance).groups(), "ts": time.time()}
    return c["groups"]


def _view(jid: str, name: str, size, g: dict | None, account: str = "") -> dict:
    g = g or {}
    return {
        "account": account or S.evolution_instance, "account_label": _label(account),
        "jid": jid, "name": name, "size": size, "enabled": bool(g.get("enabled")),
        "time": _fmt_time(g) if g else f"{S.post_hour:02d}:{S.post_minute:02d}",
        "podcast_name": g.get("podcast_name", ""), "default_podcast": pipeline.podcast_title({**g, "name": name}),
        "host_a_name": g.get("host_a_name", ""),
        "host_a_voice": g.get("host_a_voice", ""), "host_b_name": g.get("host_b_name", ""),
        "host_b_voice": g.get("host_b_voice", ""), "intro_text": g.get("intro_text", ""),
        "running": pipeline.is_running(jid), "feed_token": g.get("feed_token", ""),
        "skip_days": [int(x) for x in str(g.get("skip_days") or "").split(",") if x.strip().isdigit()],
        "paused_today": bool(g) and skipped_today({"skip_date": g.get("skip_date", "")}, datetime.now(ZoneInfo(S.tz))),
        "tone": g.get("tone", ""), "text_summary": bool(g.get("text_summary")), "pace": g.get("pace") or "", "sfx_on": g.get("sfx_mode") == "sim", "review": bool(g.get("review")),
        "spoken_name": g.get("spoken_name", ""), "pronunciations": g.get("pronunciations", ""), "about": g.get("about") or "", "jornal": bool(g.get("jornal")),
    }


@app.get("/api/groups", dependencies=[Depends(require_login)])
def groups(refresh: bool = False, account: str | None = None):
    scope = _scope(account)
    errors = []
    saved = {g["jid"]: g for g in db.list_groups()}
    accts = _accounts()
    out, seen = [], set()
    for a in accts:
        if scope and a["instance"] != scope:
            continue
        try:
            wa = _wa_groups(a["instance"], refresh)
        except Exception as e:  # noqa: BLE001
            who = f" ({a['label']})" if len(accts) > 1 else ""
            errors.append(f"Não consegui listar os grupos{who}: " + _friendly(e))
            continue
        for w in wa:
            jid = w.get("id")
            if not jid or jid in seen:
                continue
            sv = saved.get(jid)
            if sv and (sv.get("account") or S.evolution_instance) != a["instance"]:
                continue  # grupo já ligado por outro número
            seen.add(jid)
            out.append(_view(jid, w.get("subject") or jid, w.get("size"), sv, a["instance"]))
    for jid, g in saved.items():  # grupos salvos que a Evolution não listou agora
        if jid not in seen and (not scope or _of(g) == scope):
            out.append(_view(jid, g["name"] or jid, None, g, g.get("account") or ""))
    out.sort(key=lambda x: (not x["enabled"], x["name"].lower()))
    return {"groups": out, "error": " ".join(errors) or None, **_group_meta(accts)}


def _group_meta(accts: list[dict]) -> dict:
    return {
        "voices": VOICES,
        "accounts": [{"instance": a["instance"], "label": a["label"]} for a in accts],
        "defaults": {
            "time": f"{S.post_hour:02d}:{S.post_minute:02d}", "podcast_name": S.podcast_name,
            "host_a_name": S.host_a, "host_a_voice": S.host_a_voice,
            "host_b_name": S.host_b, "host_b_voice": S.host_b_voice, "intro_text": S.intro_text,
        },
    }


@app.get("/api/groups/saved", dependencies=[Depends(require_login)])
def groups_saved(account: str | None = None):
    """Só os grupos já ligados, direto do banco (não consulta a Evolution): abre rápido no Dashboard."""
    scope = _scope(account)
    out = [_view(g["jid"], g["name"] or g["jid"], None, g, g.get("account") or "")
           for g in db.list_groups() if g["enabled"] and (not scope or _of(g) == scope)]
    out.sort(key=lambda x: x["name"].lower())
    return {"groups": out, "error": None, **_group_meta(_accounts())}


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
    if "pace" in body:
        if body["pace"] not in ("", *pipeline.PACES):
            raise HTTPException(400, "Ritmo inválido")
        out["pace"] = body["pace"]
    if "tone" in body:
        tone = str(body["tone"]).strip()
        if tone and tone not in TONES:
            raise HTTPException(400, "Tom inválido")
        out["tone"] = tone
    if "pronunciations" in body:
        v = "\n".join(ln.strip() for ln in str(body["pronunciations"]).splitlines() if ln.strip())
        if len(v) > 1500:
            raise HTTPException(400, "Lista de pronúncias muito grande")
        out["pronunciations"] = v
    if "about" in body:
        v = "\n".join(ln.strip() for ln in str(body["about"]).splitlines() if ln.strip())
        if len(v) > 2000:
            raise HTTPException(400, "Texto de quem é quem muito grande (máximo 2000 letras)")
        out["about"] = v
    if "spoken_name" in body:
        from .script_writer import strip_emoji
        v = strip_emoji(str(body["spoken_name"]).strip())
        if len(v) > 60:
            raise HTTPException(400, "Nome falado muito grande")
        out["spoken_name"] = v
    if "account" in body:
        acct = str(body["account"] or "")
        if acct and acct not in {a["instance"] for a in _accounts()}:
            raise HTTPException(400, "Número desconhecido")
        out["account"] = "" if acct == S.evolution_instance else acct
    if "text_summary" in body:
        out["text_summary"] = 1 if body["text_summary"] else 0
    if "sfx_on" in body:
        out["sfx_mode"] = "sim" if body["sfx_on"] else ""
    if "jornal" in body:
        out["jornal"] = 1 if body["jornal"] else 0
    if "review" in body:
        out["review"] = 1 if body["review"] else 0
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
        known = next((w.get("subject") for c in _wa_cache.values() for w in c["groups"] if w.get("id") == jid), "")
        name = known or ""
    g = db.save_group(jid, name or None, **fields)
    a = (g["host_a_name"] or S.host_a).lower()
    b = (g["host_b_name"] or S.host_b).lower()
    if a == b:
        raise HTTPException(400, "Os dois apresentadores precisam ter nomes diferentes")
    return _view(jid, g["name"] or jid, None, g, g.get("account") or "")


@app.post("/api/groups/{jid}/run", dependencies=[Depends(require_login)])
def run_group(jid: str, send: bool = False, since: str = "", period: str = ""):
    """period: "last" = desde o último episódio enviado; "day" = últimas 24 h; since = data e hora escolhidas."""
    # "últimas 24 h" também não volta para antes do que já foi ao ar
    start = max(int(time.time()) - 86400, db.last_sent_window_end(jid) or 0) if period == "day" else 0
    if period == "last":
        last = db.last_sent_window_end(jid)
        start = max(last, int(time.time()) - 48 * 3600) if last else 0
    if since:
        try:
            start = int(datetime.fromisoformat(since).replace(tzinfo=ZoneInfo(S.tz)).timestamp())
        except ValueError:
            raise HTTPException(400, "Data inválida em \"só mensagens a partir de\".")
        if start >= time.time():
            raise HTTPException(400, "Essa data está no futuro.")
    if not db.get_group(jid):
        raise HTTPException(404, "Ative o grupo antes de gerar")
    if pipeline.is_running(jid):
        raise HTTPException(409, "Já está gerando um episódio deste grupo")
    threading.Thread(target=_run_background, args=(jid, send, "manual", True, start), daemon=True).start()
    return {"ok": True}


@app.get("/api/groups/{jid}/count", dependencies=[Depends(require_login)])
def count_since(jid: str, since: str):
    """Quantas mensagens entram no episódio a partir dessa data (aparece antes de criar)."""
    try:
        ts = int(datetime.fromisoformat(since).replace(tzinfo=ZoneInfo(S.tz)).timestamp())
    except ValueError:
        raise HTTPException(400, "Data inválida")
    return {"count": db.count_messages_since(jid, ts)}


@app.post("/api/groups/{jid}/feed", dependencies=[Depends(require_login)])
def make_feed(jid: str):
    if not db.get_group(jid):
        raise HTTPException(404, "Ative o grupo antes")
    return {"token": db.ensure_feed_token(jid)}


MUSIC_MAX = 25 * 1024 * 1024


def _music_path() -> Path:
    return S.data_dir / "assets" / "fundo.mp3"


def _music_info(p: Path | None = None) -> dict:
    p = p or _music_path()
    if not p.exists():
        return {"custom": False}
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
            capture_output=True, text=True, timeout=20).stdout.strip()
        secs = int(float(out))
    except Exception:  # noqa: BLE001
        secs = 0
    return {"custom": True, "seconds": secs}


@app.get("/api/music", dependencies=[Depends(require_login)])
def music_info():
    return _music_info()


@app.get("/api/music/audio", dependencies=[Depends(require_login)])
def music_audio():
    if not _music_path().exists():
        raise HTTPException(404)
    return FileResponse(_music_path(), media_type="audio/mpeg")


@app.post("/api/music", dependencies=[Depends(require_login)])
async def music_upload(request: Request):
    data = await request.body()
    if not data:
        raise HTTPException(400, "Arquivo vazio")
    if len(data) > MUSIC_MAX:
        raise HTTPException(400, "Arquivo grande demais (máximo 25 MB)")
    dest = _music_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = dest.with_name("upload.tmp")
    tmp = dest.with_name("novo.mp3")
    src.write_bytes(data)
    try:
        r = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "24000",
             "-c:a", "libmp3lame", "-b:a", "128k", str(tmp)],
            capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not tmp.exists():
            raise HTTPException(400, "Não consegui ler esse arquivo. Envie um MP3, WAV, M4A ou OGG.")
        if _music_info(tmp).get("seconds", 0) < 10:
            raise HTTPException(400, "A música precisa ter pelo menos 10 segundos")
        tmp.replace(dest)  # só troca a música anterior depois de tudo validado
    finally:
        src.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    return _music_info()


@app.delete("/api/music", dependencies=[Depends(require_login)])
def music_remove():
    _music_path().unlink(missing_ok=True)
    return {"custom": False}


@app.get("/api/import/groups", dependencies=[Depends(require_login)])
def import_groups(account: str | None = None):
    scope = _scope(account)
    return [{"jid": g["jid"], "name": g["name"]} for g in db.list_groups()
            if g.get("enabled") and (not scope or (g.get("account") or S.evolution_instance) == scope)]


@app.post("/api/import", dependencies=[Depends(require_login)])
async def import_chat(request: Request, jid: str, days: float = 2.0, since: str = ""):
    g = db.get_group(jid)
    if not g:
        raise HTTPException(404, "Grupo não encontrado")
    data = await request.body()
    if not data:
        raise HTTPException(400, "Arquivo vazio")
    if len(data) > 60 * 1024 * 1024:
        raise HTTPException(400, "Arquivo grande demais")
    try:
        start = None
        if since:
            try:
                start = int(datetime.fromisoformat(since).replace(tzinfo=ZoneInfo(S.tz)).timestamp())
            except ValueError as e:
                raise HTTPException(400, "Data inválida") from e
        r = chatimport.import_into(db, jid, data, S.tz, max(0.25, min(days, 30)), since=start)
    except (ValueError, zipfile.BadZipFile) as e:
        raise HTTPException(400, str(e)) from e
    if not r["lidas"]:
        raise HTTPException(400, "Não achei mensagens nesse arquivo. Exporte a conversa SEM mídia e envie o .zip ou .txt.")
    return r


@app.get("/api/people", dependencies=[Depends(require_login)])
def people_list():
    """Quem fala no grupo mas só aparece como "Membro N"/"número final": você pode dar o nome aqui."""
    since = int(time.time()) - 72 * 3600
    nick = db.list_nicknames()
    out = []
    for g in db.list_groups():
        if not g["enabled"]:
            continue
        for pid, stored, n, ex in db.recent_people(g["jid"], since):
            auto = pipeline.clean_rows([(stored if any(c.isalnum() for c in stored) else pid, "", 0)], db, None, g["jid"])[0][0]
            tel = db.get_person("tel:" + pid) or (pid if pid.isdigit() and len(pid) <= 13 else "")
            nameless = auto.startswith(("Membro", "número final"))
            out.append({"pid": pid, "shown": auto, "nickname": nick.get(pid) or nick.get(tel, ""), "nameless": nameless,
                        "tel": ("…" + tel[-6:]) if tel else "", "count": n, "example": ex if nameless else "",
                        "group": strip_emoji(g["name"] or "")})
    seen: set[str] = set()
    out = [x for x in out if not (x["pid"] in seen or seen.add(x["pid"]))]
    return out


@app.post("/api/people", dependencies=[Depends(require_login)])
async def people_set(request: Request):
    d = await request.json()
    pid = str(d.get("pid", "")).strip()
    if not pid:
        raise HTTPException(400, "falta o identificador")
    db.set_nickname(pid, str(d.get("name", "")))
    return {"ok": True}


@app.get("/api/keys", dependencies=[Depends(require_login)])
def keys_view():
    """Nunca devolve a chave: só se existe, os 4 últimos caracteres e de onde veio."""
    out = []
    for slot in ("1", "2"):
        k, src = keys.current(S, slot)
        out.append({"slot": slot, "set": bool(k), "tail": k[-4:] if k else "", "source": src})
    return out


@app.put("/api/keys/{slot}", dependencies=[Depends(require_login)])
def keys_save(slot: str, body: dict):
    key = str(body.get("key") or "").strip()
    if slot not in ("1", "2"):
        raise HTTPException(404)
    if not keys.VALID.fullmatch(key):
        raise HTTPException(400, "Isso não parece uma chave do Gemini. Cole ela inteira, sem espaços.")
    if key == keys.current(S, "2" if slot == "1" else "1")[0]:
        raise HTTPException(400, "Essa chave já está em uso na outra posição.")
    if why := keys.check(key):
        raise HTTPException(400, why)
    keys.save(slot, key)
    return {"ok": True}


@app.delete("/api/keys/{slot}", dependencies=[Depends(require_login)])
def keys_delete(slot: str):
    if slot not in ("1", "2"):
        raise HTTPException(404)
    keys.save(slot, "")
    return {"ok": True}


@app.post("/api/tts-test", dependencies=[Depends(require_login)])
def tts_test():
    from . import voice
    return voice.check_gemini(S)


@app.get("/api/activity", dependencies=[Depends(require_login)])
def activity(account: str | None = None):
    scope = _scope(account)
    out = []
    for g in db.list_groups():
        if g["enabled"] and (not scope or _of(g) == scope):
            a = db.activity(g["jid"], 7, S.tz)
            names = pipeline.clean_rows([(r["who"], "", 0) for r in a["ranking"]], db, None, g["jid"])  # número vira nome/apelido
            merged: dict[str, int] = {}
            for r, nm in zip(a["ranking"], names):
                merged[nm[0]] = merged.get(nm[0], 0) + r["n"]  # mesma pessoa com 2 identificadores: soma
            a["ranking"] = [{"who": w, "n": n} for w, n in sorted(merged.items(), key=lambda x: -x[1])]
            out.append({"jid": g["jid"], "name": g["name"] or g["jid"], **a})
    return out


# ---------------------------------------------------------------- episódios
def _ep_view(e: dict) -> dict:
    if e["status"] == "gerando" and not pipeline.is_running(e["group_jid"]):
        e = {**e, "status": "erro", "error": "Travou ou foi interrompido. Apague e gere de novo."}
    stage_txt = pipeline.stage(e["group_jid"]) if e["status"] == "gerando" else ""
    has_audio = bool(e["mp3_path"]) and Path(e["mp3_path"]).exists()
    return {
        "id": e["id"], "group": e["group_name"] or e["group_jid"], "jid": e["group_jid"],
        "created_at": e["created_at"], "messages": e["messages"], "engine": e["engine"],
        "status": e["status"], "error": explain(e["error"], bool(e["sent"])),
        "start": e["window_start"], "end": e["window_end"], "sent": bool(e["sent"]),
        "jornal": bool(has_audio and (Path(e["mp3_path"]).parent / "jornal.jpg").exists()),
        "liked": bool(e.get("liked")), "stage": stage_txt, "trigger": e["trigger"], "audio": f"/api/episodes/{e['id']}/audio" if has_audio else None,
        "share_token": e.get("share_token", "") if has_audio else "",
    }


@app.get("/api/episodes", dependencies=[Depends(require_login)])
def episodes(group: str | None = None, account: str | None = None):
    scope = _scope(account)
    amap = {g["jid"]: _of(g) for g in db.list_groups()}
    on = {g["jid"] for g in db.list_groups() if g["enabled"]}
    return [{**_ep_view(e), "group_on": e["group_jid"] in on} for e in db.list_episodes(group)
            if not scope or amap.get(e["group_jid"], S.evolution_instance) == scope]


@app.get("/api/episodes/{ep_id}/audio", dependencies=[Depends(require_login)])
def episode_audio(ep_id: int):
    e = db.get_episode(ep_id)
    if not e or not e["mp3_path"] or not Path(e["mp3_path"]).exists():
        raise HTTPException(404)
    return FileResponse(e["mp3_path"], media_type="audio/mpeg")


@app.post("/api/episodes/{ep_id}/like", dependencies=[Depends(require_login)])
def like_episode(ep_id: int, on: bool = True):
    """Episódio curtido vira modelo de estilo para os próximos do mesmo grupo."""
    if not db.get_episode(ep_id):
        raise HTTPException(404, "Episódio não encontrado")
    db.update_episode(ep_id, liked=1 if on else 0)
    return {"ok": True, "liked": on}


@app.get("/api/episodes/{ep_id}/wave", dependencies=[Depends(require_login)])
def episode_wave(ep_id: int):
    """Desenho do áudio (120 alturas reais) e quem fala em cada parte (estimado pelo tamanho das falas)."""
    import numpy as np
    e = db.get_episode(ep_id)
    if not e or not e["mp3_path"] or not Path(e["mp3_path"]).exists():
        raise HTTPException(404)
    mp3, n = Path(e["mp3_path"]), 120
    cache = mp3.parent / f"wave_{ep_id}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp3), "-ac", "1", "-ar", "4000", "-f", "s16le", "-"],
                       capture_output=True, timeout=60)
    pcm = np.abs(np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], dtype=np.int16).astype(np.float32))
    if len(pcm) < n:
        raise HTTPException(404)
    lv = np.array([float(np.sqrt(np.mean(c * c))) for c in np.array_split(pcm, n)])
    peaks = [round(float(x), 2) for x in np.clip(lv / (np.percentile(lv, 97) or 1), 0.06, 1)]
    who = [0] * n
    f = mp3.parent / "roteiro.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        turns = d.get("turns", []) if isinstance(d, dict) else d
        names = list(dict.fromkeys(t["speaker"] for t in turns))
        total, acc_ = sum(len(t["text"]) for t in turns) or 1, 0
        for t in turns:
            a, acc_ = acc_, acc_ + len(t["text"])
            for i in range(int(a / total * n), int(acc_ / total * n)):
                who[i] = min(names.index(t["speaker"]), 1)
    except (OSError, ValueError, KeyError):
        pass
    out = {"peaks": peaks, "who": who, "seconds": round(len(pcm) / 4000)}
    cache.write_text(json.dumps(out))
    return out


@app.get("/api/episodes/{ep_id}/canto", dependencies=[Depends(require_login)])
def episode_canto(ep_id: int):
    """A cantoria crua, sem banda: serve para achar o que deu errado quando o pagode não encaixa."""
    e = db.get_episode(ep_id)
    f = Path(e["mp3_path"]).parent / "canto_voz.mp3" if e and e["mp3_path"] else None
    if not f or not f.exists():
        raise HTTPException(404, "Este episódio não tem cantoria gravada")
    return FileResponse(f, media_type="audio/mpeg")


@app.get("/api/episodes/{ep_id}/script", dependencies=[Depends(require_login)])
def episode_script(ep_id: int):
    e = db.get_episode(ep_id)
    folder = Path(e["mp3_path"]).parent if e and e["mp3_path"] else None
    f = folder / "roteiro.json" if folder else None
    if not f or not f.exists():
        raise HTTPException(404, "Roteiro não disponível para este episódio")
    data = json.loads(f.read_text(encoding="utf-8"))
    d = data if isinstance(data, dict) else {}
    return {"turns": d.get("turns", []) if d else data, "humor": d.get("humor"), "warn": explain(d.get("warn") or ""), "song": d.get("song") or {}}


def _moments(ep_id: int) -> tuple[dict, list[dict]]:
    e = db.get_episode(ep_id)
    f = Path(e["mp3_path"]).parent / "roteiro.json" if e and e["mp3_path"] else None
    if not f or not f.exists():
        raise HTTPException(404, "Episódio não encontrado")
    d = json.loads(f.read_text(encoding="utf-8"))
    return e, (d.get("moments") or []) if isinstance(d, dict) else []


@app.get("/api/episodes/{ep_id}/moments", dependencies=[Depends(require_login)])
def episode_moments(ep_id: int):
    """Tudo que o garimpo achou no dia, para o dono escolher as histórias."""
    return _moments(ep_id)[1]


@app.post("/api/episodes/{ep_id}/remake", dependencies=[Depends(require_login)])
def episode_remake(ep_id: int, body: dict):
    """Novo episódio do mesmo período, só com as histórias escolhidas (e frases que o dono lembrou). Não envia."""
    e, found = _moments(ep_id)
    idx = [i for i in body.get("picks") or [] if isinstance(i, int) and 0 <= i < len(found)][:12]
    wanted = [w.strip()[:200] for w in body.get("wanted") or [] if isinstance(w, str) and len(w.strip()) >= 6][:8]
    if not idx and not wanted:
        raise HTTPException(400, "Marque pelo menos uma história.")
    if pipeline.is_running(e["group_jid"]):
        raise HTTPException(409, "Já está gerando um episódio deste grupo")
    threading.Thread(target=_run_background, args=(e["group_jid"], False, "manual", True, e["window_start"], [found[i] for i in idx], wanted),
                     daemon=True).start()
    return {"ok": True}


def _page_file(ep_id: int) -> tuple[dict, Path]:
    e, _m = _moments(ep_id)
    return e, Path(e["mp3_path"]).parent / "jornal.jpg"


@app.get("/api/episodes/{ep_id}/jornal", dependencies=[Depends(require_login)])
def episode_page(ep_id: int):
    f = _page_file(ep_id)[1]
    if not f.exists():
        raise HTTPException(404, "Este episódio ainda não tem jornal")
    return FileResponse(f, media_type="image/jpeg", filename=f"jornal-{ep_id}.jpg", content_disposition_type="inline",
                        headers={"Cache-Control": "no-store"})


@app.post("/api/episodes/{ep_id}/jornal", dependencies=[Depends(require_login)])
def episode_page_make(ep_id: int):
    """Cria (ou refaz) o jornal de um episódio pronto. Não mexe no áudio e não envia."""
    e, f = _page_file(ep_id)
    g = db.get_group(e["group_jid"])
    if not g:
        raise HTTPException(404, "Este grupo não está mais ligado")
    err = pipeline.make_jornal(pipeline.effective_settings(S, g), g, f.parent, pipeline._renamed(db, g["jid"], e["window_start"]))
    if err:
        raise HTTPException(502, "Não consegui criar o jornal agora. " + human.explain(err))
    return {"ok": True}


@app.post("/api/episodes/{ep_id}/revoice", dependencies=[Depends(require_login)])
def episode_revoice(ep_id: int, body: dict):
    """Regrava o roteiro editado no painel como um episódio novo. Só gasta voz. Não envia."""
    from .script_writer import _sfx_name, polish, Script, Turn
    e, _found = _moments(ep_id)
    turns = Script()
    for t in (body.get("turns") or [])[:60]:
        text, who = str(t.get("text") or "").strip()[:700], str(t.get("speaker") or "").strip()[:30]
        if text and who:
            turns.append(Turn(who, str(t.get("style") or "rindo")[:60], text, bool(t.get("transition")), _sfx_name(t.get("sfx"))))
    if len(turns) < 2 or len({t.speaker for t in turns}) > 2:
        raise HTTPException(400, "O roteiro precisa ter pelo menos duas falas e no máximo dois apresentadores.")
    if sum(len(t.text) for t in turns) > 6000:
        raise HTTPException(400, "Roteiro grande demais. O máximo é perto de 5 minutos.")
    if pipeline.is_running(e["group_jid"]):
        raise HTTPException(409, "Já está gerando um episódio deste grupo")
    clean = [t.__dict__ for t in polish(turns)]
    threading.Thread(target=lambda: log.info("Regravação: %s", pipeline.revoice(S, db, ep_id, clean)), daemon=True).start()
    return {"ok": True}


@app.post("/api/episodes/{ep_id}/send", dependencies=[Depends(require_login)])
def episode_send(ep_id: int):
    """Aprovar e enviar um episódio que ficou esperando (ou que só foi gerado)."""
    e = db.get_episode(ep_id)
    if not e:
        raise HTTPException(404)
    if e["sent"]:
        raise HTTPException(400, "Este episódio já foi enviado")
    if e["status"] == "gerando":
        raise HTTPException(400, "Ainda está sendo gerado")
    try:
        pipeline.send_episode(S, db, evo, ep_id)
    except Exception as ex:  # noqa: BLE001
        log.exception("Falha ao enviar episódio aprovado")
        db.update_episode(ep_id, error=f"Falha ao enviar: {_friendly(ex)[:250]}")
        raise HTTPException(400, f"Não consegui enviar: {_friendly(ex)}")
    return {"ok": True}


def _sfx_path(name: str) -> Path:
    if name not in {x["name"] for x in sounds.library(S.data_dir)}:
        raise HTTPException(404)
    return sounds.path(S.data_dir, name)


# ---------------------------------------------------------------- segundo motor (WAHA)
_waha_last: dict = {}

@app.get("/api/waha", dependencies=[Depends(require_login)])
def waha_state():
    w = Waha(S)
    if not w.configured:
        return {"configured": False}
    day = int(datetime.now(ZoneInfo(S.tz)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    return {"configured": True, **w.status(), "ultimo_aviso": _waha_last, "hoje": db.engine_compare(day), "ultimas_24h": db.engine_compare(int(time.time()) - 86400)}


@app.post("/api/waha/start", dependencies=[Depends(require_login)])
def waha_start():
    w = Waha(S)
    if not w.configured:
        raise HTTPException(400, "Falta WAHA_API_KEY no .env (e subir o container do WAHA).")
    try:
        return w.start()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Não consegui ligar o WAHA: {_friendly(e)}")


@app.get("/api/waha/qr", dependencies=[Depends(require_login)])
def waha_qr():
    try:
        return {"base64": Waha(S).qr()}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Sem QR agora: {_friendly(e)}")


@app.post("/api/waha/logout", dependencies=[Depends(require_login)])
def waha_logout():
    try:
        Waha(S).logout()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, _friendly(e))
    return {"ok": True}


@app.get("/api/waha/samples", dependencies=[Depends(require_login)])
def waha_samples():
    f = S.data_dir / "waha_samples.json"
    return json.loads(f.read_text()) if f.exists() else []


@app.get("/api/sfx", dependencies=[Depends(require_login)])
def sfx_list():
    return sounds.library(S.data_dir)


@app.post("/api/sfx", dependencies=[Depends(require_login)])
def sfx_new(body: dict):
    """Cria um som novo (nome e quando toca). O arquivo vai em seguida, em /api/sfx/{nome}."""
    label, when = " ".join(str(body.get("label") or "").split())[:40], " ".join(str(body.get("when") or "").split())[:140]
    if not label or not when:
        raise HTTPException(400, "Escreva o nome do som e quando ele deve tocar.")
    mine = sounds.customs(S.data_dir)
    if len(mine) >= sounds.MAX_CUSTOM:
        raise HTTPException(400, f"Já são {sounds.MAX_CUSTOM} sons. Remova um para colocar outro.")
    name = sounds.slug(label, mine)
    sounds.save_customs(S.data_dir, {**mine, name: {"label": label, "when": when}})
    return {"name": name}


@app.get("/api/sfx/{name}/audio", dependencies=[Depends(require_login)])
def sfx_audio(name: str):
    p = _sfx_path(name)
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="audio/mpeg")


@app.post("/api/sfx/{name}", dependencies=[Depends(require_login)])
async def sfx_upload(name: str, request: Request):
    dest = _sfx_path(name)
    data = await request.body()
    if not data:
        raise HTTPException(400, "Arquivo vazio")
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "Arquivo grande demais (máximo 5 MB)")
    dest.parent.mkdir(parents=True, exist_ok=True)
    src, tmp = dest.with_name(f"up_{name}.tmp"), dest.with_name(f"new_{name}.mp3")
    src.write_bytes(data)
    try:
        r = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-t", "45" if sounds.is_base(name) else "20" if sounds.is_pagode(name) else "8", "-ac", "1", "-ar", "24000",
             "-c:a", "libmp3lame", "-b:a", "96k", str(tmp)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not tmp.exists():
            raise HTTPException(400, "Não consegui ler esse arquivo. Envie um MP3, WAV, M4A ou OGG.")
        tmp.replace(dest)
    finally:
        src.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    return {"ok": True}


@app.delete("/api/sfx/{name}", dependencies=[Depends(require_login)])
def sfx_remove(name: str):
    _sfx_path(name).unlink(missing_ok=True)
    mine = sounds.customs(S.data_dir)
    if mine.pop(name, None) is not None:  # som criado por você: sai da lista também
        sounds.save_customs(S.data_dir, mine)
    return {"ok": True}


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
    """A versão no endereço do CSS/JS muda a cada atualização: o navegador nunca fica com a tela velha."""
    v = str(int(max((STATIC / f).stat().st_mtime for f in ("index.html", "app.css", "app.js"))))
    return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8").replace("{{v}}", v),
                        headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


@app.exception_handler(HTTPException)
async def http_error(_, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
