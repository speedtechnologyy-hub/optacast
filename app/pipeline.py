import dataclasses
import json
import logging
import re
import shutil
import tempfile
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import audio, canto, reais, script_writer, sync, voice, sounds, jornal
from .config import DEFAULT_INTRO, Settings
from .db import DB
from .script_writer import expand_units
from .textutil import clean_sender, strip_emoji, for_script, phone_digits, spoken_names
from .evolution import Evolution

log = logging.getLogger("pipeline")
MAX_TRANSCRIPT = 400_000
_running: dict[str, float] = {}  # jid -> quando começou
_stage: dict[str, str] = {}  # jid -> etapa atual (aparece no painel)
_owner: dict[str, object] = {}  # jid -> quem está gerando agora (uma geração antiga não apaga a marca da nova)
_running_lock = threading.Lock()
STALE_AFTER = 900  # segundos: depois disso uma geração é considerada travada e libera nova tentativa


def is_running(jid: str) -> bool:
    t = _running.get(jid)
    return t is not None and time.time() - t < STALE_AFTER


def stage(jid: str) -> str:
    return _stage.get(jid, "")


def _set_stage(jid: str, text: str) -> None:
    _stage[jid] = text
    if jid in _running:  # mudou de etapa: está vivo, recomeça a contagem de "travou"
        _running[jid] = time.time()
    log.info("[%s] etapa: %s", jid, text)


def podcast_title(g: dict) -> str:
    """Nome do podcast DESTE grupo: o que você definiu, senão "Podcast <nome do grupo>". Nunca o de outro grupo."""
    custom = (g.get("podcast_name") or "").strip()
    if custom:
        return custom
    base = strip_emoji(g.get("spoken_name") or g.get("name") or "").strip()
    return f"Podcast {base}" if base else "Podcast do Grupo"


PACES = {"medio": 1.07, "rapido": 1.15}  # sem escolha = velocidade natural da voz


def effective_settings(s: Settings, g: dict) -> Settings:
    """Configurações DESTE grupo. Nome do podcast, abertura e pronúncias nunca são herdados do .env nem de
    outro grupo: cada grupo é um podcast independente."""
    over = {"podcast_name": podcast_title(g), "intro_text": DEFAULT_INTRO, "pronunciations": ""}
    for field, key in (
        ("podcast_name", "podcast_name"), ("host_a", "host_a_name"), ("host_a_voice", "host_a_voice"),
        ("host_b", "host_b_name"), ("host_b_voice", "host_b_voice"), ("intro_text", "intro_text"),
    ):
        if g.get(key):
            over[field] = g[key]
    if g.get("pace") in PACES:
        over["voice_speed"] = PACES[g["pace"]]
    over["tone"] = g.get("tone") or s.tone
    over["pronunciations"] = g.get("pronunciations") or ""
    over["text_summary"] = bool(g.get("text_summary"))
    return dataclasses.replace(s, **over)


def _is_audio(text: str) -> bool:
    return text.startswith("[áudio]") or text.startswith("[mandou um áudio]")


def compute_stats(rows, top: int = 3, tz: str = "America/Sao_Paulo") -> dict:
    """Números do dia calculados em código (a IA só narra): total, ranking e prêmios extras."""
    zone = ZoneInfo(tz)
    total = Counter(who for who, _t, _ts in rows)
    awards: list[tuple[str, str, str]] = []

    audios = Counter(who for who, text, _ts in rows if _is_audio(text))
    if audios:
        who, n = audios.most_common(1)[0]
        if n >= 2:
            awards.append(("Rei dos Áudios", who, f"{n} áudios"))

    night = Counter(
        who for who, _t, ts in rows if datetime.fromtimestamp(ts, zone).hour < 6
    )
    if night:
        who, n = night.most_common(1)[0]
        if n >= 3:
            awards.append(("Coruja", who, f"{n} mensagens de madrugada"))

    return {"total": len(rows), "ranking": total.most_common(top), "awards": awards}


def clean_rows(rows, db=None, evo=None, jid=""):
    """Mensagens antigas guardadas com apelido sujo (emoji, "Felipe -") ficam limpas no roteiro.
    Ordem do nome: cadastrado no painel, perfil da pessoa, contato salvo, etiqueta do grupo, 4 últimos dígitos.
    Quem só tem número (sem nome de perfil) vira o nome conhecido ou "Membro N": o número nunca é lido."""
    out, anon = [], {}
    for who, text, ts in rows:
        name = clean_sender(who) or who
        if not any(ch.isalnum() for ch in name):  # sem nome legível ("-", "~"): usa o apelido que você deu, se houver
            known = db.get_person(who) if db is not None else ""
            out.append((known or anon.setdefault(who, f"Membro {len(anon) + 1}"), text, ts))
            continue
        if sync.is_id(name):
            name = phone_digits(name)  # "55 93 8420-3648" e "559384203648" são a mesma pessoa
            known = db.get_person(name) if db is not None else ""
            if not known and db is not None:  # nome guardado pelo telefone (ou pelo identificador) dessa pessoa
                known = db.name_by_phone(db.get_person("tel:" + name) or name)
            if not known and evo is not None and db is not None:
                try:
                    known = clean_sender(evo.contact_name(name, db.get_person("tel:" + name)))  # só emoji não é nome
                except Exception:  # noqa: BLE001
                    known = ""
                if known:
                    db.set_person(name, known)
            if not known and db is not None:
                tel = db.get_person("tel:" + name) or (name if len(name) <= 13 else "")
                known = (sync.saved_contact(db, name, tel) if evo is not None else db.get_person("contact:" + name))
                known = known or (db.get_person(f"tag:{jid}:{name}") if jid else "")
            known = clean_sender(known)  # igual ao nome ao vivo: soma na mesma pessoa
            if not known and db is not None:
                tel = db.get_person("tel:" + name) or (name if len(name) <= 13 else "")  # LID tem 14+ dígitos
                if tel:
                    known = f"número final {tel[-4:]}"
            name = known or anon.setdefault(name, f"Membro {len(anon) + 1}")
        out.append((name, text, ts))
    return out


def format_transcript(rows, tz: str) -> str:
    zone = ZoneInfo(tz)
    lines = [f"[{datetime.fromtimestamp(ts, zone):%H:%M}] {who}: {for_script(expand_units(text, spell=False))}"
             for who, text, ts in rows]
    return "\n".join(lines)[-MAX_TRANSCRIPT:]


def run_episode(s: Settings, db: DB, evo: Evolution, jid: str, send: bool,
                trigger: str = "manual", force: bool = False, start: int = 0,
                picks: list[dict] | None = None, wanted: list[str] | None = None) -> dict:
    g = db.get_group(jid)
    if not g:
        return {"status": "grupo_desconhecido"}
    with _running_lock:
        if is_running(jid):
            return {"status": "ja_rodando"}
        if jid in _running:
            log.warning("[%s] geração anterior travou há mais de %ds; liberando nova tentativa", jid, STALE_AFTER)
        _running[jid] = time.time()
        me = _owner[jid] = object()
    try:
        return _run(s, db, evo.for_instance(g.get("account")), g, send, trigger, force, start, picks, wanted)
    finally:
        with _running_lock:
            if _owner.get(jid) is me:
                _running.pop(jid, None)
                _stage.pop(jid, None)


def _short(rows, db):
    """No podcast, só o primeiro nome (o que foi escrito no painel sai como está)."""
    names = spoken_names([r[0] for r in rows], {clean_sender(n) or n for n in db.list_nicknames().values()})
    return [(names[who], t, ts) for who, t, ts in rows]


def _renamed(db: DB, jid: str, since: int):
    """Troca, no texto, o nome antigo de quem você renomeou no painel (só deste grupo)."""
    nick, new = db.list_nicknames(), {}
    people = db.recent_people(jid, since)
    firsts = [(clean_sender(stored) or "").split(" ")[0] for _p, stored, _n, _e in people]
    for (pid, _stored, _n, _ex), old in zip(people, firsts):
        name = nick.get(pid) or nick.get(db.get_person("tel:" + pid) or "", "")
        # nome curto, número ou repetido no grupo fica de fora: trocaria palavra comum ou a pessoa errada
        if name and len(old) >= 5 and old.isalpha() and old.lower() not in name.lower() and firsts.count(old) == 1:
            new[old.lower()] = name
    if not new:
        return lambda text: text
    rx = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, new)) + r")(?!\w)", re.I)
    return lambda text: rx.sub(lambda m: new[m[0].lower()], text)


def _weekly(s: Settings, db: DB, jid: str, now: datetime, end: int, owner: str = "") -> dict | None:
    if now.weekday() != s.weekly_day:
        return None
    rows = db.messages_between(jid, end - 7 * 86400, end)
    if len(rows) < s.min_messages:
        return None
    # só faz resumão com histórico de verdade: vários dias e bem mais que o dia de hoje
    zone = ZoneInfo(s.tz)
    days = {datetime.fromtimestamp(ts, zone).date() for _, _, ts in rows}
    today = sum(1 for _, _, ts in rows if ts >= end - 86400)
    if len(days) < 3 or len(rows) < today * 1.5:
        return None
    rows = [(owner if owner and who in ("Você", "Eu") else who, t, ts) for who, t, ts in clean_rows(rows, db, None, jid)]
    st = compute_stats(_short(rows, db), top=3, tz=s.tz)
    return {"total": st["total"], "ranking": st["ranking"]}


def _past_scripts(db, jid: str, limit: int = 3, flag: str = "sent") -> list[list[dict]]:
    """Falas dos últimos episódios ENVIADOS deste grupo (do mais novo para o mais antigo)."""
    out = []
    for e in db.list_episodes(jid, limit=100):
        if len(out) >= limit:
            break
        if not e.get(flag) or not e["mp3_path"]:
            continue
        try:
            d = json.loads((Path(e["mp3_path"]).parent / "roteiro.json").read_text(encoding="utf-8"))
            out.append([t for t in (d.get("turns", []) if isinstance(d, dict) else d) if isinstance(t, dict)])
        except (OSError, ValueError):
            continue
    return out


def _brief(turns: list[dict]) -> str:
    return "\n".join(f"{t.get('speaker', '')}: {t.get('text', '')}" for t in turns)[:6000]


def _real_audios(eff, db: DB, evo, jid: str, start: int, end: int, rows, out: Path) -> list[dict]:
    """Trechos engraçados dos áudios que a galera mandou neste grupo e neste período. Falhar aqui não atrapalha o episódio."""
    try:
        ids = {ts: mid for mid, ts in db.audio_ids(jid, start, end)}
        mine = [(ids[ts], who, text.split("] ", 1)[-1], ts) for who, text, ts in rows if ts in ids and text.startswith("[áudio] ") and "(sem fala)" not in text]
        if not mine:
            return []
        _set_stage(jid, "ouvindo os áudios do grupo")
        return reais.clips(eff, evo, mine, out)
    except Exception:  # noqa: BLE001
        log.exception("áudios do grupo")
        return []


def _heard(eff, db: DB, jid: str) -> str:
    """O que este grupo comentou nas 3 horas depois de cada um dos últimos episódios enviados."""
    laugh, bad = [], []
    for e in [x for x in db.list_episodes(jid, limit=60) if x.get("sent") and x.get("mp3_path")][:3]:
        folder = Path(e["mp3_path"]).parent
        try:
            turns = json.loads((folder / "roteiro.json").read_text(encoding="utf-8")).get("turns") or []
            since = e["created_at"]
            talk = [(w, t) for w, t, _ts in db.messages_between(jid, since, since + 3 * 3600)]
            d = reais.reaction(eff, folder, turns, talk, time.time() > since + 3 * 3600)
            laugh += d["riu"]
            bad += d["nao_gostou"]
        except Exception as ex:  # noqa: BLE001
            log.warning("reação do grupo: %s", str(ex)[:120])
    return "\n".join([f"- riram: {x}" for x in laugh[:7]] + [f"- não gostaram: {x}" for x in bad[:5]])


def sfx_today(past: list[list[dict]], g: dict, data_dir: Path) -> dict[str, str]:
    """Sem som por padrão. Ligado no painel: um por episódio, sem repetir o do último."""
    if g.get("sfx_mode") != "sim":
        return {}
    return sounds.for_today(data_dir, {t.get("sfx") for t in past[0] if t.get("sfx")} if past else set())


def _record(s, db, eff, jid: str, ep_id: int, turns, moments, now, clips_from: Path | None = None) -> str:
    """Roteiro pronto -> vozes -> áudio. Guarda o roteiro na pasta do episódio e devolve qual voz foi usada."""
    safe = re.sub(r"[^0-9A-Za-z]+", "_", jid)
    out_dir = s.data_dir / "episodes" / safe / f"{now:%Y%m%d-%H%M%S}"
    work = out_dir / "work"
    out_dir.mkdir(parents=True, exist_ok=True)
    for t in turns:  # áudios reais do grupo, já cortados
        if t.sfx.startswith("audio_"):
            src = clips_from / f"{t.sfx}.wav" if clips_from else None
            if src and src.exists():
                shutil.copy(src, out_dir / src.name)
            else:
                t.sfx = ""
    (out_dir / "roteiro.json").write_text(
        json.dumps(
            {"turns": [t.__dict__ for t in turns], "memory": getattr(turns, "memory", ""),
             "summary": getattr(turns, "summary", ""), "humor": bool(getattr(turns, "punched", False)),
             "warn": getattr(turns, "warn", ""), "model": getattr(turns, "model", ""),
             "song": getattr(turns, "song", None) or {}, "moments": getattr(turns, "moments", None) or moments or [], "stats": getattr(turns, "stats", None) or {}},
            ensure_ascii=False, indent=2),
        encoding="utf-8")
    try:
        _set_stage(jid, "gravando as vozes")
        wavs, engine = voice.synthesize(turns, eff, work)
        cue = next((t.sfx for t in turns if sounds.is_pagode(t.sfx)), "")
        tune = sounds.path(s.data_dir, cue) if cue and sounds.path(s.data_dir, cue).exists() else None
        if cue and not tune:
            for t in turns:
                t.sfx = "" if t.sfx == cue else t.sfx
        band = tune if sounds.is_base(cue) else None
        sung = None
        if band and getattr(turns, "song", None) and engine == "gemini":
            _set_stage(jid, "cantando o pagode")
            sung = canto.make(turns.song, eff, band, work, work / "canto.wav")
            if (work / "canto_voz.wav").exists():  # a voz crua fica guardada, para conferir depois
                audio.to_mp3(work / "canto_voz.wav", out_dir / "canto_voz.mp3")
        _set_stage(jid, "montando o áudio")
        ogg, mp3 = audio.build_episode(
            wavs, work, [s.data_dir / "assets", s.assets_dir], out_dir / "episodio", s.bg_music, s.bg_volume, None if band else tune, band,
            {t.sfx: out_dir / f"{t.sfx}.wav" for t in turns if t.sfx.startswith("audio_")}, sung
        )
        note = f"Voz do Gemini falhou, usei a reserva. Motivo: {voice.last_error[0]}" if engine == "edge" else ""
        if band and engine == "gemini" and not sung:
            why = (canto.last_error[0] if getattr(turns, "song", None) else getattr(turns, "no_song", "")) or "sem letra"
            turns.warn = (getattr(turns, "warn", "") + f" O pagode não saiu cantado, tocou só a batida. Motivo: {why}.").strip()
            f = out_dir / "roteiro.json"
            f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "warn": turns.warn}, ensure_ascii=False, indent=2), encoding="utf-8")
        if getattr(turns, "warn", ""):
            note = (note + " " + turns.warn).strip()
        g = db.get_group(jid) or {}
        if g.get("jornal"):
            _set_stage(jid, "desenhando o jornal")
            make_jornal(eff, g, out_dir)
        db.update_episode(ep_id, engine=engine, ogg_path=str(ogg), mp3_path=str(mp3), status="gerado", error=note)
        return engine
    finally:
        shutil.rmtree(work, ignore_errors=True)


def make_jornal(eff, g: dict, out_dir: Path, swap=lambda text: text) -> str:
    """Jornal do Dia do episódio, só com o que está no roteiro gravado. Falhar aqui nunca derruba o áudio. Devolve o erro, ou ""."""
    try:
        d = json.loads((out_dir / "roteiro.json").read_text(encoding="utf-8"))
        page = jornal.escrever([{**t, "text": swap(t["text"])} for t in d["turns"]], dataclasses.replace(eff, deadline=time.time() + 150), g.get("about") or "")
        if not page:
            return "a IA não conseguiu montar as manchetes"
        tz = ZoneInfo(eff.tz)
        when = datetime.fromtimestamp((out_dir / "roteiro.json").stat().st_mtime, tz)
        jornal.criar(page, g.get("spoken_name") or podcast_title(g), when, out_dir / "jornal.tmp")
        (out_dir / "jornal.tmp").replace(out_dir / "jornal.jpg")
        return ""
    except Exception as e:  # noqa: BLE001
        log.exception("não consegui criar o jornal")
        return str(e)[:200] or type(e).__name__


def revoice(s: Settings, db: DB, ep_id: int, turns: list[dict]) -> dict:
    """Grava de novo um roteiro que o dono editou no painel. Não usa a IA de texto nem envia nada."""
    old = db.get_episode(ep_id)
    g = db.get_group(old["group_jid"]) if old else None
    if not g:
        return {"status": "grupo_desconhecido"}
    jid = g["jid"]
    with _running_lock:
        if is_running(jid):
            return {"status": "ja_rodando"}
        _running[jid] = time.time()
        me = _owner[jid] = object()
    try:
        base = json.loads((Path(old["mp3_path"]).parent / "roteiro.json").read_text(encoding="utf-8"))
        base = base if isinstance(base, dict) else {}
        script = script_writer.Script([script_writer.Turn(**t) for t in turns])
        script.memory, script.summary, script.model = base.get("memory", ""), base.get("summary", ""), base.get("model", "")
        script.punched, script.stats, script.song = bool(base.get("humor")), base.get("stats") or {}, base.get("song") or {}
        new = db.add_episode(jid, old["group_name"], old["window_start"], old["window_end"], "manual")
        db.update_episode(new, messages=old["messages"])
        try:
            engine = _record(s, db, effective_settings(s, g), jid, new, script, base.get("moments"), datetime.now(ZoneInfo(s.tz)), Path(old["mp3_path"]).parent)
            return {"status": "gerado", "episodio": new, "voz": engine}
        except Exception as e:  # noqa: BLE001
            log.exception("Falha ao regravar episódio")
            db.update_episode(new, status="erro", error=str(e)[:300])
            return {"status": "erro", "erro": str(e)[:300]}
    finally:
        with _running_lock:
            if _owner.get(jid) is me:
                _running.pop(jid, None)
                _stage.pop(jid, None)


def _run(s, db, evo, g, send, trigger, force, custom_start: int = 0, picks: list[dict] | None = None,
         wanted: list[str] | None = None) -> dict:
    jid = g["jid"]
    eff = effective_settings(s, g)
    end = int(time.time())
    # saiu no grupo, zerou: sempre começa de onde o último episódio ENVIADO parou (no máximo 48 h atrás). Sem nenhum
    # enviado, são as últimas 24 h. Só a data escolhida na mão, no painel, passa por cima disso.
    last = db.last_sent_window_end(jid)
    start = custom_start or (max(last, end - 48 * 3600) if last else end - 24 * 3600)
    _set_stage(jid, "conferindo mensagens")
    sync.backfill(s, db, evo, g, start)  # recupera o que o webhook não entregou (e aprende quem é quem)
    rows = clean_rows(db.messages_between(jid, start, end), db, evo, jid)
    owner = s.owner_name
    if owner in ("", "Eu"):  # nome não configurado: usa o do perfil do WhatsApp; sem isso, algo neutro
        owner = ""
        try:
            owner = evo.profile_name()
        except Exception:  # noqa: BLE001
            pass
        owner = clean_sender(owner) or "o dono do podcast"
    rows = [(owner if who in ("Você", "Eu") else who, t, ts) for who, t, ts in rows]  # minhas mensagens
    rows = _short(rows, db)
    if len(rows) < s.min_messages and not force:
        log.info("%s: só %d mensagens; sem episódio.", g["name"], len(rows))
        return {"status": "poucas_mensagens", "mensagens": len(rows)}

    picks_all = [m for m in picks or [] if m.get("text")]
    ep_id = db.add_episode(jid, g["name"], start, end, trigger)
    db.update_episode(ep_id, messages=len(rows))
    tmp = None
    try:
        if not rows:
            raise RuntimeError("Nenhuma mensagem guardada neste período para este grupo.")
        now = datetime.now(ZoneInfo(s.tz))
        _set_stage(jid, "escrevendo o roteiro")
        past = _past_scripts(db, jid)
        zoeira = (g.get("tone") or "") == "zoeira"
        tmp = Path(tempfile.mkdtemp(prefix="audios_"))
        real = _real_audios(eff, db, evo, jid, start, end, rows, tmp) if zoeira else []
        heard = _heard(eff, db, jid) if zoeira else ""
        swap = _renamed(db, jid, start)  # "Criartes" virou "Careca" no painel: vale também quando os outros o citam
        rows = [(who, swap(t), ts) for who, t, ts in rows]
        turns = script_writer.write_script(
            format_transcript(rows, s.tz), eff, g.get("spoken_name") or g["name"], compute_stats(rows, tz=s.tz),
            now.hour, db.recent_memory(jid), _weekly(s, db, jid, now, end, owner),
            sorted({who for who, _t, _ts in rows}),
            sfx=sfx_today(past, g, s.data_dir), recent=[_brief(p) for p in _past_scripts(db, jid, 6, "mp3_path")],  # inclui os testes: o bordão não pode repetir
            liked=[_brief(p) for p in _past_scripts(db, jid, 2, "liked")],
            pagode=sounds.pagode_today(s.data_dir, {t.get("sfx") for t in past[0]} if past else set()) if g.get("sfx_mode") == "sim" else "", real=real, heard=heard, last_prize=next((t.get("text", "") for t in past[0] if "trof" in t.get("text", "").lower()), "") if past else "", about=g.get("about") or "", strict=trigger != "auto", picks=[p["text"] for p in picks or []], wanted=wanted,
        )
        for t in turns:
            t.text = swap(t.text)
        if getattr(turns, "song", None):
            turns.song = {k: [swap(x) for x in v] for k, v in turns.song.items()}
        if not isinstance(turns, script_writer.Script):
            turns = script_writer.Script(turns)
        st = compute_stats(rows, tz=s.tz)
        turns.stats = {"total": st.get("total", 0), "ranking": [list(x) for x in st.get("ranking", [])]}
        engine = _record(s, db, eff, jid, ep_id, turns, picks_all, now, tmp)
    except Exception as e:  # noqa: BLE001
        log.exception("Falha ao gerar episódio")
        db.update_episode(ep_id, status="erro", error=str(e)[:300])
        return {"status": "erro", "erro": str(e)[:300]}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

    if not send:
        return {"status": "gerado", "episodio": ep_id, "voz": engine}
    if trigger == "auto" and g.get("review"):  # o dono quer ouvir antes: fica aguardando aprovação no painel
        db.update_episode(ep_id, status="revisar")
        return {"status": "revisar", "episodio": ep_id, "voz": engine}
    try:
        send_episode(s, db, evo, ep_id)
    except Exception as e:  # noqa: BLE001
        log.exception("Falha ao enviar episódio")
        db.update_episode(ep_id, error=f"Falha ao enviar: {str(e)[:250]}")
        return {"status": "erro_envio", "episodio": ep_id, "erro": str(e)[:300]}
    return {"status": "enviado", "episodio": ep_id, "voz": engine}


def render_intro(eff: Settings, g: dict, fallback_name: str = "") -> str:
    """Texto que vai junto do áudio. Variáveis: {podcast} e {grupo} (nome falado, ou o nome do grupo)."""
    group = g.get("spoken_name") or g.get("name") or fallback_name
    return eff.intro_text.replace("{podcast}", eff.podcast_name).replace("{grupo}", group)


_sending: set[int] = set()
_sending_lock = threading.Lock()


def send_episode(s: Settings, db: DB, evo: Evolution, ep_id: int) -> None:
    """Manda o episódio para o grupo. Nunca manda o mesmo duas vezes, mesmo com dois cliques ou duas tentativas juntas."""
    with _sending_lock:
        if ep_id in _sending:
            raise RuntimeError("este episódio já está sendo enviado")
        if (db.get_episode(ep_id) or {}).get("sent"):
            return
        _sending.add(ep_id)
    try:
        _send_episode(s, db, evo, ep_id)
    finally:
        with _sending_lock:
            _sending.discard(ep_id)


def _send_episode(s: Settings, db: DB, evo: Evolution, ep_id: int) -> None:
    ep = db.get_episode(ep_id)
    if not ep or not ep["ogg_path"] or not Path(ep["ogg_path"]).exists():
        raise RuntimeError("o áudio deste episódio não existe mais")
    jid = ep["group_jid"]
    g = db.get_group(jid) or {}
    eff = effective_settings(s, g)
    evo = evo.for_instance(g.get("account"))
    ogg, mp3 = Path(ep["ogg_path"]), Path(ep["mp3_path"])
    text_id = evo.send_text(jid, render_intro(eff, g, ep.get("group_name", "")))
    page_id = None
    if g.get("jornal") and (ogg.parent / "jornal.jpg").exists():  # se a imagem falhar, o áudio vai do mesmo jeito
        try:
            page_id = evo.send_image(jid, ogg.parent / "jornal.jpg")
        except Exception:  # noqa: BLE001
            log.exception("não consegui mandar o jornal em imagem")
    audio_id = evo.send_audio(jid, ogg, mp3)
    for mid in (text_id, page_id, audio_id):
        if mid:
            db.ignore_message(mid, jid)
    db.update_episode(ep_id, status="enviado", sent=1, error="")
    if ep.get("trigger") == "manual" and g:  # enviei na mão: o automático de hoje não repete; o próximo sai amanhã
        try:
            db.save_group(jid, skip_date=datetime.now(ZoneInfo(s.tz)).strftime("%Y-%m-%d"))
        except Exception:  # noqa: BLE001
            log.exception("não consegui pular o automático de hoje")
    db.purge_messages_older_than(ep["window_end"] - s.retention_days * 24 * 3600)
    try:
        data = json.loads((ogg.parent / "roteiro.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if eff.text_summary and data.get("summary"):  # falhar aqui não desfaz o envio do áudio
        try:
            sid = evo.send_text(jid, "📝 *Resumo do dia*\n" + data["summary"])
            if sid:
                db.ignore_message(sid, jid)
        except Exception:  # noqa: BLE001
            log.exception("não consegui mandar o resumo em texto")
    db.add_memory(jid, data.get("memory", ""))  # só episódios realmente enviados entram na memória


def cleanup_old_episodes(s: Settings, db: DB) -> None:
    cutoff = int(time.time()) - s.episode_retention_days * 24 * 3600
    for ep in db.episodes_older_than(cutoff):
        if ep.get("liked"):  # é modelo de estilo: fica
            continue
        for key in ("ogg_path", "mp3_path"):
            if ep[key]:
                try:
                    p = Path(ep[key])
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
        db.hide_episode_files(ep["id"])
