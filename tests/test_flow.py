import pytest
from types import SimpleNamespace
import json
import pytest
import math
import os
import struct
import tempfile
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import wave
from datetime import datetime

os.environ.update(
    WEBHOOK_SECRET="segredo", PANEL_PASSWORD="senhaPainel1", EVOLUTION_URL="http://evo.test",
    EVOLUTION_API_KEY="k", EVOLUTION_INSTANCE="OptaCast", GEMINI_API_KEY="x", MIN_MESSAGES="3",
)
os.environ["DATA_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from app import main, schedule, script_writer, voice  # noqa: E402
from app.script_writer import Turn  # noqa: E402

JID = "123@g.us"


def tone(path, seconds=0.5, freq=440):
    n = int(24000 * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / 24000))) for i in range(n)))


class FakeEvo:
    def __init__(self):
        self.sent = []
    def groups(self):
        return [{"id": JID, "subject": "Galera do Podcast", "size": 12}, {"id": "999@g.us", "subject": "Outro grupo", "size": 3}]
    def for_instance(self, name): self.last_instance = name; return self
    def connection_state(self): return "open"
    def connect_qr(self): return {"base64": "data:image/png;base64,AAAA", "pairingCode": None}
    def send_text(self, jid, text): self.sent.append(("text", jid, text)); return "T1"
    def send_image(self, jid, img, caption=""): self.sent.append(("image", jid, img.stat().st_size)); return "I1"
    def send_audio(self, jid, ogg, mp3): self.sent.append(("audio", jid, ogg.stat().st_size)); return "A1"


fake = FakeEvo()
main.evo = fake
client = TestClient(main.app)


def event(msg_id, text, jid=JID, from_me=False):
    return {"event": "messages.upsert", "data": {
        "key": {"remoteJid": jid, "fromMe": from_me, "id": msg_id, "participant": "5511999@s.whatsapp.net"},
        "pushName": "Ana", "message": {"conversation": text}, "messageTimestamp": int(time.time()) - 60}}


def hook(payload, secret="segredo"):
    return client.post(f"/webhook/{secret}/messages-upsert", json=payload)


def test_auth_required():
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/groups").status_code == 401
    assert client.post("/api/login", json={"password": "errada"}).status_code == 401
    assert client.post("/api/login", json={"password": "senhaPainel1"}).status_code == 200
    assert client.get("/api/me").status_code == 200
    assert client.get("/").status_code == 200  # a tela abre


def test_groups_and_webhook():
    r = client.get("/api/groups").json()
    assert [g["name"] for g in r["groups"]] == ["Galera do Podcast", "Outro grupo"]
    assert r["groups"][0]["enabled"] is False
    # grupo desligado: nada é guardado
    assert hook(event("a0", "oi")).status_code == 200
    assert main.db.messages_between(JID, 0, int(time.time()) + 10) == []
    # liga o grupo, com horário e voz
    r = client.put(f"/api/groups/{JID}", json={"enabled": True, "name": "Galera do Podcast", "time": "18:45", "host_a_voice": "Charon"})
    assert r.status_code == 200 and r.json()["time"] == "18:45" and r.json()["enabled"] is True
    assert client.put(f"/api/groups/{JID}", json={"time": "25:00"}).status_code == 400
    assert client.put(f"/api/groups/{JID}", json={"host_b_voice": "Inventada"}).status_code == 400
    assert client.put(f"/api/groups/{JID}", json={"host_a_name": "Bia"}).status_code == 400  # nomes iguais
    client.put(f"/api/groups/{JID}", json={"host_a_name": ""})
    hook(event("a1", "oi")); hook(event("a1", "duplicada")); hook(event("a2", "tudo bem?")); hook(event("a3", "bora"))
    hook(event("o1", "outro grupo", jid="999@g.us"))
    assert hook(event("x", "x"), secret="errado").status_code == 404
    rows = main.db.messages_between(JID, 0, int(time.time()) + 10)
    assert [r[1] for r in rows] == ["oi", "tudo bem?", "bora"]
    st = client.get("/api/status").json()
    assert st["connection"] == "open" and st["groups"][0]["pending"] == 3 and st["groups"][0]["time"] == "18:45"


def fake_turns(transcript, s, *a, **k):
    assert s.host_a_voice == "Charon"  # configuração do grupo chegou até o roteiro
    return [Turn("Caio", "animado", "Fala galera! <laugh>"), Turn("Bia", "curiosa", "O que rolou hoje?")]


_prev = [0]
_final = [("gerado", "erro")]


def run(send):
    """Dispara a geração e lembra qual era o último episódio, para esperar pelo NOVO."""
    eps = client.get("/api/episodes").json()
    _prev[0] = eps[0]["id"] if eps else 0
    _final[0] = ("enviado", "erro") if send else ("gerado", "erro")
    ago = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(time.time() - 3 * 3600 - 23 * 3600))
    return client.post(f"/api/groups/{JID}/run?send={'true' if send else 'false'}&since={ago}")  # escolhido na mão: ignora o último enviado


def wait_done(timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        eps = client.get("/api/episodes").json()
        if eps and eps[0]["id"] > _prev[0] and eps[0]["status"] in _final[0]:
            return eps
        time.sleep(0.2)
    raise AssertionError("episódio não terminou")


def test_generate_listen_then_send(monkeypatch):
    monkeypatch.setattr(script_writer, "write_script", fake_turns)
    def fake_chunk(s, turns):
        p = main.S.data_dir / "tmp.wav"; tone(p); return p.read_bytes()
    monkeypatch.setattr(voice, "_gemini_chunk", fake_chunk)

    assert client.post("/api/groups/nao@g.us/run").status_code == 404
    assert run(False).status_code == 200
    eps = wait_done()
    assert eps[0]["status"] == "gerado" and eps[0]["sent"] is False and eps[0]["audio"]
    assert client.get(eps[0]["audio"]).headers["content-type"] == "audio/mpeg"
    assert fake.sent == []  # teste não manda nada no grupo

    assert run(True).status_code == 200
    time.sleep(0.3)
    eps = wait_done()
    assert eps[0]["status"] == "enviado" and eps[0]["sent"] is True
    assert [k for k, *_ in fake.sent] == ["text", "audio"]
    # episódios enviados não podem ser apagados; os só gerados podem
    assert client.delete(f"/api/episodes/{eps[0]['id']}").status_code == 400
    assert client.delete(f"/api/episodes/{eps[1]['id']}").status_code == 200
    # o que o bot enviou não entra no próximo resumo
    hook(event("A1", "", from_me=True))
    assert main.db.messages_between(JID, int(time.time()) - 5, int(time.time()) + 5) == []


def test_fallback_to_edge_and_error(monkeypatch):
    def boom(s, turns): raise RuntimeError("RESOURCE_EXHAUSTED")
    def fake_edge(s, turn, out):
        tone(out.with_suffix(".wav")); out.write_bytes(out.with_suffix(".wav").read_bytes())
    monkeypatch.setattr(script_writer, "write_script", fake_turns)
    monkeypatch.setattr(voice.time, "sleep", lambda s: None)
    monkeypatch.setattr(voice, "_gemini_chunk", boom)
    monkeypatch.setattr(voice, "_edge_turn", fake_edge)
    run(False)
    time.sleep(0.3)
    assert wait_done()[0]["engine"] == "edge"
    # falha total vira episódio com erro, sem derrubar nada
    def bad(t, s, *a, **k): raise RuntimeError("sem roteiro")
    monkeypatch.setattr(script_writer, "write_script", bad)
    run(False)
    time.sleep(0.3)
    top = wait_done()[0]
    assert top["status"] == "erro" and "sem roteiro" in top["error"]


def test_schedule_rules():
    g = {"enabled": 1, "post_hour": 19, "post_minute": 0, "last_auto_date": ""}
    at = lambda h, m: datetime(2026, 12, 14, h, m)
    assert not schedule.is_due(g, at(18, 59))
    assert schedule.is_due(g, at(19, 0)) and schedule.is_due(g, at(21, 59))
    assert not schedule.is_due(g, at(22, 0))
    assert not schedule.is_due({**g, "last_auto_date": "2026-12-14"}, at(19, 5))
    assert not schedule.is_due({**g, "enabled": 0}, at(19, 5))
    assert client.post("/api/connect/qr").json()["base64"].startswith("data:image")


# ======================================================================
# Novidades: mídia, prêmios, memória, tentativas, páginas públicas, banco
# ======================================================================
import sqlite3  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402
from pathlib import Path  # noqa: E402

from app import audio, db as dbmod, media, pipeline  # noqa: E402
from app.script_writer import Script  # noqa: E402
from app.voice import Segments  # noqa: E402


def test_audio_is_transcribed_in_background(monkeypatch):
    monkeypatch.setattr(media, "understand", lambda s, kind, data, mime: "bora marcar o churrasco sábado")
    monkeypatch.setattr(fake, "media_base64", lambda mid: (b"abc", "audio/ogg; codecs=opus"), raising=False)
    ev = event("AUD1", "")
    ev["data"]["message"] = {"audioMessage": {"seconds": 12, "fileLength": 20000}}
    assert hook(ev).status_code == 200
    end = time.time() + 5
    while time.time() < end:
        texts = [r[1] for r in main.db.messages_between(JID, 0, int(time.time()) + 10)]
        if any(t.startswith("[áudio] bora marcar") for t in texts):
            break
        time.sleep(0.1)
    else:
        raise AssertionError(f"áudio não foi transcrito: {texts}")
    # áudio comprido demais não é processado
    long = event("AUD2", ""); long["data"]["message"] = {"audioMessage": {"seconds": 900}}
    from app.webhook import parse_event
    assert not media.worth_processing(main.S, parse_event(long)[0])


def test_stats_and_awards():
    z = "America/Sao_Paulo"
    day = int(datetime(2026, 12, 13, 12, 0).timestamp())
    night = int(datetime(2026, 12, 13, 3, 0).timestamp())
    rows = [("Ana", "oi", day)] * 5 + [("Beto", "[áudio] olha isso", day)] * 3 + [("Caio", "x" * 300, day)]
    rows += [("Duda", "acordado", night)] * 3
    st = pipeline.compute_stats(rows, tz=z)
    assert st["total"] == 12 and st["ranking"][0] == ("Ana", 5)
    names = {a[0]: a[1] for a in st["awards"]}
    assert names == {"Rei dos Áudios": "Beto", "Coruja": "Duda"}
    facts = script_writer.build_facts(st, "Mestre da Escrita")
    assert "Mestre da Escrita (quem mais falou): Ana com 5 mensagens" in facts and "Rei dos Áudios" in facts


def test_script_parse_memory_and_prompt():
    raw = ('{"turns":[{"speaker":"caio","style":"animado","transition":true,"text":"Oi!"},'
           '{"speaker":"Bia","style":"","text":"E aí"}],"memory":"piada do café\\ncom o Beto"}')
    sc = script_writer._parse(raw, main.S)
    assert isinstance(sc, Script) and sc[0].transition is True and sc[1].transition is False
    assert sc[0].speaker == "Caio" and sc.memory == "piada do café com o Beto"
    assert "lembra de ontem" in script_writer.build_memory(["a"]) and script_writer.build_memory([]) == ""
    weekly = script_writer.build_weekly({"total": 99, "ranking": [("Ana", 50)]})
    assert "RESUMÃO DA SEMANA" in weekly and "99 mensagens" in weekly


def test_memory_saved_only_after_send_and_reused(monkeypatch):
    seen = []
    def spy(transcript, s, group, stats, hour, memory=None, weekly=None, names=None, **kw):
        seen.append(list(memory or []))
        sc = Script([Turn("Caio", "animado", "Fala!", True), Turn("Bia", "curiosa", "E aí?")])
        sc.memory = "o Beto jura que o café é melhor que o chá"
        return sc
    monkeypatch.setattr(script_writer, "write_script", spy)
    monkeypatch.setattr(voice, "_gemini_chunk", lambda s, t: (tone(main.S.data_dir / "t.wav"), (main.S.data_dir / "t.wav").read_bytes())[1])
    run(False); time.sleep(0.3); wait_done()
    assert main.db.recent_memory(JID) == []  # teste não grava memória
    run(True); time.sleep(0.3); wait_done()
    assert main.db.recent_memory(JID) == ["o Beto jura que o café é melhor que o chá"]
    run(False); time.sleep(0.3); wait_done()
    assert seen[-1] == ["o Beto jura que o café é melhor que o chá"]  # chegou ao roteiro


def test_auto_retries_then_alerts(monkeypatch):
    monkeypatch.setattr(main, "RETRY_WAIT", 0)
    monkeypatch.setattr(fake, "owner_jid", lambda: "5511900@s.whatsapp.net", raising=False)
    calls = []
    def always_fail(s, db, evo, jid, send, trigger, force):
        calls.append(trigger); return {"status": "erro", "erro": "RESOURCE_EXHAUSTED"}
    monkeypatch.setattr(pipeline, "run_episode", always_fail)
    fake.sent.clear()
    main._auto_job(JID)
    assert len(calls) == 3
    kind, to, text = fake.sent[-1]
    assert kind == "text" and to == "5511900@s.whatsapp.net" and "não consegui postar" in text

    # falha uma vez e depois dá certo: sem alerta
    results = iter([{"status": "erro", "erro": "x"}, {"status": "enviado"}])
    monkeypatch.setattr(pipeline, "run_episode", lambda *a, **k: next(results))
    fake.sent.clear()
    main._auto_job(JID)
    assert fake.sent == []


def test_send_failure_retries_only_the_send(monkeypatch):
    monkeypatch.setattr(main, "RETRY_WAIT", 0)
    sends = []
    monkeypatch.setattr(pipeline, "run_episode", lambda *a, **k: {"status": "erro_envio", "episodio": 7})
    monkeypatch.setattr(pipeline, "send_episode", lambda s, db, evo, ep: sends.append(ep))
    fake.sent.clear()
    main._auto_job(JID)
    assert sends == [7] and fake.sent == []


def _fake_episode(name="ep.mp3"):
    p = main.S.data_dir / name
    tone(p.with_suffix(".wav"), 1.0)
    audio._ffmpeg("-i", str(p.with_suffix(".wav")), str(p))
    ep = main.db.add_episode(JID, "Galera do Podcast", 0, 1, "manual")
    main.db.update_episode(ep, mp3_path=str(p), status="gerado", messages=9)
    return main.db.get_episode(ep)


def test_public_page_feed_and_activity():
    ep = _fake_episode()
    r = client.get(f"/e/{ep['share_token']}")
    assert r.status_code == 200 and "<audio" in r.text and "Galera do Podcast" in r.text
    a = client.get(f"/e/{ep['share_token']}/audio.mp3")
    assert a.status_code == 200 and a.headers["content-type"] == "audio/mpeg"
    assert client.get("/e/token-errado").status_code == 404
    assert client.get("/e/token-errado/audio.mp3").status_code == 404
    # feed privado
    tok = client.post(f"/api/groups/{JID}/feed").json()["token"]
    assert client.post(f"/api/groups/{JID}/feed").json()["token"] == tok  # estável
    assert client.get("/feed/errado.xml").status_code == 404
    x = client.get(f"/feed/{tok}.xml", headers={"x-forwarded-proto": "https", "host": "cast.exemplo.com"})
    root = ET.fromstring(x.text)
    encl = [e.attrib["url"] for e in root.iter("enclosure")]
    assert f"https://cast.exemplo.com/e/{ep['share_token']}/audio.mp3" in encl
    # painel: link do episódio e atividade
    eps = client.get("/api/episodes").json()
    assert any(e["share_token"] == ep["share_token"] for e in eps)
    act = client.get("/api/activity").json()
    assert act and len(act[0]["days"]) == 7 and len(act[0]["hours"]) == 24 and act[0]["ranking"]
    client.get("/api/me")  # continua logado
    assert TestClient(main.app).get("/api/activity").status_code == 401  # sem login, nada


def test_db_migration_from_v2_and_backup(tmp_path):
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE messages(id TEXT PRIMARY KEY, group_jid TEXT NOT NULL, sender TEXT NOT NULL,
            text TEXT NOT NULL, ts INTEGER NOT NULL, ignored INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE groups(jid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 0,
            post_hour INTEGER NOT NULL DEFAULT 19, post_minute INTEGER NOT NULL DEFAULT 0,
            podcast_name TEXT NOT NULL DEFAULT '', host_a_name TEXT NOT NULL DEFAULT '', host_a_voice TEXT NOT NULL DEFAULT '',
            host_b_name TEXT NOT NULL DEFAULT '', host_b_voice TEXT NOT NULL DEFAULT '',
            intro_text TEXT NOT NULL DEFAULT '', last_auto_date TEXT NOT NULL DEFAULT '');
        CREATE TABLE episodes(id INTEGER PRIMARY KEY AUTOINCREMENT, group_jid TEXT NOT NULL,
            group_name TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, window_start INTEGER NOT NULL,
            window_end INTEGER NOT NULL, messages INTEGER NOT NULL DEFAULT 0, engine TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', ogg_path TEXT NOT NULL DEFAULT '',
            mp3_path TEXT NOT NULL DEFAULT '', sent INTEGER NOT NULL DEFAULT 0, trigger TEXT NOT NULL DEFAULT 'manual');
        INSERT INTO messages VALUES('m1','g@g.us','Ana','oi',100,0);
        INSERT INTO groups(jid,name,enabled) VALUES('g@g.us','Grupo',1);
        INSERT INTO episodes(group_jid,created_at,window_start,window_end,status,sent) VALUES('g@g.us',1,0,1,'enviado',1);
        PRAGMA user_version=2;""")
    c.commit(); c.close()
    d = dbmod.DB(path)
    assert d.messages_between("g@g.us", 0, 1000) == [("Ana", "oi", 100)]  # nada se perdeu
    assert d.get_group("g@g.us")["enabled"] == 1
    ep = d.list_episodes()[0]
    assert ep["share_token"] and ep["sent"] == 1  # token preenchido nos episódios antigos
    assert d.ensure_feed_token("g@g.us")
    dbmod.DB(path)  # abrir de novo não quebra
    out = d.backup(tmp_path / "bk", keep=2)
    assert out.exists() and dbmod.DB(out).get_group("g@g.us")["name"] == "Grupo"


def test_transition_effect_and_loudness(tmp_path):
    a, b, c = tmp_path / "a.wav", tmp_path / "b.wav", tmp_path / "c.wav"
    for p in (a, b, c):
        tone(p, 1.0)
    plain = Segments([a, b, c]); plain.sfx_before = [False, False, False]
    marked = Segments([a, b, c]); marked.sfx_before = [False, True, True]
    def dur(f): 
        with wave.open(str(f), "rb") as w: return w.getnframes() / w.getframerate()
    (tmp_path / "w1").mkdir(); (tmp_path / "w2").mkdir()
    audio.build_episode(plain, tmp_path / "w1", tmp_path / "assets", tmp_path / "w1" / "ep", True, 0.14)
    audio.build_episode(marked, tmp_path / "w2", tmp_path / "assets", tmp_path / "w2" / "ep", True, 0.14)
    assert not (tmp_path / "w2" / "sfx.wav").exists()  # sem bip de transição (soava por cima da fala)
    assert abs(dur(tmp_path / "w2" / "full.wav") - dur(tmp_path / "w1" / "full.wav")) < 0.05
    assert (tmp_path / "w2" / "ep.ogg").stat().st_size > 0 and (tmp_path / "w2" / "ep.mp3").stat().st_size > 0


# ======================================================================
# Controles por grupo (pausa, dias, tom, resumo em texto) e dias movimentados
# ======================================================================
def test_group_controls_and_schedule():
    r = client.put(f"/api/groups/{JID}", json={"skip_days": [5, 6], "tone": "zoeira", "text_summary": True})
    assert r.status_code == 200
    v = r.json()
    assert v["skip_days"] == [5, 6] and v["tone"] == "zoeira" and v["text_summary"] is True
    assert client.put(f"/api/groups/{JID}", json={"tone": "bravo"}).status_code == 400
    assert client.put(f"/api/groups/{JID}", json={"skip_days": [9]}).status_code == 400
    assert client.put(f"/api/groups/{JID}", json={"skip_days": "x"}).status_code == 400
    # agenda: sábado (5) não roda, segunda (0) roda
    g = main.db.get_group(JID)
    sat, mon = datetime(2026, 12, 12, 18, 50), datetime(2026, 12, 14, 18, 50)
    g = {**g, "enabled": 1, "post_hour": 18, "post_minute": 45, "last_auto_date": ""}
    assert not schedule.is_due(g, sat) and schedule.is_due(g, mon)
    # pausar só hoje
    assert client.put(f"/api/groups/{JID}", json={"pause_today": True}).json()["paused_today"] is True
    st = client.get("/api/status").json()
    assert st["groups"][0]["paused"] is True
    assert client.put(f"/api/groups/{JID}", json={"pause_today": False}).json()["paused_today"] is False
    day = main.db.get_group(JID)
    assert not schedule.is_due({**g, "skip_date": mon.strftime("%Y-%m-%d")}, mon)
    assert day["tone"] == "zoeira"


def test_tone_and_text_summary_reach_prompt_and_group(monkeypatch):
    captured = {}
    def fake_generate(s, prompt, json_mode=False, temperature=None, timeout_s=100, **_kw):
        captured.setdefault("prompt", prompt)  # o 1º pedido é o do roteiro; o 2º é a revisão de fatos
        return ('{"turns":[{"speaker":"Caio","style":"x","text":"Fala"},' + ','.join(['{"speaker":"Bia","style":"y","text":"Oi"}'] * 7) + '],'
                '"memory":"m","summary":"• Churrasco sábado\\n• Café vs chá"}')
    monkeypatch.setattr(script_writer, "_generate", fake_generate)
    monkeypatch.setattr(voice, "_gemini_chunk", lambda s, t: (tone(main.S.data_dir / "t.wav"), (main.S.data_dir / "t.wav").read_bytes())[1])
    fake.sent.clear()
    assert run(True).status_code == 200
    time.sleep(0.3)
    eps = wait_done()
    assert eps[0]["status"] == "enviado"
    assert "COMÉDIA de resenha" in captured["prompt"] and '"summary"' in captured["prompt"]
    kinds = [k for k, *_ in fake.sent]
    assert kinds == ["text", "audio", "text"]
    assert fake.sent[-1][2].startswith("📝 *Resumo do dia*") and "Churrasco sábado" in fake.sent[-1][2]
    # sem a opção ligada, nada de resumo em texto e nada de "summary" no prompt
    client.put(f"/api/groups/{JID}", json={"text_summary": False, "tone": ""})
    fake.sent.clear(); captured.clear()
    run(True); time.sleep(0.3); wait_done()
    assert [k for k, *_ in fake.sent] == ["text", "audio"] and '"summary"' not in captured["prompt"]


def test_busy_day_is_condensed_in_blocks(monkeypatch):
    calls, expect_notes = [], [True]
    def fake_generate(s, prompt, json_mode=False, temperature=None, timeout_s=100, **_kw):
        calls.append(json_mode)
        if json_mode and "checador de fatos" in prompt:
            return '{"turns":[{"speaker":"Caio","style":"x","text":"Fala"},{"speaker":"Bia","style":"y","text":"Oi"}],"memory":""}'
        if json_mode:
            assert ("NOTAS por bloco" in prompt and "--- Bloco 1 (notas)" in prompt) == expect_notes[0]
            return '{"turns":[{"speaker":"Caio","style":"x","text":"Fala"},{"speaker":"Bia","style":"y","text":"Oi"}],"memory":""}'
        if "BLOCO-QUEBRADO" in prompt:
            raise RuntimeError("cota")
        return "• Ana perguntou do Docker e o Beto respondeu"
    monkeypatch.setattr(script_writer, "_generate", fake_generate)
    monkeypatch.setattr(script_writer.time, "sleep", lambda x: None)
    lines = [f"[10:{i % 60:02d}] Ana: mensagem número {i} " + "x" * 80 for i in range(900)]
    transcript = "\n".join(lines)
    assert len(transcript) > main.S.map_threshold
    blocks = script_writer.split_blocks(transcript)
    assert len(blocks) >= 3 and all(len(b) <= 36_200 for b in blocks)
    assert "\n".join(blocks) == transcript  # nada se perde na divisão
    out = script_writer.write_script(transcript, main.S, "Grupo", {"total": 900, "ranking": [("Ana", 900)]})
    assert len(out) == 2 and calls.count(False) == len(blocks) and calls[-1] is True
    script_writer._notes.clear()
    # um bloco que falha cai para o texto original truncado, sem derrubar o episódio
    calls.clear()
    bad = transcript.replace("número 5 ", "número BLOCO-QUEBRADO ", 1)
    note = script_writer.condense(bad, main.S)
    assert "BLOCO-QUEBRADO" in note and "Ana perguntou do Docker" in note
    # dia pequeno não faz chamadas extras
    calls.clear(); expect_notes[0] = False
    script_writer.write_script("[10:00] Ana: oi", main.S, "G", None)
    assert calls == [True, True]  # roteiro + revisão de fatos


def test_every_import_is_in_requirements():
    """Evita o erro "No module named ..." na VPS: tudo que o código importa precisa estar no requirements."""
    import ast
    import re
    import sys

    root = Path(__file__).resolve().parent.parent
    reqs = {re.split(r"[<>=!\[ ]", ln.strip(), 1)[0].lower().replace("_", "-")
            for ln in (root / "requirements.txt").read_text().splitlines() if ln.strip() and not ln.startswith("#")}
    alias = {"google": "google-genai", "edge_tts": "edge-tts"}
    missing = set()
    for f in (root / "app").glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else [])
            for n in names:
                top = n.split(".")[0]
                if top in sys.stdlib_module_names or top == "app":
                    continue
                if alias.get(top, top).lower().replace("_", "-") not in reqs:
                    missing.add(top)
    assert not missing, f"faltam no requirements.txt: {missing}"


def test_strip_emoji_from_group_name():
    from app.script_writer import strip_emoji
    assert strip_emoji("WYD FENIX 🪓 Bate Papo e TRETAS 🔪") == "WYD FENIX Bate Papo e TRETAS"


def test_second_number_flow(monkeypatch):
    client.post("/api/login", json={"password": "senhaPainel1"})
    created = {}

    def fake_create(name, url):
        created.update(name=name, url=url)
        return {"base64": "data:image/png;base64,BBBB", "pairingCode": None, "webhook_ok": True}

    fake.create_instance = fake_create
    r = client.post("/api/accounts", json={"label": "Comercial"})
    assert r.status_code == 200 and r.json()["instance"] == "OptaCast-Comercial"
    assert created["url"] == "http://optacast:8000/webhook/segredo"
    assert client.post("/api/accounts", json={"label": "comercial"}).status_code == 400
    labels = [a["label"] for a in client.get("/api/accounts").json()]
    assert labels == ["Número principal", "Comercial"]

    g2 = "777@g.us"
    r = client.put(f"/api/groups/{g2}", json={"enabled": True, "name": "Grupo comercial", "account": "OptaCast-Comercial"})
    assert r.status_code == 200 and r.json()["account"] == "OptaCast-Comercial"
    assert client.put(f"/api/groups/{g2}", json={"account": "naoexiste"}).status_code == 400

    # mensagem vinda do número certo é guardada; do número errado, ignorada
    hook({**event("m-ok", "oi do comercial", jid=g2), "instance": "OptaCast-Comercial"})
    hook({**event("m-no", "duplicada", jid=g2), "instance": "OptaCast"})
    texts = [t for _, t, _ in main.db.messages_between(g2, 0, int(time.time()) + 10)]
    assert texts == ["oi do comercial"]

    st = client.get("/api/status").json()
    assert [a["label"] for a in st["accounts"]] == ["Número principal", "Comercial"]
    assert next(g for g in st["groups"] if g["jid"] == g2)["account"] == "Comercial"

    # cada número tem a sua visão separada
    only_c = client.get("/api/status?account=OptaCast-Comercial").json()
    assert [g["jid"] for g in only_c["groups"]] == [g2]
    only_p = client.get("/api/status?account=OptaCast").json()
    assert g2 not in [g["jid"] for g in only_p["groups"]]
    assert client.get("/api/status?account=xx").status_code == 404
    assert [g["jid"] for g in client.get("/api/groups?account=OptaCast-Comercial").json()["groups"] if g["enabled"]] == [g2]
    assert g2 not in [g["jid"] for g in client.get("/api/groups?account=OptaCast").json()["groups"]]
    assert client.put("/api/accounts/OptaCast-Comercial", json={"label": "Zap Comercial"}).status_code == 200
    assert client.put("/api/accounts/OptaCast", json={"label": "Pessoal"}).status_code == 200
    assert [a["label"] for a in client.get("/api/accounts").json()] == ["Pessoal", "Zap Comercial"]

    assert client.delete("/api/accounts/OptaCast-Comercial").status_code == 400  # ainda tem grupo ligado
    client.put(f"/api/groups/{g2}", json={"enabled": False})
    assert client.delete("/api/accounts/OptaCast-Comercial").status_code == 200
    assert client.delete("/api/accounts/OptaCast").status_code == 400


def test_speakable_numbers_and_emoji():
    from app.script_writer import speakable
    assert speakable("cobrou 10kk por vaga 🪓") == "cobrou dez milhões por vaga"
    assert speakable("1kk e 5k") == "um milhão e cinco mil"
    assert speakable("PHA 2ª fase") == "PHA 2ª fase"


def test_tts_check_reports_reason(monkeypatch):
    client.post("/api/login", json={"password": "senhaPainel1"})
    def boom(s, turns): raise RuntimeError("429 RESOURCE_EXHAUSTED quota")
    monkeypatch.setattr(voice, "_gemini_chunk", boom)
    r = client.post("/api/tts-test").json()
    assert r["ok"] is False and "429" in r["error"]
    monkeypatch.setattr(voice, "_gemini_chunk", lambda s, t: b"x" * 5000)
    assert client.post("/api/tts-test").json() == {"ok": True}


def test_tts_model_fallback(monkeypatch):
    calls = []

    def fake_call(client, model, turns, s):
        calls.append(model)
        if model == "gemini-3.8-flash-tts":
            raise RuntimeError("404 Model not found")
        return b"ok" * 10

    voice._good_model.clear()
    monkeypatch.setattr(voice, "_gemini_call", fake_call)
    assert voice._gemini_chunk(main.S, [Turn("A", "x", "oi")]) == b"ok" * 10
    assert calls == ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
    voice._good_model.clear()

    def quota(client, model, turns, s):
        raise RuntimeError("429 quota")
    monkeypatch.setattr(voice, "_gemini_call", quota)
    import pytest
    with pytest.raises(RuntimeError, match="429"):
        voice._gemini_chunk(main.S, [Turn("A", "x", "oi")])


def test_music_upload_and_use(tmp_path):
    client.post("/api/login", json={"password": "senhaPainel1"})
    assert client.get("/api/music").json() == {"custom": False}
    wav = tmp_path / "m.wav"
    tone(wav, seconds=12, freq=220)
    r = client.post("/api/music", content=wav.read_bytes(), headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 200 and r.json()["custom"] and r.json()["seconds"] >= 11
    assert client.get("/api/music/audio").status_code == 200
    short = tmp_path / "s.wav"
    tone(short, seconds=2)
    assert client.post("/api/music", content=short.read_bytes()).status_code == 400
    assert client.post("/api/music", content=b"isso nao e audio").status_code == 400
    assert client.get("/api/music").json()["custom"] is True  # a anterior continua valendo

    from app import audio
    work = tmp_path / "w"; work.mkdir()
    a, b = work / "a.wav", work / "b.wav"
    tone(a, 1.5); tone(b, 1.5, 330)
    segs = voice.Segments([a, b]); segs.sfx_before = [False, True]
    ogg, mp3 = audio.build_episode(segs, work, [main.S.data_dir / "assets", main.S.assets_dir], tmp_path / "ep")
    assert ogg.exists() and mp3.exists()

    assert client.delete("/api/music").json() == {"custom": False}
    assert client.get("/api/music/audio").status_code == 404


def test_spoken_name_saved_without_emoji():
    client.post("/api/login", json={"password": "senhaPainel1"})
    r = client.put(f"/api/groups/{JID}", json={"spoken_name": "galera do Fênix 🪓"})
    assert r.status_code == 200 and r.json()["spoken_name"] == "galera do Fênix"


def test_intro_variables():
    from app import pipeline
    eff = main.S
    import dataclasses
    eff = dataclasses.replace(eff, intro_text="🎙️ {podcast} do {grupo}!", podcast_name="Papo do Dia")
    assert pipeline.render_intro(eff, {"name": "Grupo X"}) == "🎙️ Papo do Dia do Grupo X!"
    assert pipeline.render_intro(eff, {"name": "Grupo X", "spoken_name": "galera do X"}) == "🎙️ Papo do Dia do galera do X!"


def test_pronunciations():
    from app.voice import apply_pronunciations
    assert apply_pronunciations("O Jool chegou, jool!", "Jool = Djul\nxx") == "O Djul chegou, Djul!"
    assert apply_pronunciations("Joolian", "Jool = Djul") == "Joolian"


def test_verify_script_fallbacks(monkeypatch):
    s = main.S
    sc = script_writer.Script([Turn("A", "x", f"fala {i}") for i in range(8)])
    sc.memory = "m"
    monkeypatch.setattr(script_writer, "_generate", lambda *a, **k: '{"turns":[{"speaker":"A","text":"só uma"}]}')
    assert script_writer.verify_script(sc, "t", s) is sc  # cortou demais: mantém o original
    def boom(*a, **k): raise RuntimeError("x")
    monkeypatch.setattr(script_writer, "_generate", boom)
    assert script_writer.verify_script(sc, "t", s) is sc
    ok = '{"turns":[' + ",".join('{"speaker":"%s","text":"corrigida %d"}' % (s.host_a, i) for i in range(8)) + '],"memory":""}'
    monkeypatch.setattr(script_writer, "_generate", lambda *a, **k: ok)
    out = script_writer.verify_script(sc, "t", s)
    assert out[0].text == "corrigida 0" and out.memory == "m"


def test_fix_names_restores_spelling():
    sc = script_writer.Script([Turn("A", "x", "O Joel pediu ajuda e o Felipe riu. Jool voltou.")])
    out = script_writer.fix_names(sc, ["Jool Silva", "Felipe", "Ian Corleone"], "[10:00] Jool Silva: me ajuda\n[10:01] Felipe: kkk")
    assert out[0].text == "O Jool pediu ajuda e o Felipe riu. Jool voltou."
    # palavra que existe na transcrição nunca é trocada
    sc = script_writer.Script([Turn("A", "x", "O Joel falou")])
    assert script_writer.fix_names(sc, ["Jool"], "Joel: oi Jool")[0].text == "O Joel falou"
    # palavras comuns diferentes não são mexidas
    sc = script_writer.Script([Turn("A", "x", "Sempre fica bom")])
    assert script_writer.fix_names(sc, ["Ian", "Felipe"], "x")[0].text == "Sempre fica bom"


def test_clean_sender():
    from app.textutil import clean_sender
    assert clean_sender("Felipe -") == "Felipe"
    assert clean_sender("Paulo Eugenio 😎") == "Paulo Eugenio"
    assert clean_sender("~ Ana_ 🔥") == "Ana"
    assert clean_sender("Jool") == "Jool"


def test_placar_guard():
    stats = {"total": 89, "ranking": [("Felipe", 20)]}
    ok = script_writer.Script([Turn("A", "x", "Tivemos 89 mensagens e o Felipe mandou bem")])
    lost = script_writer.Script([Turn("A", "x", "Grupo movimentado hoje")])
    assert script_writer._placar_ok(ok, stats) and not script_writer._placar_ok(lost, stats)


def test_orphan_episode_shown_as_error_and_cleaned():
    client.post("/api/login", json={"password": "senhaPainel1"})
    ep = main.db.add_episode("orf@g.us", "Orfão", 0, 1, "manual")  # fica "gerando" sem ninguém rodando
    view = next(e for e in client.get("/api/episodes").json() if e["id"] == ep)
    assert view["status"] == "erro"
    assert main.db.fail_orphans() >= 1
    assert main.db.get_episode(ep)["status"] == "erro"
    assert client.delete(f"/api/episodes/{ep}").status_code == 200


def test_gemini_quota_fails_fast(monkeypatch, tmp_path):
    calls = []
    def quota(s, turns):
        calls.append(1)
        raise RuntimeError("429 RESOURCE_EXHAUSTED quota")
    monkeypatch.setattr(voice, "_gemini_chunk", quota)
    monkeypatch.setattr(voice.time, "sleep", lambda x: None)
    import pytest
    with pytest.raises(RuntimeError):
        voice._with_gemini(main.S, [Turn("A", "x", "oi")], tmp_path)
    assert len(calls) == 1  # cota esgotada: não insiste


def test_split_at_pauses(tmp_path):
    from app import audio
    # 3 falas de 4 s separadas por silêncios de 0,5 s, em um único arquivo
    sr, parts = 24000, []
    for i in range(3):
        parts += [(8000 * math.sin(2 * math.pi * 300 * j / sr)) for j in range(4 * sr)]
        if i < 2:
            parts += [0.0] * (sr // 2)
    p = tmp_path / "all.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(v)) for v in parts))
    total = len(parts) / sr  # 13 s
    segs = audio.split_at_pauses(p, [4.25 / total + 0.03, 8.75 / total - 0.03], tmp_path)  # estimativa um pouco errada
    assert len(segs) == 3
    lens = [wave.open(str(s)).getnframes() / sr for s in segs]
    assert all(3.9 <= l <= 4.9 for l in lens), lens  # cortou dentro dos silêncios, sem partir a fala
    assert audio.split_at_pauses(p, [0.001], tmp_path) == [p]  # corte inválido: devolve inteiro


def test_gemini_one_request_per_episode(monkeypatch, tmp_path):
    calls = []
    def fake(s, turns):
        calls.append(len(turns))
        w = tmp_path / "x.wav"; tone(w, seconds=12)
        return w.read_bytes()
    monkeypatch.setattr(voice, "_gemini_chunk", fake)
    turns = [Turn("A", "x", "primeira parte", True), Turn("B", "x", "reage"), Turn("A", "x", "segunda", True),
             Turn("B", "x", "outra"), Turn("A", "x", "terceira", True)]
    segs = voice._with_gemini(main.S, turns, tmp_path)
    assert calls == [5]  # um pedido só
    assert len(segs) == len(segs.sfx_before) and segs.sfx_before[0] is False


def test_deadline_gives_up(monkeypatch):
    import time as _t
    import pytest
    with pytest.raises(TimeoutError):
        voice._with_deadline(lambda: _t.sleep(5), 0.3)


def test_extenso_and_placar_in_words():
    from app.textutil import extenso, clean_sender
    assert extenso(109) == "cento e nove" and extenso(22) == "vinte e dois" and extenso(100) == "cem"
    assert extenso(1250) == "mil duzentos e cinquenta" or extenso(1250) == "mil e duzentos e cinquenta"
    stats = {"total": 109, "ranking": [("Felipe", 22)]}
    sc = script_writer.Script([Turn("A", "x", "Tivemos cento e nove mensagens e o Felipe liderou")])
    assert script_writer._placar_ok(sc, stats)
    assert clean_sender("Vinicius zawierucha") == "Vinicius Zawierucha"
    assert clean_sender("maria da silva") == "Maria da Silva"


def test_tts_tries_next_model_on_rate_limit(monkeypatch):
    calls = []
    def fake_call(client, model, turns, s):
        calls.append(model)
        if model == "gemini-3.8-flash-tts":
            raise RuntimeError("429 Rate limit exceeded for model (limit: 10 requests per day)")
        return b"ok" * 10
    voice._good_model.clear()
    monkeypatch.setattr(voice, "_gemini_call", fake_call)
    assert voice._gemini_chunk(main.S, [Turn("A", "x", "oi")]) == b"ok" * 10
    assert calls == ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
    voice._good_model.clear()


def test_expand_units_keeps_unit_for_the_model():
    from app.script_writer import expand_units
    assert expand_units("cobrou 10kk por vaga", spell=False) == "cobrou 10 milhões por vaga"
    assert expand_units("2k e 1kk", spell=False) == "2 mil e 1 milhão"
    assert expand_units("kkkk boa") == "kkkk boa"


def test_importa_conversa_exportada(tmp_path):
    import io, time, zipfile
    from app import chatimport
    from app.db import DB
    db = DB(tmp_path / "t.db")
    db.upsert_group("g@g.us", "Grupo", True) if hasattr(db, "upsert_group") else None
    now = int(time.time())
    from datetime import datetime
    from zoneinfo import ZoneInfo
    d = datetime.fromtimestamp(now - 86400, ZoneInfo("America/Sao_Paulo"))  # ontem: não depende da hora do dia
    ds = d.strftime("%d/%m/%Y")
    txt = (f"[{ds} 10:00:00] Jool: oi galera\n"
           f"[{ds} 10:01:00] ~ Felipe: vamos\nsegunda linha\n"
           f"[{ds} 10:02:00] Jool: <Mídia oculta>\n"
           f"[{ds} 10:03:00] Fulano entrou no grupo\n"
           f"{ds} 10:04 - Erik: formato android\n"
           "[01/01/2020 10:00:00] Velho: msg antiga\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("_chat.txt", txt)
    rows = chatimport.parse(txt, "America/Sao_Paulo")
    assert [r[1] for r in rows if r[2] != "msg antiga"][:2] == ["Jool", "Felipe"]
    assert "segunda linha" in rows[1][2] and not any("Mídia" in r[2] for r in rows)
    r = chatimport.import_into(db, "g@g.us", buf.getvalue(), "America/Sao_Paulo", 3)
    assert r["importadas"] == 3
    assert chatimport.import_into(db, "g@g.us", buf.getvalue(), "America/Sao_Paulo", 3)["importadas"] == 0


def test_backfill_recupera_mensagens_que_o_webhook_perdeu(tmp_path):
    from app import sync
    from app.db import DB
    db = DB(tmp_path / "b.db")
    now = int(time.time())
    def rec(i, ts, text):
        return {"key": {"remoteJid": "9@g.us", "fromMe": False, "id": f"X{i}", "participant": "55119@s.whatsapp.net"},
                "pushName": "Ana", "message": {"conversation": text}, "messageTimestamp": ts}
    class E:
        def find_messages(self, jid, since): return [rec(1, now - 100, "oi"), rec(2, now - 90, "tudo bem"), rec(3, now - 99999, "velha")]
    g = {"jid": "9@g.us", "name": "G"}
    db.add_message("X1", "9@g.us", "Ana", "oi", now - 100)  # já existia
    assert sync.backfill(main.S, db, E(), g, now - 3600) == 1
    assert sync.backfill(main.S, db, E(), g, now - 3600) == 0
    class Quebrado:
        def find_messages(self, jid, since): raise RuntimeError("fora do ar")
    assert sync.backfill(main.S, db, Quebrado(), g, now - 3600) == 0  # falha nunca derruba o episódio


def test_alerta_quando_whatsapp_para_de_receber(tmp_path):
    from app.db import DB
    db = DB(tmp_path / "a.db")
    now = int(time.time())
    for i in range(40):
        db.add_message(f"m{i}", "g@g.us", "Ana", "oi", now - 6 * 3600 - i * 60)
    db.add_message("meu", "g@g.us", main.S.owner_name, "[podcast]", now - 60)  # o que EU mando não conta
    last, n = db.last_incoming("g@g.us", main.S.owner_name)
    assert now - last > 5 * 3600 and n == 40


def test_refazer_conexao_desconecta_e_devolve_qr(monkeypatch):
    calls = []
    class E2(FakeEvo):
        def logout(self): calls.append("logout")
        def connect_qr(self): calls.append("qr"); return {"base64": "data:image/png;base64,ZZ", "pairingCode": None}
    monkeypatch.setattr(main, "evo", E2())
    monkeypatch.setattr(main.time, "sleep", lambda x: None)
    client.post("/api/login", json={"password": "senhaPainel1"})
    r = client.post("/api/connect/relink")
    assert r.status_code == 200 and r.json()["base64"] and calls[0] == "logout" and "qr" in calls


def test_watchdog_reinicia_instancia_muda_so_uma_vez(monkeypatch):
    from datetime import datetime as _dt
    class FixedNow(_dt):
        @classmethod
        def now(cls, tz=None): return _dt(2026, 12, 16, 15, 0, tzinfo=tz)
    monkeypatch.setattr(main, "datetime", FixedNow)
    restarts = []
    class E3(FakeEvo):
        def restart(self): restarts.append(1)
    monkeypatch.setattr(main, "evo", E3())
    main._last_restart.clear()
    main.db.save_group("w@g.us", "Mudo", enabled=1)
    now = int(time.time())
    for i in range(40):
        main.db.add_message(f"w{i}", "w@g.us", "Ana", "oi", now - 3 * 3600 - i * 30)
    main._watchdog(); main._watchdog()
    assert len(restarts) == 1  # a segunda chamada respeita o intervalo de 3 h


def test_gemini_503_cai_para_modelo_reserva(monkeypatch):
    usados = []
    class R:  # resposta falsa
        text = "ok"
    class M:
        def generate_content(self, model, contents, config):
            usados.append(model)
            if model == main.S.text_model:
                raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand")
            return R()
    class C:
        def __init__(self, **k): self.models = M()
    monkeypatch.setattr(script_writer.genai, "Client", C)
    monkeypatch.setattr(script_writer.time, "sleep", lambda x: None)
    assert script_writer._generate(main.S, "oi") == "ok"
    assert usados[0] == main.S.text_model and len(usados) == 2
    # erro de verdade (ex.: chave inválida) NÃO troca de modelo
    class M2:
        def generate_content(self, model, contents, config): raise RuntimeError("400 API key not valid")
    class C2:
        def __init__(self, **k): self.models = M2()
    monkeypatch.setattr(script_writer.genai, "Client", C2)
    with pytest.raises(RuntimeError):
        script_writer._generate(main.S, "oi")


def test_numero_sem_nome_vira_nome_conhecido_ou_membro(tmp_path):
    from app import pipeline, sync
    from app.db import DB
    from app.webhook import ParsedMessage
    db = DB(tmp_path / "n.db")
    class Evo:
        def contact_name(self, pid, phone=""): return "Ricardo C" if pid == "181110935937045" else ""
    # com nome de perfil: guarda e usa
    m1 = ParsedMessage("a", "g", "99999999999999", "oi", 1, pid="99999999999999", push="Fulano")
    assert sync.learn_and_resolve(db, Evo(), m1) == "Fulano" and db.get_person("99999999999999") == "Fulano"
    # sem nome, mas já conhecido
    assert sync.learn_and_resolve(db, Evo(), ParsedMessage("b", "g", "99999999999999", "oi", 2, pid="99999999999999")) == "Fulano"
    # sem nome, a Evolution sabe
    assert sync.learn_and_resolve(db, Evo(), ParsedMessage("c", "g", "181110935937045", "x", 3, pid="181110935937045")) == "Ricardo C"
    # ninguém sabe: no roteiro vira "Membro N", nunca o número
    rows = pipeline.clean_rows([("32315921158146", "oi", 1), ("32315921158146", "oi2", 2), ("555555555555555", "e ai", 3)], db, Evo())
    assert [r[0] for r in rows] == ["Membro 1", "Membro 1", "Membro 2"]


def test_ultimo_recurso_telefone_final_e_depois_membro(tmp_path):
    from app import pipeline, sync
    from app.db import DB
    from app.webhook import ParsedMessage
    db = DB(tmp_path / "t.db")
    m = ParsedMessage("a", "g", "181110935937045", "oi", 1, pid="181110935937045", phone="553298703320")
    assert sync.learn_and_resolve(db, None, m) == "181110935937045"  # sem nome ainda
    rows = pipeline.clean_rows([("181110935937045", "oi", 1), ("999999999999999", "yo", 2), ("553298706320", "e", 3)], db, None)
    assert [r[0] for r in rows] == ["número final 3320", "Membro 1", "número final 6320"]


def test_participantes_do_grupo_ligam_identificador_ao_telefone_e_ao_nome(tmp_path):
    from app import pipeline, sync
    from app.db import DB
    db = DB(tmp_path / "p.db")
    class Evo:
        def group_participants(self, jid):
            return [{"id": "181110935937045@lid", "phoneNumber": "553298706320@s.whatsapp.net"},
                    {"id": "32315921158146@lid", "phoneNumber": "553198887777@s.whatsapp.net", "name": "Yan Corleone"}]
        def contact_name(self, pid, phone=""): return "Ricardo C" if phone == "553298706320" else ""
    sync._people_at.clear()
    assert sync.refresh_people(db, Evo(), "g@g.us") == 2
    rows = pipeline.clean_rows([("181110935937045", "oi", 1), ("32315921158146", "e", 2)], db, Evo())
    assert [r[0] for r in rows] == ["Ricardo C", "Yan Corleone"]


def test_contatos_em_massa_simbolos_e_dono(tmp_path):
    from app import pipeline, sync
    from app.db import DB
    from app.textutil import clean_sender
    assert clean_sender("~~") == "" and clean_sender("~ Ana") == "Ana"
    db = DB(tmp_path / "c.db")
    class Evo:
        def group_participants(self, jid): return [{"id": "181110935937045@lid", "phoneNumber": "553298706320@s.whatsapp.net"}]
        def all_contacts(self): return [{"remoteJid": "553298706320@s.whatsapp.net", "pushName": "Jool Adm"}]
    sync._people_at.clear()
    sync.refresh_people(db, Evo(), "g@g.us")
    rows = pipeline.clean_rows([("181110935937045", "oi", 1)], db, None)
    assert rows[0][0] == "Jool Adm"  # achou pelo telefone


def test_aprende_nome_pelas_outras_mensagens_da_mesma_pessoa(tmp_path):
    from app import pipeline, sync
    from app.db import DB
    db = DB(tmp_path / "h.db")
    now = int(time.time())
    def rec(i, text, push=None):
        r = {"key": {"remoteJid": "9@g.us", "fromMe": False, "id": f"H{i}", "participant": "181110935937045@lid",
                     "participantAlt": "553298706320@s.whatsapp.net"},
             "message": {"conversation": text}, "messageTimestamp": now - 100 + i}
        if push: r["pushName"] = push
        return r
    class E:
        # a mensagem NOVA vem sem nome; uma antiga da mesma pessoa tem o nome de perfil
        def find_messages(self, jid, since, max_pages=8, page_size=100): return [rec(2, "sem nome"), rec(1, "oi", "Erik")]
        def group_participants(self, jid): return []
        def all_contacts(self): return []
        def contact_name(self, pid, phone=""): return ""
    sync._people_at.clear()
    assert sync.backfill(main.S, db, E(), {"jid": "9@g.us", "name": "G"}, now - 3600) == 2
    rows = db.messages_between("9@g.us", now - 3600, now + 10)
    assert {r[0] for r in rows} == {"Erik"}  # as duas ficaram com o nome certo


def test_long_ids_never_reach_the_script():
    from app.script_writer import Script, Turn, fix_names
    sc = Script([Turn("Caio", "", "161185945137369 e 268594436923536 fecharam; ~~ vendeu", False),
                 Turn("Bia", "", "76218791657482 anunciou unisus por 100 reais", False)])
    fix_names(sc, ["Jool"], "x")
    assert "1611" not in sc[0].text and "7621" not in sc[1].text and "~" not in sc[0].text
    assert "100 reais" in sc[1].text


def test_number_is_never_stored_as_name(tmp_path):
    from app.db import DB
    db = DB(tmp_path / "p.db")
    db.set_person("161185945137369", "161185945137369")
    assert db.get_person("161185945137369") == ""
    db.set_person("tel:161185945137369", "554396267276")
    assert db.get_person("tel:161185945137369") == "554396267276"
    db.set_person("161185945137369", "Erik")
    assert db.get_person("161185945137369") == "Erik"


def test_nickname_wins_and_people_list(tmp_path):
    from app.db import DB
    from app.pipeline import clean_rows
    db = DB(tmp_path / "n.db")
    rows = [("-", "oi", 1), ("161185945137369", "fala", 2)]
    assert [r[0] for r in clean_rows(rows, db)] == ["Membro 1", "Membro 2"]
    db.set_nickname("-", "Dei de Costa")
    db.set_nickname("161185945137369", "Erik")
    assert [r[0] for r in clean_rows(rows, db)] == ["Dei de Costa", "Erik"]
    db.set_person("161185945137369", "Outro Nome")  # aprendizado automático não vence o apelido manual
    assert db.get_person("161185945137369") == "Erik"
    db.set_nickname("-", "")
    assert db.list_nicknames() == {"161185945137369": "Erik"}


def test_groups_never_share_names_intro_or_pronunciations(tmp_path):
    """Cada grupo é um podcast independente: nada do grupo A (nome, abertura, pronúncia) aparece no B."""
    from app import pipeline
    from app.config import get_settings
    s = get_settings()
    a = {"jid": "a@g.us", "name": "WYD FENIX 🪓", "podcast_name": "PODCAST FÊNIX", "pronunciations": "Jool=Djul",
         "intro_text": "Fênix especial {podcast}", "spoken_name": ""}
    b = {"jid": "b@g.us", "name": "DTunnel Oficial", "podcast_name": "", "pronunciations": "", "intro_text": "",
         "spoken_name": ""}
    ea, eb = pipeline.effective_settings(s, a), pipeline.effective_settings(s, b)
    assert ea.podcast_name == "PODCAST FÊNIX" and ea.pronunciations == "Jool=Djul"
    assert eb.podcast_name == "Podcast DTunnel Oficial" and eb.pronunciations == ""
    blob = " ".join([eb.podcast_name, eb.intro_text, pipeline.render_intro(eb, b), eb.pronunciations]).lower()
    assert "fênix" not in blob and "fenix" not in blob and "wyd" not in blob
    import app.script_writer as sw
    assert "wyd" not in sw.PROMPT.lower() and "fenix" not in sw.PROMPT.lower()


def test_rate_drop_detects_deaf_session():
    import time as _t
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.rate import rate_drop
    tz = "America/Sao_Paulo"
    z = ZoneInfo(tz)
    now = datetime(2026, 12, 23, 16, 0, tzinfo=z).timestamp()
    hist = []
    for d in range(1, 7):  # 6 dias normais: 20 msgs/h entre 9h e 23h
        day = now - d * 86400
        base = datetime.fromtimestamp(day, z).replace(hour=9, minute=0, second=0).timestamp()
        hist += [int(base + h * 3600 + i * 120) for h in range(14) for i in range(20)]
    surda = hist + [int(now - 3000 + i * 400) for i in range(5)]       # só 5 msgs nas últimas 2 h
    normal = hist + [int(now - 7000 + i * 170) for i in range(40)]      # ritmo normal
    drop, recent, base_ = rate_drop(surda, tz, now)
    assert drop and recent == 5 and base_ > 30
    assert not rate_drop(normal, tz, now)[0]
    assert not rate_drop(surda, tz, datetime(2026, 12, 23, 10, 0, tzinfo=z).timestamp())[0]  # janela fora do horário ativo
    assert not rate_drop([int(now - i * 60) for i in range(5)], tz, now)[0]  # grupo pouco movimentado: não alarma


def test_efeitos_de_piada(tmp_path):
    import numpy as np
    from app import audio, jingle, voice
    from app.script_writer import Turn

    for nome, mk in jingle.SFX_MAKERS.items():
        x = audio._read(mk(tmp_path / f"{nome}.wav"))
        assert 1.0 < len(x) / audio.RATE < 3.5 and 0.3 < float(np.abs(x).max()) <= 1.0

    # fala sintética em 3 trechos; efeito só antes do 2º
    segs = voice.Segments()
    for i in range(3):
        p = tmp_path / f"s{i}.wav"
        import wave
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(audio.RATE)
            w.writeframes((np.ones(audio.RATE) * 3000).astype("<i2").tobytes())
        segs.append(p)
    segs.sfx_before = [False] * 3
    segs.sfx_names = ["", "rimshot", ""]
    eff = {"rimshot": np.ones(audio.RATE, dtype="float32") * 0.5}
    com = audio._assemble_speech(segs, [False] * 3, None, segs.sfx_names, eff)
    sem = audio._assemble_speech(segs, [False] * 3, None)
    assert len(com) > len(sem) + audio.RATE

    # parse: só aceita efeitos conhecidos
    t = Turn("Caio", "", "oi", False, "rimshot")
    assert t.sfx == "rimshot" and Turn("Bia", "", "oi").sfx == ""


def test_corte_informa_quais_posicoes_viraram_corte(tmp_path):
    import numpy as np, wave
    from app import audio
    r = audio.RATE
    x = np.concatenate([np.ones(r * 5) * 0.3, np.zeros(r // 2), np.ones(r * 5) * 0.3]).astype("float32")
    p = tmp_path / "a.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(r)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    kept: list[int] = []
    segs = audio.split_at_pauses(p, [0.01, 0.5, 0.99], tmp_path, kept=kept)  # 1ª e 3ª ficam perto demais das pontas
    assert kept == [1] and len(segs) == 2


def test_revisao_segura_o_envio_e_aprovar_envia(monkeypatch, tmp_path):
    client.post("/api/login", json={"password": "senhaPainel1"})
    # automático com revisão: não envia, avisa o dono e deixa "revisar"
    monkeypatch.setattr(main, "RETRY_WAIT", 0)
    monkeypatch.setattr(fake, "owner_jid", lambda: "5511900@s.whatsapp.net", raising=False)
    monkeypatch.setattr(pipeline, "run_episode", lambda *a, **k: {"status": "revisar", "episodio": 1})
    fake.sent.clear()
    main._auto_job(JID)
    assert len(fake.sent) == 1 and "esperando você" in fake.sent[0][2]

    # aprovar: dispara o envio do episódio guardado
    ogg = tmp_path / "e.ogg"; ogg.write_bytes(b"x"); mp3 = tmp_path / "e.mp3"; mp3.write_bytes(b"x")
    ep = main.db.add_episode(JID, "G", 0, int(time.time()), "auto")
    main.db.update_episode(ep, status="revisar", ogg_path=str(ogg), mp3_path=str(mp3))
    called = []
    monkeypatch.setattr(pipeline, "send_episode", lambda s, db, evo, i: called.append(i))
    assert client.post(f"/api/episodes/{ep}/send").status_code == 200 and called == [ep]
    assert "groups" in client.get("/api/status").json()


def test_sons_de_efeito_enviar_e_remover(tmp_path):
    import subprocess
    client.post("/api/login", json={"password": "senhaPainel1"})
    wav = tmp_path / "t.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=440:d=1", str(wav)], check=True)
    lst = {x["name"]: x for x in client.get("/api/sfx").json()}
    assert set(lst) == {"rimshot", "trombone", "socorro"} and not lst["socorro"]["custom"]
    r = client.post("/api/sfx/socorro", content=wav.read_bytes(), headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 200
    assert {x["name"]: x for x in client.get("/api/sfx").json()}["socorro"]["custom"]
    assert client.get("/api/sfx/socorro/audio").status_code == 200
    assert client.delete("/api/sfx/socorro").status_code == 200
    assert client.post("/api/sfx/xpto", content=b"1").status_code == 404


def test_grupos_ligados_abrem_rapido_sem_consultar_a_evolution(monkeypatch):
    client.post("/api/login", json={"password": "senhaPainel1"})
    def boom(*a, **k): raise AssertionError("não pode chamar a Evolution")
    monkeypatch.setattr(main, "_wa_groups", boom)
    d = client.get("/api/groups/saved").json()
    assert d["voices"] and d["defaults"]["time"]
    assert all(g["enabled"] for g in d["groups"])


def test_enviar_na_mao_pula_o_automatico_de_hoje(monkeypatch, tmp_path):
    client.post("/api/login", json={"password": "senhaPainel1"})
    ogg = tmp_path / "m.ogg"; ogg.write_bytes(b"x"); mp3 = tmp_path / "m.mp3"; mp3.write_bytes(b"x")
    (tmp_path / "roteiro.json").write_text("{}")
    main.db.save_group(JID, skip_date="", skip_days="")
    ep = main.db.add_episode(JID, "G", 0, int(time.time()), "manual")
    main.db.update_episode(ep, status="gerado", ogg_path=str(ogg), mp3_path=str(mp3))
    assert client.post(f"/api/episodes/{ep}/send").status_code == 200
    assert main.skipped_today(main.db.get_group(JID), datetime.now(ZoneInfo(main.S.tz)))
    # episódio automático aprovado NÃO mexe na pausa
    main.db.save_group(JID, skip_date="")
    ep2 = main.db.add_episode(JID, "G", 0, int(time.time()), "auto")
    main.db.update_episode(ep2, status="revisar", ogg_path=str(ogg), mp3_path=str(mp3))
    assert client.post(f"/api/episodes/{ep2}/send").status_code == 200
    assert not main.skipped_today(main.db.get_group(JID), datetime.now(ZoneInfo(main.S.tz)))


def test_reinicio_no_meio_do_automatico_refaz_o_episodio_do_dia():
    main.db.save_group(JID, last_auto_date="2026-12-23")
    ep = main.db.add_episode(JID, "G", 0, int(time.time()), "auto")  # nasce "gerando"
    assert main.db.fail_orphans() >= 1
    assert (main.db.get_group(JID).get("last_auto_date") or "") == ""  # volta a dever o de hoje
    assert main.db.get_episode(ep)["status"] == "erro"


def test_waha_le_mensagem_de_grupo():
    from app.waha import parse_waha
    p = {"event": "message", "session": "optacast", "payload": {
        "id": "false_1203@g.us_ABC123_5551999@lid", "timestamp": 1766600000, "from": "1203@g.us",
        "fromMe": False, "participant": "5551999@lid", "body": "oi galera",
        "_data": {"Info": {"PushName": "Maria"}}}}
    (m,) = parse_waha(p)
    assert m.group_jid == "1203@g.us" and m.text == "oi galera" and m.push == "Maria" and m.msg_id == "ABC123"
    assert parse_waha({"event": "message", "payload": {"from": "5551@c.us", "body": "x", "id": "a"}}) == []
    assert parse_waha({"event": "session.status", "payload": {}}) == []


def test_comparar_motores(tmp_path):
    import time
    from app.db import DB
    d = DB(tmp_path / "x.db")
    t = int(time.time()) - 3600
    d.mark_seen("a", "evo", "g", t); d.mark_seen("a", "waha", "g", t)
    d.mark_seen("b", "waha", "g", t)
    c = d.engine_compare(t - 10)
    assert c["evo"] == 1 and c["waha"] == 2 and c["evo_perdeu"] == 1 and c["waha_perdeu"] == 0


def test_gerar_com_data_inicial():
    import inspect
    from app import pipeline
    assert "custom_start" in inspect.signature(pipeline._run).parameters
    assert "start" in inspect.signature(pipeline.run_episode).parameters


def test_polish_numeros_e_frases_de_locutor():
    from app.script_writer import polish, Script, Turn
    s = Script([Turn("Caio", "x", "Passando para o restante dos acontecimentos."),
                Turn("Bia", "x", "Foram 398 mensagens, 1 pessoa e 50%. Ligue 55 93 8420-3648 às 19:30."),
                Turn("Caio", "x", "Segunda fala normal"), Turn("Bia", "x", "Terceira fala normal")])
    out = polish(s)
    assert len(out) == 3
    t = out[0].text
    assert "trezentas e noventa e oito mensagens" in t and "uma pessoa" in t and "cinquenta por cento" in t
    assert "55 93 8420-3648" in t and "19:30" in t


def test_proximo_episodio_real():
    tz = ZoneInfo("America/Sao_Paulo")
    g = {"enabled": 1, "post_hour": 18, "post_minute": 0, "skip_days": "4", "skip_date": "2026-12-24", "last_auto_date": ""}
    n = schedule.next_run(g, datetime(2026, 12, 24, 12, 0, tzinfo=tz))  # quinta pausada, sexta sem episódio
    assert n.strftime("%Y-%m-%d %H:%M") == "2026-12-26 18:00"
    assert schedule.next_run({**g, "skip_days": "0,1,2,3,4,5,6"}, datetime(2026, 12, 24, 12, 0, tzinfo=tz)) is None


def test_erro_vira_frase_simples():
    from app.human import explain
    assert "cota" in explain("Error code: 429 - {'error'...}")
    assert "desconectado" in explain("Falha ao enviar: Client error '400 Bad Request' for url 'https://x'")
    assert explain("Humor aplicado, mas o placar ficou diferente do padrão.") == ""


def _ep_auto(age, **kw):
    e = main.db.add_episode(JID, "Galera", 1, 2, "auto")
    main.db.update_episode(e, status="gerado", error="Falha ao enviar: 400", **kw)
    main.db._c.execute("UPDATE episodes SET created_at=? WHERE id=?", (int(time.time()) - age, e)); main.db._c.commit()
    return e


def test_envia_pendente_quando_whatsapp_volta(monkeypatch):
    sent = []
    monkeypatch.setattr(main.pipeline, "send_episode", lambda s, d, ev, i: sent.append(i))
    main.db.save_group(JID, "Galera", enabled=1, skip_date="")
    main.db._c.execute("UPDATE episodes SET created_at=created_at-90000"); main.db._c.commit()
    monkeypatch.setattr(main, "PENDING_HOURS", 5)
    e = _ep_auto(60)
    main._deliver_pending({"OptaCast"}); assert sent == []  # muito recente: a tentativa normal ainda roda
    main.db._c.execute("UPDATE episodes SET created_at=? WHERE id=?", (int(time.time()) - 2400, e)); main.db._c.commit()
    main._deliver_pending(set()); assert sent == []  # ainda desconectado
    if datetime.fromtimestamp(time.time() - 2400, ZoneInfo(main.S.tz)).date() == datetime.now(ZoneInfo(main.S.tz)).date():
        main._deliver_pending({"OptaCast"}); assert sent == [e]


def test_tela_e_arquivos_abrem():
    t = client.get("/").text
    assert "{{v}}" not in t and "app.js?v=" in t
    for f in ("app.css", "app.js", "fonts/onest.woff2", "fonts/bricolage.woff2"):
        assert client.get("/static/" + f).status_code == 200


def test_contagem_por_periodo():
    r = client.get(f"/api/groups/{JID}/count", params={"since": "2020-01-01T00:00"})
    assert r.status_code == 200 and isinstance(r.json()["count"], int)
    assert client.get(f"/api/groups/{JID}/count", params={"since": "xx"}).status_code == 400


def _waha_audio(mid="RESERVA-AUD1", url="http://localhost:3000/api/files/optacast/x.oga", mt="audio/ogg; codecs=opus", kind="ptt", me=False, push="Maria"):
    return {"event": "message", "payload": {"id": f"false_{JID}_{mid}_99@lid", "timestamp": int(time.time()), "from": JID, "fromMe": me,
            "participant": "99887766554433@lid", "body": "", "hasMedia": True, "media": {"url": url, "mimetype": mt},
            "_data": {"Info": {"Chat": JID, "ID": mid, "PushName": push, "MediaType": kind}}}}


def test_audio_da_conexao_reserva_e_transcrito_uma_vez(monkeypatch):
    from app import media, waha
    (m,) = waha.parse_waha(_waha_audio())
    assert m.media == "audio" and m.sender == "Maria"
    main.db.add_message(m.msg_id, JID, m.sender, m.text, m.ts)
    calls = []

    class R:
        content = b"som"
        def raise_for_status(self): pass
    monkeypatch.setattr(waha.httpx, "get", lambda u, **k: calls.append(u) or R())
    monkeypatch.setattr(media, "_allow_today", lambda n: True)
    monkeypatch.setattr(media, "understand", lambda *a: "vou subir a atualização hoje")
    src = waha.WahaMedia(main.S, _waha_audio())
    media.process(main.S, main.db, src, m); media.process(main.S, main.db, src, m)
    assert calls == [main.S.waha_url.rstrip("/") + "/api/files/optacast/x.oga"]
    row = main.db._c.execute("SELECT text FROM messages WHERE id=?", (m.msg_id,)).fetchone()
    assert row["text"] == "[áudio] vou subir a atualização hoje"
    assert waha.WahaMedia(main.S, _waha_audio(url="http://mau.site/roubo")).media_base64("x") == (b"", "")


def test_reserva_ignora_figurinha_e_marca_dono():
    from app.waha import parse_waha
    assert parse_waha(_waha_audio(mt="image/webp", kind="sticker")) == []
    assert parse_waha(_waha_audio(me=True), "Dono")[0].sender == "Dono"
    assert parse_waha(_waha_audio(push="+55 93 8420-3648"))[0].push == ""


def test_telefone_formatado_nunca_e_lido():
    a, b = main.pipeline.clean_rows([("+55 93 8420-0001", "oi", 1), ("559384200001", "oi", 2)], main.db, None)
    assert a[0] == b[0] == "número final 0001"
    main.db.set_nickname("559384200001", "Zeca")
    assert main.pipeline.clean_rows([("55 93 8420-0001", "oi", 1)], main.db, None)[0][0] == "Zeca"


def test_importar_nao_repete_o_que_ja_chegou():
    from app import chatimport
    g, t = "imp@g.us", int(time.time()) - 3600
    main.db.add_message("vivo1", g, "Ana", "Bom  dia pessoal", t)
    ln = lambda ts, x: datetime.fromtimestamp(ts, ZoneInfo(main.S.tz)).strftime("[%d/%m/%Y %H:%M:%S] ") + x
    txt = "\n".join([ln(t + 1, "Ana: Bom dia pessoal"), ln(t + 20, "Ana: Bom dia pessoal"), ln(t + 30, "Beto: opa")])
    assert chatimport.import_into(main.db, g, txt.encode(), main.S.tz)["importadas"] == 2  # a 1ª já existia


def test_mesma_pessoa_por_telefone_e_nome_e_uma_so(tmp_path):
    from app.db import DB
    d, t = DB(tmp_path / "p.db"), int(time.time()) - 7200
    d.set_person("tel:236482828282828", "559384203648"); d.set_person("236482828282828", "Glê - GD 🚀")
    rows = [("+55 93 8420-3648", "a", 1), ("55 93 98420-3648", "b", 2), ("236482828282828", "c", 3), ("Glê - GD 🚀", "d", 4)]
    assert {r[0] for r in main.pipeline.clean_rows(rows, d, None)} == {"Glê - GD"}
    # já importadas antes: repetidas somem, e quem só tinha telefone ou nome da agenda ganha o nome do perfil
    for i, x in enumerate(["subi a base nova agora", "testem aí por favor"]):
        d.add_message(f"v{i}", "g", "Lucas VPN", x, t + i * 100)
        d.add_message(f"imp-{i}", "g", "Lucas da Loja", x, t + i * 100 + 1)
    d.add_message("imp-9", "g", "Lucas da Loja", "essa só veio no arquivo", t + 900)
    d.add_message("imp-x", "outro", "Lucas da Loja", "subi a base nova agora", t)  # outro grupo: intocado
    assert d.reconcile_imported() == (2, 1) and d.reconcile_imported() == (0, 0)
    assert [r[0] for r in d.messages_between("g", 0, t + 9999)] == ["Lucas VPN"] * 3
    assert d.messages_between("outro", 0, t + 9999)[0][0] == "Lucas da Loja"


def test_ordem_dos_nomes(monkeypatch):
    from app import sync
    from app.webhook import ParsedMessage
    d, g, pid, tel = main.db, "ordem@g.us", "77000000000001", "559384207777"
    t = int(time.time()) - 500
    who = lambda evo=None, j=g: main.pipeline.clean_rows(d.messages_between(j, 0, t + 999), d, evo, j)[0][0]

    class Evo:
        def contact_name(self, *a): return ""
    m = ParsedMessage("ord1", g, pid, "oi", t, pid=pid, phone=tel, tag="Moderador Zé")
    d.add_message("ord1", g, sync.learn_and_resolve(d, None, m), "oi", t, pid)
    d.add_message("ord2", "outro-ordem@g.us", pid, "oi", t, pid)
    assert who() == "Moderador Zé" and who(j="outro-ordem@g.us") == "número final 7777"  # etiqueta só no grupo dela
    monkeypatch.setattr(sync, "contact_lookup", lambda p, f: "Zé da Agenda" if f == tel else "")
    assert who(Evo()) == "Zé da Agenda" and who() == "Zé da Agenda"  # contato salvo vence etiqueta
    d.add_message("ord3", g, sync.learn_and_resolve(d, None, ParsedMessage("ord3", g, "Zé Perfil", "x", t + 1, pid=pid, push="Zé Perfil")), "x", t + 1, pid)
    assert {r[0] for r in main.pipeline.clean_rows(d.messages_between(g, 0, t + 99), d, None, g)} == {"Zé Perfil"}
    d.add_message("imp-ord", g, "Zé Perfil", "importada", t + 2)  # importada: sem identificador
    d.set_nickname(pid, "Zezão")
    assert {r[0] for r in main.pipeline.clean_rows(d.messages_between(g, 0, t + 99), d, None, g)} == {"Zezão"}
    d.set_nickname(pid, "")


def test_etiqueta_na_mensagem():
    from app.waha import parse_waha
    p = _waha_audio(mid="TAG1")
    p["payload"]["_data"]["Message"] = {"extendedTextMessage": {"contextInfo": {"memberLabel": {"label": "Suporte"},
        "quotedMessage": {"contextInfo": {"memberLabel": {"label": "Outro"}}}}}}
    assert parse_waha(p)[0].tag == "Suporte"
    del p["payload"]["_data"]["Message"]["extendedTextMessage"]["contextInfo"]["memberLabel"]
    assert parse_waha(p)[0].tag == ""


def test_fala_so_o_primeiro_nome():
    from app.textutil import spoken_names
    n = ["Glemison - GD Tecnologia", "Dann Nogueira VPN e Streaming", "Dona Lu", "Grupo Bnsc", "número final 7766", "Membro 2",
         "Lucas VPN", "Lucas da Silva", "Rafa do Suporte", "I9NET VPN", "Osvaldo"]
    s = spoken_names(n, {"Rafa do Suporte"})
    assert list(s.values()) == ["Glemison", "Dann", "Dona Lu", "Grupo Bnsc", "número final 7766", "Membro 2",
                                "Lucas VPN", "Lucas da Silva", "Rafa do Suporte", "I9NET", "Osvaldo"]
    assert spoken_names(["Ana", "Ana Paula"]) == {"Ana": "Ana", "Ana Paula": "Ana Paula"}
    assert len(set(spoken_names(["João P.", "João P. Lima", "João"]).values())) == 3


def test_resumao_da_semana_segue_a_regra_dos_nomes():
    from dataclasses import replace
    g, end, now = "sem@g.us", int(time.time()), datetime.now(ZoneInfo(main.S.tz))
    for i in range(40):
        main.db.add_message(f"sem{i}", g, ["+55 93 8420-9191", "Bruno - Loja X", "Eu"][i % 3], "oi", end - 3600 - i * 12000)
    w = main.pipeline._weekly(replace(main.S, weekly_day=now.weekday()), main.db, g, now, end, "Dono Silva")
    assert {x[0] for x in w["ranking"]} == {"número final 9191", "Bruno", "Dono"}


def test_gerar_para_ouvir_na_hora_nao_perde_o_automatico(monkeypatch):
    import asyncio
    ran, busy = [], [True]
    monkeypatch.setattr(main, "is_due", lambda g, n: g["jid"] == JID and g["last_auto_date"] != n.strftime("%Y-%m-%d"))
    monkeypatch.setattr(main, "_auto_job", lambda j: ran.append(j))
    monkeypatch.setattr(main.pipeline, "is_running", lambda j: busy[0])
    main.db.save_group(JID, "Galera", enabled=1)
    main.db.set_last_auto(JID, "")
    asyncio.run(main._tick()); assert ran == []
    busy[0] = False
    asyncio.run(main._tick()); time.sleep(0.2); assert ran == [JID]
    asyncio.run(main._tick()); time.sleep(0.2); assert ran == [JID]


def test_som_novo_pelo_painel(tmp_path):
    from app import sounds
    import subprocess
    wav = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", str(wav)], check=True)
    assert client.post("/api/sfx", json={"label": "Vaia"}).status_code == 400
    n = client.post("/api/sfx", json={"label": "Vaia da Torcida!", "when": "alguém passou vergonha"}).json()["name"]
    assert n == "x_vaia_da_torcida" and n not in sounds.for_today(main.S.data_dir, set())  # sem arquivo ainda não toca
    assert client.post("/api/sfx/" + n, content=wav.read_bytes()).status_code == 200
    assert sounds.for_today(main.S.data_dir, set())[n] == "alguém passou vergonha"
    assert pipeline.sfx_today([], {}, main.S.data_dir) == {} and n in pipeline.sfx_today([[{"sfx": "rimshot"}]], {"sfx_mode": "sim"}, main.S.data_dir)
    from app import audio, voice, script_writer as sw
    assert "alguém passou vergonha" in sw.sfx_rule({n: "alguém passou vergonha"}) and sw._sfx_name("X_Vaia_da_torcida") == n and sw._sfx_name("../x") == ""
    segs = voice.Segments([wav, wav]); segs.sfx_before = [False, False]; segs.sfx_names = ["", n]
    (tmp_path / "w").mkdir()
    a = audio.build_episode(segs, tmp_path / "w", [main.S.data_dir / "assets", main.S.assets_dir], tmp_path / "ep", False, 0.1)
    assert a[1].exists()
    assert client.delete("/api/sfx/" + n).status_code == 200 and n not in [x["name"] for x in client.get("/api/sfx").json()]

def test_perfil_so_com_simbolo_ganha_nome():
    from app import sync
    from app.webhook import ParsedMessage
    g, t = "simb@g.us", int(time.time()) - 50
    for i, (pid, tel) in enumerate([("66000000000001", "5551999994444"), ("66000000000002", "")]):
        m = ParsedMessage(f"sb{i}", g, "🔥", "oi", t, pid=pid, phone=tel, push="")
        main.db.set_person(pid, "༒")
        main.db.add_message(m.msg_id, g, "༒", "oi", t + i, pid)
        if tel: main.db.set_person("tel:" + pid, tel)
    names = [r[0] for r in main.pipeline.clean_rows(main.db.messages_between(g, 0, t + 99), main.db, None, g)]
    assert names == ["número final 4444", "Membro 1"]


def test_liga_e_desliga_sons_por_grupo():
    from urllib.parse import quote
    u = "/api/groups/" + quote(JID, safe="")
    assert client.put(u, json={"sfx_on": False}).json()["sfx_on"] is False
    assert client.put(u, json={"tone": "zoeira"}).json()["sfx_on"] is False
    assert client.put(u, json={"sfx_on": True}).json()["sfx_on"] is True


def test_ideias_do_retoque_nao_vao_para_o_audio():
    from app import script_writer as sw
    raw = '{"ideias":["remate A","remate B"],"turns":[{"speaker":"Caio","text":"oi"},{"speaker":"Bia","text":"fala"}],"memory":"m"}'
    out = sw._parse(raw, main.S)
    assert [t.text for t in out] == ["oi", "fala"] and out.memory == "m"


def test_nome_so_com_emoji_vindo_da_evolution():
    class Evo:
        def contact_name(self, *a): return "🔥🔥"
    main.db.set_person("tel:66000000000009", "5551999991205")
    rows = main.pipeline.clean_rows([("66000000000009", "oi", 1)], main.db, Evo(), "x@g.us")
    assert rows[0][0] == "número final 1205"


def test_avisa_quando_a_ia_reserva_escreveu(monkeypatch):
    import dataclasses, json as _j
    from app import script_writer as sw
    from app.human import explain
    def gen(s, prompt, json_mode=False, **k):
        sw._used.model = "reserva-lite" if "roteirista de HUMOR" in prompt else s.text_model
        return _j.dumps({"turns": [{"speaker": "Caio", "text": f"Total de 5 mensagens Ana {i}"} for i in range(8)]})
    monkeypatch.setattr(sw, "_generate", gen)
    out = sw.write_script("[10:00] Ana: oi", dataclasses.replace(main.S, tone="zoeira"), "G", {"total": 5, "ranking": [("Ana", 5)]})
    assert out.model == "reserva-lite" and "reserva" in explain(out.warn)


def test_ritmo_da_fala_por_grupo():
    from urllib.parse import quote
    u = "/api/groups/" + quote(JID, safe="")
    base = main.S.voice_speed
    speed = lambda: pipeline.effective_settings(main.S, main.db.get_group(JID)).voice_speed
    assert client.put(u, json={"pace": "rapido"}).json()["pace"] == "rapido" and speed() == 1.15
    assert client.put(u, json={"pace": ""}).json()["pace"] == "" and speed() == base
    assert client.put(u, json={"pace": "voando"}).status_code == 400


def test_respiro_ao_trocar_de_assunto():
    from app.script_writer import polish, Script, Turn
    out = polish(Script([Turn("Caio", "", "Salve!", True), Turn("Bia", "", "Mentira."), Turn("Caio", "", "Outra história", True),
                         Turn("Bia", "", "<laugh> Que isso", True)]))
    assert [t.text for t in out] == ["Salve!", "Mentira.", "<short pause> Outra história", "<laugh> Que isso"]


def test_numero_final_falado_digito_por_digito():
    from app.script_writer import _words
    assert _words("o número final mil duzentos e cinco mandou") == "o número final um dois zero cinco mandou"
    assert _words("número final três mil trezentos e oitenta e sete e o Zé") == "número final três três oito sete e o Zé"
    assert _words("número final 8926.") == "número final oito nove dois seis."
    assert _words("foram duas mil trezentas e trinta mensagens") == "foram duas mil trezentas e trinta mensagens"


def test_episodio_modelo_guia_so_o_mesmo_grupo(monkeypatch):
    import json as _j
    from app import script_writer as sw
    def ep(j, txt):
        d = main.S.data_dir / ("modelo" + j[:4]); d.mkdir(exist_ok=True); (d / "a.mp3").write_bytes(b"x")
        (d / "roteiro.json").write_text(_j.dumps({"turns": [{"speaker": "Caio", "text": txt}]}))
        e = main.db.add_episode(j, "G", 0, 1, "manual"); main.db.update_episode(e, status="gerado", mp3_path=str(d / "a.mp3")); return e
    a, b = ep("mod1@g.us", "piada do um"), ep("mod2@g.us", "piada do dois")
    assert client.post(f"/api/episodes/{a}/like?on=true").json()["liked"] and client.post(f"/api/episodes/{b}/like").status_code == 200
    mine = [pipeline._brief(p) for p in pipeline._past_scripts(main.db, "mod1@g.us", 2, "liked")]
    assert mine == ["Caio: piada do um"]
    client.post(f"/api/episodes/{a}/like?on=false")
    assert pipeline._past_scripts(main.db, "mod1@g.us", 2, "liked") == []


def test_data_falada_e_termo_censurado():
    from app.textutil import for_script as f
    assert f("pista dia 01/01 as 00:00, era 28/12/2026") == "pista dia primeiro de janeiro as meia-noite, era 28 de dezembro"
    assert f("ganhei 3/10 e 50/60, 10:00") == "ganhei 3/10 e 50/60, 10:00"
    assert f("que baitolagem kkk") == "que [censurado] kkk" and f("o bicho pegou, viagem boa") == "o bicho pegou, viagem boa"
    assert "[censurado]" in pipeline.format_transcript([("Ana", "seu viado", 1)], main.S.tz)


def test_episodio_nunca_passa_de_tres_minutos(monkeypatch):
    import json as _j
    from app import script_writer as sw
    long = lambda: sw.Script([sw.Turn("Caio" if i % 2 else "Bia", "", f"fala{i} " + "palavra " * 39) for i in range(17)])  # 680
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sem cota")))
    out = sw.fit_length(long(), main.S, 440)
    assert sw.count_words(out) <= 520 and out[0].text.startswith("fala0") and out[-1].text.startswith("fala16")
    ok = _j.dumps({"turns": [{"speaker": "Caio", "text": "curta " * 45} for _ in range(10)]})
    calls = []
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: calls.append(1) or ok)
    assert sw.count_words(sw.fit_length(long(), main.S, 440)) == 450 and calls == [1]
    small = sw.Script([sw.Turn("Caio", "", "oi")] * 8)
    assert sw.fit_length(small, main.S, 500) is small and calls == [1]  # no tamanho certo não gasta cota


def test_segunda_chave_entra_antes_da_ia_mais_fraca(monkeypatch):
    import dataclasses
    from app import script_writer as sw
    log = []
    class C:
        def __init__(self, api_key, **k):
            self.k, self.models = api_key, self
        def generate_content(self, model, **k):
            log.append((self.k, model))
            if self.k == "k1":
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return type("R", (), {"text": "ok"})()
    monkeypatch.setattr(sw.genai, "Client", C); monkeypatch.setattr(sw.time, "sleep", lambda x: None)
    s = dataclasses.replace(main.S, gemini_api_key="k1", gemini_api_key_2="k2", text_model="forte", text_fallbacks="fraco")
    assert sw._generate(s, "oi") == "ok" and log == [("k1", "forte"), ("k2", "forte")] and sw._used.model == "forte"
    log.clear(); s1 = dataclasses.replace(s, gemini_api_key_2="")
    with pytest.raises(RuntimeError): sw._generate(s1, "oi")
    assert log == [("k1", "forte"), ("k1", "fraco")]


def test_midia_nao_gasta_a_cota_da_ia_principal(monkeypatch):
    import dataclasses
    from google import genai
    from app import media
    used = []
    class C:
        def __init__(self, api_key, **k): self.models = self
        def generate_content(self, model, **k):
            used.append(model); return type("R", (), {"text": "um gato"})()
    monkeypatch.setattr(genai, "Client", C)
    s = dataclasses.replace(main.S, text_model="forte", text_fallbacks="medio,leve-lite")
    assert media.understand(s, "image", b"x", "image/jpeg") == "um gato" and used == ["leve-lite"]


def test_notas_usam_a_ia_leve_primeiro(monkeypatch):
    import dataclasses
    from app import script_writer as sw
    used = []
    class C:
        def __init__(self, api_key, **k): self.models = self
        def generate_content(self, model, **k):
            used.append(model); return type("R", (), {"text": "nota"})()
    monkeypatch.setattr(sw.genai, "Client", C)
    s = dataclasses.replace(main.S, text_model="forte", text_fallbacks="medio,leve-lite")
    sw._generate(s, "x", light=True); sw._generate(s, "x")
    assert used == ["leve-lite", "forte"]


def test_ninguem_fala_duas_vezes_seguidas():
    from app.script_writer import polish, Script, Turn
    mk = lambda *w: polish(Script([Turn(a, "", b) for a, b in w]))
    assert [t.speaker for t in mk(("Caio", "abre"), ("Bia", "placar"), ("Bia", "conta"), ("Caio", "zoa"), ("Bia", "fecha"))] == ["Caio", "Bia", "Caio", "Bia", "Caio"]
    assert [t.speaker for t in mk(("Caio", "abre"), ("Bia", "oi Caio"), ("Bia", "conta"))] == ["Caio", "Bia", "Bia"]


def test_chaves_pelo_painel(monkeypatch):
    import os, stat
    from app import keys
    from app.textutil import gemini_keys
    env = main.S.gemini_api_key
    nova = "AQ." + "x" * 40 + "WXYZ"
    monkeypatch.setattr(keys, "check", lambda k: "O Google não aceitou" if "ruim" in k else "")
    try:
        assert gemini_keys(main.S) == [env]
        assert client.put("/api/keys/2", json={"key": "curta"}).status_code == 400
        assert client.put("/api/keys/2", json={"key": "ruim" * 10}).status_code == 400 and gemini_keys(main.S) == [env]
        assert client.put("/api/keys/2", json={"key": nova}).status_code == 200
        assert gemini_keys(main.S) == [env, nova]
        r = client.get("/api/keys")
        assert nova not in r.text and r.json()[1] == {"slot": "2", "set": True, "tail": "WXYZ", "source": "painel"}
        assert client.put("/api/keys/1", json={"key": nova}).status_code == 400  # repetida
        f = main.S.data_dir / "keys.json"
        assert stat.S_IMODE(os.stat(f).st_mode) == 0o600
        keys.load(main.S.data_dir); assert gemini_keys(main.S) == [env, nova]  # sobrevive a reinício
        from fastapi.testclient import TestClient
        anon = TestClient(main.app)
        assert anon.get("/api/keys").status_code == 401 and anon.put("/api/keys/1", json={"key": nova}).status_code == 401
    finally:
        assert client.delete("/api/keys/2").status_code == 200
    assert gemini_keys(main.S) == [env]


def test_revisao_vale_com_placar_no_feminino_e_total_e_corrigido():
    from app import script_writer as sw
    st = {"total": 2517, "ranking": [("Criartes", 448)]}
    mk = lambda x: sw.Script([sw.Turn("Caio", "", x)])
    assert sw._placar_ok(mk("Foram duas mil quinhentas e dezessete mensagens! O Criartes"), st)
    bad = sw.fix_total(mk("Total de vinte e cinco mil e dezessete mensagens, meu amigo! O Criartes com quatrocentas e quarenta e oito mensagens"), st)
    assert bad[0].text.startswith("Total de duas mil quinhentas e dezessete mensagens, meu amigo!") and "quatrocentas e quarenta e oito mensagens" in bad[0].text
    same = "O Criartes com quatrocentas e quarenta e oito mensagens"
    assert sw.fix_total(mk(same), st)[0].text == same
    good = "Foram dois mil quinhentos e dezessete recados e dez mensagens"
    assert sw.fix_total(mk(good), st)[0].text == good
    assert sw.fix_total(mk("Foram 2.517 mensagens"), st)[0].text == "Foram 2.517 mensagens"


@pytest.fixture(autouse=True)
def _sem_espera(monkeypatch):
    from app import zoeira
    monkeypatch.setattr(zoeira, "WAITS", (0,))


def test_geracao_manual_so_com_a_ia_principal(monkeypatch):
    import dataclasses
    from types import SimpleNamespace as N
    from app import script_writer as sw
    used = []
    def gc(model, contents, config):
        used.append(model)
        raise RuntimeError("429 RESOURCE_EXHAUSTED")
    monkeypatch.setattr(sw.genai, "Client", lambda **k: N(models=N(generate_content=gc)))
    monkeypatch.setattr(sw, "gemini_keys", lambda s: ["a", "b"])
    monkeypatch.setattr(sw.time, "sleep", lambda *_: None)
    s = dataclasses.replace(main.S, text_model="boa", text_fallbacks="r1,r2-lite")
    with pytest.raises(RuntimeError):
        sw._generate(s, "x", main_only=True)
    assert used == ["boa", "boa", "r1", "r1"]  # as "lite" ficam de fora
    used.clear()
    with pytest.raises(RuntimeError):
        sw._generate(s, "x")
    assert "r1" in used


def _dia():
    """Dia grande, com um momento em que várias pessoas riram e uma pérola que passou sem risada."""
    ln = [f"[{8 + i // 60:02d}:{i % 60:02d}] Ana: vendo item {i} preço bom alguem interessado" for i in range(300)]
    ln[100:104] = ["[09:40] Igor: seu fdp eu vou cancelar aquele teu gatonet", "[09:40] Bruno: kkkkkkkkkkk", "[09:41] Caco: KKKKKKKKK", "[09:41] Duda: 😂😂"]
    ln[180:183] = ["[11:00] Edu: perdi pro boneco de treino", "[11:00] Bruno: kkkkkkkkk", "[11:01] Caco: kkkkkkkkkkk"]
    ln[250] = "[12:10] Mateus: vou passar o rodo em voces, so vou no postinho e ja volto"
    return "\n".join(ln)


def test_revisao_exagerada_e_ignorada(monkeypatch):
    from app import script_writer as sw, zoeira
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: json.dumps({"fix": [{"i": i, "text": "sem graça"} for i in range(8)]}))
    sc = sw.Script([sw.Turn("Caio", "", f"piada {i}") for i in range(8)])
    assert [t.text for t in zoeira.review(sc, "x", main.S, "")] == [f"piada {i}" for i in range(8)]


def test_um_som_so_por_episodio():
    from app import script_writer as sw
    mk = lambda *n: sw.Script([sw.Turn("Caio", "", "x <laugh>", sfx=k) for k in n])
    ok = {"rimshot": "a", "x_vaia": "b"}
    assert [t.sfx for t in sw.limit_sfx(mk("", "trombone", "x_vaia", "rimshot", ""), ok)] == ["", "", "x_vaia", "", ""]
    assert [t.sfx for t in sw.limit_sfx(mk("", "", "", "", ""), ok)] == ["", "", "", "rimshot", ""]
    assert not any(t.sfx for t in sw.limit_sfx(mk("rimshot", "", ""), {}))
    assert "Exatamente UM" in sw.sfx_rule(ok)


def test_detector_de_risada_e_busca_de_frase():
    from app import momentos as m
    top = m.find(_dia())
    assert "gatonet" in top[0].text and "Bruno" in top[0].who and m.find("") == []
    got = m.locate(_dia(), [{"fala": "VOU passar o rodo em voces, so vou no postinho!", "nota": 9}, {"fala": "isso ninguém nunca escreveu"}, {"fala": ""}])
    assert len(got) == 1 and "postinho" in got[0].text
    assert m.fake_quotes(['ele disse "eu nunca falei tal coisa absurda"', "sem aspas"], _dia()) == [0]


def test_partes_do_dia_separam_ontem_de_hoje():
    from app import zoeira as z
    assert z._days("[18:00] a: x\n[23:50] a: y\n[00:10] b: z\n[17:00] c: w")[0][0] == "ontem 18:00 até hoje 17:00"


def _gen_zoeira(seen, fail_main=False):
    from app import script_writer as sw
    def gen(s, p, main_only=False, **k):
        seen.append((p, main_only))
        if "lista TUDO que rendeu" in p:
            return json.dumps({"itens": [{"hora": "09:40", "tipo": "guerra", "quem": ["Igor"], "titulo": "Red x Blue", "contexto": "os Red bateram nos Blue ontem e hoje",
                                          "falas": ["Igor: seu fdp eu vou cancelar aquele teu gatonet", "Igor: isso é invenção da IA"], "nota": 9}, {"lixo": 1}]}) if "gatonet" in p else "{}"
        if "Você NÃO é o autor" in p:
            return json.dumps({"fix": [{"i": 3, "text": "fala trocada"}, {"i": 99, "text": "fora"}], "add": [{"text": "o expulso da madrugada voltou"}]})
        humor = "roteirista de HUMOR" in p
        if humor and main_only and fail_main:
            raise RuntimeError("429 quota")
        if humor:
            sw._used.model = s.text_model if main_only else "reserva-lite"
        return json.dumps({"turns": [{"speaker": "Caio", "text": "Foram 300 mensagens e a Ana mandou"}]
                           + [{"speaker": "Bia", "text": f"{'piada' if humor else 'rascunho'} {i}x"} for i in range(9)]})
    return gen


def test_modo_zoeira_e_a_receita_aprovada_com_o_dia_inteiro(monkeypatch):
    import dataclasses
    from app import script_writer as sw, zoeira
    seen = []
    monkeypatch.setattr(sw, "_generate", _gen_zoeira(seen))
    zo = dataclasses.replace(main.S, tone="zoeira", host_a="Caio", host_b="Bia")
    out = sw.write_script(_dia(), zo, "G", {"total": 300, "ranking": [("Ana", 295)]}, names=["Ana"], sfx={"rimshot": "corte seco"},
                          liked=["Caio: episódio aprovado"], strict=True, picks=["Ana: escolhida a dedo"], wanted=["so vou no postinho", "nunca existiu isso"], about="Criartes: o careca DEV")
    humor = [(p, m) for p, m in seen if "roteirista de HUMOR" in p]
    assert len(humor) == 1 and humor[0][1] is True
    p = humor[0][0]
    for x in ("os Red bateram nos Blue", "gatonet", "episódio aprovado", "corte seco", "escolhida a dedo", "postinho", "joguinho", "CONTEXTO", "xingamento contra uma pessoa", "Criartes: o careca DEV", "PAUTA OBRIGATÓRIA", "patada desbocada"):
        assert x in p, x
    assert "COMÉDIA de resenha" in next(q for q, _ in seen if "rascunho" not in q and "COMÉDIA" in q)
    txt = [t.text for t in out]
    assert "invenção da IA" not in p and "o expulso da madrugada voltou" in txt[-2] and out.moments[0]["text"].startswith("Red x Blue: ")
    assert "fala trocada" in txt and any("piada" in x for x in txt) and out.moments and not out.warn


def test_sem_ia_boa_nao_grava_e_automatico_usa_reserva(monkeypatch):
    import dataclasses
    from app import script_writer as sw, human
    seen = []
    monkeypatch.setattr(sw, "_generate", _gen_zoeira(seen, fail_main=True))
    s = dataclasses.replace(main.S, tone="zoeira", host_a="Caio", host_b="Bia")
    with pytest.raises(sw.SemHumor) as e:
        sw.write_script("[10:00] Ana: oi", s, "g", strict=True)
    assert "cota grátis" in human.explain(str(e.value))
    assert sum("COMÉDIA de resenha" in p for p, _ in seen) == 1  # tentar o humor de novo não reescreve o rascunho
    out = sw.write_script("[10:00] Ana: oi", s, "g")
    assert out.model == "reserva-lite" and "reserva" in out.warn


def test_roteiro_longo_perde_itens_da_rodada_relampago():
    from app import script_writer as sw, zoeira
    w = "palavra " * 20
    sc = sw.Script([sw.Turn("Caio", "", "abertura"), sw.Turn("Bia", "", "guerra " + w, True), sw.Turn("Caio", "", "guerra2 " + w)])
    sc += [sw.Turn("Bia", "", f"item{i} {w}", i == 0) for i in range(6)] + [sw.Turn("Caio", "", "tchau", True)]
    txt = " ".join(t.text for t in zoeira.trim(sc, 130))
    assert "guerra2" in txt and "abertura" in txt and "tchau" in txt and "item0" in txt and "item5" not in txt


def test_escolher_historias_pelo_painel(monkeypatch):
    found = [{"when": "10:00", "who": ["Ana"], "text": "Ana: oi"}, {"when": "11:00", "who": ["Bia"], "text": "Bia: eita"}]
    d = main.S.data_dir / "episodes" / "pick"; d.mkdir(parents=True, exist_ok=True)
    (d / "e.mp3").write_bytes(b"x"); (d / "roteiro.json").write_text(json.dumps({"turns": [], "moments": found}))
    ep = main.db.add_episode(JID, "G", 1000, 2000, "manual"); main.db.update_episode(ep, mp3_path=str(d / "e.mp3"), status="gerado")
    got = []
    monkeypatch.setattr(main, "_run_background", lambda *a: got.append(a))
    assert client.get(f"/api/episodes/{ep}/moments").json() == found
    assert client.post(f"/api/episodes/{ep}/remake", json={"picks": [999]}).status_code == 400
    assert client.post(f"/api/episodes/{ep}/remake", json={"picks": [0], "wanted": ["oi", "frase lembrada"]}).status_code == 200
    time.sleep(0.2)
    assert got[0][1] is False and got[0][4] == 1000 and got[0][5] == [found[0]] and got[0][6] == ["frase lembrada"]
    main.db.update_episode(ep, status="erro")


def test_quem_e_quem_e_so_do_grupo():
    from urllib.parse import quote
    u = "/api/groups/" + quote(JID, safe="")
    assert client.put(u, json={"about": "Criartes: o careca DEV\n\n Blue: guild que apanha "}).json()["about"] == "Criartes: o careca DEV\nBlue: guild que apanha"
    assert main.db.get_group(JID)["about"].startswith("Criartes") and not any(g.get("about") for g in main.db.list_groups() if g["jid"] != JID)
    assert client.put(u, json={"about": "x" * 2001}).status_code == 400
    assert client.put(u, json={"about": ""}).json()["about"] == ""


def test_pauta_poe_guerra_na_frente():
    from app import zoeira as z
    mk = lambda tipo, nota: {"when": "hoje 10:00", "tipo": tipo, "nota": nota, "falas": ["a: b"], "titulo": tipo, "contexto": "c", "who": []}
    got = z._must([mk("outro", 9), mk("zoeira", 8), mk("guerra", 7), mk("treta", 8)], 3)
    assert [x["tipo"] for x in got] == ["guerra", "treta", "zoeira"]


def test_painel_diz_o_motivo_certo_da_falha():
    from app import human, zoeira as z
    say = lambda m: human.explain(f"humor falhou, parei antes de gravar: [{z._cause(Exception(m))}] ClientError: {m}"[:300])
    assert "acabou nas suas chaves" in say("429 RESOURCE_EXHAUSTED quotaId GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    assert "lotada" in say("503 UNAVAILABLE high demand") and "recusou a chave" in say("400 API key not valid")
    assert "barrou" in say("resposta vazia (PROHIBITED_CONTENT)")
    assert "demorou" in say("The read operation timed out") and "não foi a cota" in say("Expecting value: line 1")


def test_chave_ruim_nao_impede_a_outra_e_resposta_vazia_explica(monkeypatch):
    from types import SimpleNamespace as N
    from app import script_writer as sw
    def client(api_key, **_):
        def gc(model, contents, config):
            if api_key == "ruim":
                raise RuntimeError("400 API key not valid")
            return N(text="" if contents == "barrado" else "ok", prompt_feedback=N(block_reason="PROHIBITED_CONTENT"), candidates=None)
        return N(models=N(generate_content=gc))
    monkeypatch.setattr(sw.genai, "Client", client)
    monkeypatch.setattr(sw, "gemini_keys", lambda s: ["ruim", "boa"])
    monkeypatch.setattr(sw.time, "sleep", lambda *_: None)
    assert sw._generate(main.S, "oi") == "ok"
    monkeypatch.setattr(sw, "gemini_keys", lambda s: ["boa"])
    with pytest.raises(RuntimeError, match="PROHIBITED_CONTENT"):
        sw._generate(main.S, "barrado")


def test_nome_repetido_sai_da_fala_e_pauta_cobra_so_o_que_faltou():
    from app import zoeira as z, script_writer as sw
    assert z._line_only("Caio: E mais cedo o Criartes") == "E mais cedo o Criartes" and z._line_only("12. Bia: oi gente") == "oi gente"
    assert z._line_only("O Marcilio lançou: Red bate") == "O Marcilio lançou: Red bate" and z._line_only(None) == ""
    mk = lambda who, tit, ctx: {"who": [who], "titulo": tit, "contexto": ctx, "falas": [], "tipo": "treta", "nota": 7, "when": ""}
    igor = mk("Igor", "Igor expulso da guilda", "Igor foi kikado da guilda pelo lider sem explicacao")
    x1 = mk("Marcilio", "Desafio de x1 apostado", "Marcilio desafia para x1 valendo dez mil de cash")
    sc = sw.Script([sw.Turn("Caio", "", "abertura"), sw.Turn("Bia", "", "o Marcilio desafiou geral pro x1 valendo dez mil de cash apostado")])
    assert z.left_out([igor, x1], sc) == [igor]
    assert z._must([x1, igor], 1) == [igor]


def test_editar_e_regravar_sem_ia_de_texto(monkeypatch):
    d = main.S.data_dir / "episodes" / "edit"; d.mkdir(parents=True, exist_ok=True)
    (d / "e.mp3").write_bytes(b"x"); (d / "roteiro.json").write_text(json.dumps({"turns": [], "memory": "m", "humor": True, "moments": [{"text": "a: b"}]}))
    ep = main.db.add_episode(JID, "G", 1000, 2000, "manual"); main.db.update_episode(ep, mp3_path=str(d / "e.mp3"), status="gerado", messages=9)
    monkeypatch.setattr(script_writer, "_generate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não pode usar a IA de texto")))
    monkeypatch.setattr(voice, "_gemini_chunk", lambda s, t: (tone(main.S.data_dir / "t.wav"), (main.S.data_dir / "t.wav").read_bytes())[1])
    fake.sent.clear()
    _prev[0], _final[0] = ep, ("gerado", "erro")
    main.db.save_group(JID, enabled=1)
    assert client.post(f"/api/episodes/{ep}/revoice", json={"turns": [{"speaker": "Caio", "text": "só uma"}]}).status_code == 400
    assert client.post(f"/api/episodes/{ep}/revoice", json={"turns": [{"speaker": "Caio", "text": "Salve 10 pessoas"}, {"speaker": "Bia", "text": "Fala nova <laugh>"}, {"speaker": "Caio", "text": "Tchau"}]}).status_code == 200
    time.sleep(0.3)
    new = wait_done()[0]
    assert new["id"] != ep and new["status"] == "gerado" and new["messages"] == 9 and not fake.sent
    sc = client.get(f"/api/episodes/{new['id']}/script").json()["turns"]
    assert "dez pessoas" in sc[0]["text"] and sc[1]["text"] == "Fala nova <laugh>" and client.get(f"/api/episodes/{new['id']}/moments").json() == [{"text": "a: b"}]


def test_ia_travada_nao_segura_o_episodio(monkeypatch):
    import dataclasses
    from types import SimpleNamespace as N
    from app import script_writer as sw
    calls = []
    def gc(model, contents, config):
        calls.append(model)
        if model == "trava":
            time.sleep(6)
        return N(text="ok")
    monkeypatch.setattr(sw, "_slow", {})
    monkeypatch.setattr(sw.genai, "Client", lambda **k: N(models=N(generate_content=gc)))
    monkeypatch.setattr(sw, "gemini_keys", lambda s: ["a", "b"])
    s = dataclasses.replace(main.S, text_model="trava", text_fallbacks="boa", deadline=time.time() + 30)
    t0 = time.time()
    assert sw._generate(s, "x", timeout_s=1) == "ok" and calls == ["trava", "boa"] and time.time() - t0 < 6  # não insiste na outra chave
    calls.clear()
    assert sw._generate(s, "x", timeout_s=1) == "ok" and calls == ["boa"]  # lembra de quem travou
    with pytest.raises(TimeoutError):
        sw._generate(dataclasses.replace(s, deadline=time.time() - 1), "x")


def test_geracao_antiga_nao_apaga_a_nova(monkeypatch):
    seen = {}
    def fake_run(s, db, evo, g, *a, **k):  # no meio da antiga, uma nova assume o grupo
        pipeline._running["g-dono"] = time.time(); pipeline._owner["g-dono"] = "nova"
        return {"status": "gerado"}
    monkeypatch.setattr(pipeline, "_run", fake_run)
    db = SimpleNamespace(get_group=lambda j: {"jid": j, "account": ""})
    pipeline.run_episode(main.S, db, SimpleNamespace(for_instance=lambda a: None), "g-dono", False)
    assert pipeline.is_running("g-dono")
    pipeline._running.pop("g-dono"); pipeline._owner.pop("g-dono")


def test_nome_trocado_no_painel_vale_quando_os_outros_citam():
    db = SimpleNamespace(list_nicknames=lambda: {"1": "Careca", "2": "Zé"}, get_person=lambda p: "",
                         recent_people=lambda j, s: [("1", "Criartes Gráfica Rápida", 9, ""), ("2", "Ana", 3, ""), ("3", "Bruno", 2, "")])
    f = pipeline._renamed(db, "g", 0)
    assert f("o CRIARTES derrubou, Criartes! a Ana viu, criartesinho") == "o Careca derrubou, Careca! a Ana viu, criartesinho"
    db.list_nicknames = lambda: {}
    assert pipeline._renamed(db, "g", 0)("Criartes") == "Criartes"


def test_saiu_no_grupo_zera_a_contagem(monkeypatch):
    seen = []
    class Stop(Exception):
        pass
    def fill(s, db, evo, g, start):
        seen.append(start)
        raise Stop
    monkeypatch.setattr(pipeline.sync, "backfill", fill)
    now = int(time.time())
    ep = main.db.add_episode("g-zera", "G", now - 90000, now - 7200, "manual"); main.db.update_episode(ep, status="enviado", sent=1)
    g = {"jid": "g-zera", "name": "G"}
    for trig, start in (("auto", 0), ("manual", 0), ("manual", now - 80000)):
        with pytest.raises(Stop):
            pipeline._run(main.S, main.db, None, g, False, trig, True, start)
    assert seen == [now - 7200, now - 7200, now - 80000]


_CAPA = {"principal": {"titulo": "Blue apanha da Red de novo", "texto": "O Igor jurou vingança", "cena": {"lugar": "batalha", "venceu": "Red", "pessoas": [{"quem": "guerreiro", "pose": "comemorando"}]}},
         "historias": [{"titulo": "Careca derruba o servidor", "texto": "O Igor chorou", "cena": {"lugar": "servidor", "pessoas": [{"quem": "careca", "pose": "desespero", "fala": "fala que ninguém disse"}], "objeto": "celular", "texto_objeto": "999x", "carimbo": "CAIU"}},
                       {"titulo": "O Fulano Inventado ganhou um carro", "texto": "", "cena": {}},
                       {"titulo": "Igor chamou geral pro x1", "texto": "", "cena": {"lugar": "marte", "pessoas": [{"quem": "ET", "pose": "voar", "fala": "Eu vou cancelar o teu gatonet!"}, "lixo"]}}],
         "frase": {"texto": "eu vou cancelar o teu gatonet", "autor": "Igor"}}
_FALAS = [{"speaker": "Caio", "text": "A Blue apanhou da Red e o Igor jurou vingança! <laugh>"}, {"speaker": "Bia", "text": "O Careca derruba o servidor e o Igor chorou"},
          {"speaker": "Caio", "text": "O Igor mandou: eu vou cancelar o teu gatonet"}]


def test_jornal_usa_so_o_que_esta_no_roteiro():
    from app import jornal as j
    script = "\n".join(t["text"] for t in _FALAS)
    d = j.editar(_CAPA, script)
    assert d["principal"]["cena"]["lugar"] == "batalha" and [x["titulo"] for x in d["historias"]] == ["Careca derruba o servidor", "Igor chamou geral pro x1"]
    c, x = d["historias"][0]["cena"], d["historias"][1]["cena"]
    assert c["pessoas"][0]["fala"] == "" and c["texto"] == "" and c["carimbo"] == "CAIU"  # fala e número fora do roteiro saem
    assert x["lugar"] in j.palco.LUGARES and x["pessoas"][0]["quem"] == "pessoa" and x["pessoas"][0]["fala"] == "Eu vou cancelar o teu gatonet!"
    assert d["frase"]
    assert j.editar({**_CAPA, "frase": {"texto": "frase que ninguém disse jamais aqui", "autor": "Igor"}}, script)["frase"] == ""
    assert j.editar({}, script) is None
    long = "Careca foi kikar um e derrubou o servidor. Marcilio entrou em pânico achando que o jogo foi de base, e o dev mandou criticar a cabeça da giromba dele e mais um monte de coisa que não cabe aqui de jeito nenhum mesmo"
    assert j._clean(long, 130).endswith("derrubou o servidor.") and j._clean(long, 60) == "Careca foi kikar um e derrubou o servidor"
    assert j._clean("uma frase única sem vírgula nenhuma que passa do tamanho permitido para o quadro pequeno", 60) == ""
    same = {**_CAPA, "principal": {**_CAPA["principal"], "texto": "Blue apanha da Red de novo hoje"}}
    assert j.editar(same, script)["principal"]["texto"] == ""


def test_todas_as_cenas_do_jornal_desenham(tmp_path):
    from datetime import datetime
    from PIL import Image
    from app import jornal as j
    P = j.palco
    poses, objs, places = list(P.POSES), list(P.OBJETOS), list(P.LUGARES)
    for n in range(max(len(poses), len(objs))):
        def scene(i):
            two = i % 2
            who = [{"quem": list(P.QUEM)[(i + q) % 5], "pose": poses[(i + q * 3) % len(poses)], "roupa": P.ROUPAS[i % 3], "fala": "Fala <com> acento & tudo" if q == i % 2 else "", "nome": "Zé"} for q in range(1 + two)]
            return {"lugar": places[i % len(places)], "pessoas": who, "objeto": objs[i % len(objs)], "texto": "449x", "carimbo": "EXPULSO" if i % 3 == 0 else "", "venceu": "blue" if i % 4 == 0 else ""}
        st = [{"titulo": "Título grande de teste com acentuação & tudo", "texto": "Texto <de> apoio", "cena": scene(n + q)} for q in range(5)]
        k = n % 5
        d = {"principal": st[4], "historias": st[:k], "frase": "oi & tchau" if k else "", "autor": "Zé"}
        f = j.criar(d, "Grupo com nome bem comprido", datetime(2026, 1, 2), tmp_path / "j.jpg", 270)
        assert Image.open(f).width == 270


def test_zoeira_perola_da_galera_nao_fica_de_fora():
    from app import zoeira as z
    from app.script_writer import Script, Turn
    mk = lambda t, n, *f: {"tipo": t, "nota": n, "falas": list(f), "titulo": "x", "contexto": "y", "who": [], "when": ""}
    items = [mk("novidade", 9, "Ana: o servidor volta às oito"), mk("zoeira", 6, "Rui: em chuva de pica tu estende a bunda pra cima"), mk("zoeira", 9, "Leo: seu viado do caralho")]
    got = [f for _x, f in z.pearls(items)]
    assert got[0].startswith("Rui") and not any("viado" in f for f in got)
    assert z._quoted(got[0], Script([Turn("Caio", "", "E o Rui: em chuva de pica, tu estende a bunda pra cima!")])) and not z._quoted(got[0], Script([Turn("Caio", "", "Choveu muito.")]))


def test_zoeira_nao_repete_a_saudacao():
    from app import zoeira as z
    from app.script_writer import Script, Turn
    old = ["Caio: Salve, viciados do Grupo! Bora.\nBia: Oi.\nCaio: Momento solene da Frase do Dia.\nBia: Tchau.\nCaio: Até amanhã!", "Caio: Chega mais, cambada do Grupo!\nBia: x\nCaio: y"]
    for first in ("Salve, viciados do Grupo! Hoje teve guerra.", "Chega mais, povo do Grupo! Hoje teve guerra.", "Fala, viciados! Hoje teve guerra."):
        sc = z._hello(Script([Turn("Caio", "", first), Turn("Bia", "", "oi")]), old, "Grupo")
        assert "viciad" not in sc[0].text and not sc[0].text.startswith(("Salve", "Chega mais")) and sc[0].text.endswith("Hoje teve guerra.")
    ok = Script([Turn("Caio", "", "Plantão urgente, Grupo!")])
    assert z._hello(ok, old, "Grupo")[0].text == "Plantão urgente, Grupo!"
    seco = z._hello(Script([Turn("Caio", "", "Pra mim o vacilão foi o Rui.")]), old, "Grupo")[0].text
    assert "Grupo!" in seco and "Começando o podcast de hoje." in seco and seco.endswith("Pra mim o vacilão foi o Rui.") and not seco.startswith("Chega mais")
    assert "Momento solene da Frase do Dia." in z._worn(old) and "Até amanhã!" in z._worn(old)


def test_jornal_guerra_vai_para_a_capa_e_acento_volta():
    from app import jornal as j
    d = j.editar({"principal": {"titulo": "Joao vai de fio dental", "cena": {"lugar": "praia"}},
                  "historias": [{"titulo": "Blue apanha feio da Red", "cena": {"lugar": "batalha"}}]}, "O João foi de fio dental. A Blue apanha feio da Red na guerra.")
    e = j.editar({"principal": {"titulo": "Blue apanha feio"}, "historias": [{"titulo": "Igor morreu no hospital"}, {"titulo": "Igor reclamou do plantão"}]}, "Blue apanha feio. Mataram o Igor no deserto em pleno plantão no hospital.")
    assert [x["titulo"] for x in e["historias"]] == ["Igor reclamou do plantão"]
    assert d["principal"]["titulo"].startswith("Blue") and d["historias"][0]["titulo"] == "João vai de fio dental"


def test_jornal_conserta_resposta_torta_da_ia_e_tenta_de_novo(monkeypatch):
    from app import jornal as j, script_writer as sw
    good = json.dumps(_CAPA, ensure_ascii=False)
    torto = good.replace('", "texto"', '" "texto"', 2)  # faltou vírgula
    with pytest.raises(ValueError):
        json.loads(torto)
    assert j._ler(torto)["principal"]["titulo"] == _CAPA["principal"]["titulo"]
    calls = []
    def gen(s, p, **k):
        calls.append(k["light"])
        return "não consegui" if len(calls) < 3 else good
    monkeypatch.setattr(sw, "_generate", gen)
    assert j.escrever(_FALAS, main.S)["principal"]["titulo"] and calls == [False, True, True]


def test_jornal_vai_junto_com_o_audio_e_falha_nao_derruba(monkeypatch):
    from app import jornal as j, script_writer as sw
    from urllib.parse import quote
    monkeypatch.setattr(sw, "_generate", lambda s, p, **k: json.dumps(_CAPA))
    d = main.S.data_dir / "episodes" / "jor"; d.mkdir(parents=True, exist_ok=True)
    (d / "e.mp3").write_bytes(b"x"); (d / "e.ogg").write_bytes(b"x")
    (d / "roteiro.json").write_text(json.dumps({"turns": _FALAS, "stats": {"total": 10, "ranking": [["Igor", 5]]}}))
    ep = main.db.add_episode(JID, "G", 1000, 2000, "auto"); main.db.update_episode(ep, mp3_path=str(d / "e.mp3"), ogg_path=str(d / "e.ogg"), status="gerado")
    u = "/api/groups/" + quote(JID, safe="")
    assert client.put(u, json={"jornal": True}).json()["jornal"] is True
    assert client.get(f"/api/episodes/{ep}/jornal").status_code == 404
    assert client.post(f"/api/episodes/{ep}/jornal").status_code == 200
    assert client.get(f"/api/episodes/{ep}/jornal").headers["content-type"] == "image/jpeg"
    assert next(e for e in client.get("/api/episodes").json() if e["id"] == ep)["jornal"] is True
    fake.sent.clear()
    pipeline._send_episode(main.S, main.db, SimpleNamespace(for_instance=lambda a: fake), ep)
    assert [x[0] for x in fake.sent if x[0] != "text"] == ["image", "audio"]
    monkeypatch.setattr(j, "criar", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quebrou")))
    assert "quebrou" in pipeline.make_jornal(main.S, main.db.get_group(JID), d)
    main.db.update_episode(ep, sent=0, status="erro"); client.put(u, json={"jornal": False})


def test_pagode_do_trofeu_toca_na_hora_certa(tmp_path):
    import numpy as np, wave
    from app import audio, jingle, sounds
    from app.voice import Segments
    (tmp_path / "assets").mkdir()
    sounds.save_customs(tmp_path, {"x_pagode_1": {"label": "Pagode 1"}, "x_pagode_2": {"label": "Pagode 2"}, "x_vaia": {"label": "Vaia"}})
    assert sounds.pagode_today(tmp_path, set()) == ""  # sem arquivo, não toca
    for n in ("x_pagode_1", "x_pagode_2", "x_vaia"):
        jingle.make_trombone(sounds.path(tmp_path, n))
    assert sounds.pagode_today(tmp_path, {"x_pagode_1"}) == "x_pagode_2"
    assert "x_vaia" in sounds.for_today(tmp_path, set()) and not any(map(sounds.is_pagode, sounds.for_today(tmp_path, set())))
    song, seg = sounds.path(tmp_path, "x_pagode_1"), Segments()
    for i in range(2):
        t = np.arange(48000) / 24000
        w = tmp_path / f"v{i}.wav"; jingle._write(w, .3 * np.sin(2 * np.pi * 180 * t)); seg.append(w)
    size = lambda f: wave.open(str(f)).getnframes() / 24000
    for names in (["", "pagode"], ["", ""]):  # na pausa certa; sem a pausa, fecha o episódio
        seg.sfx_names = names
        w = tmp_path / ("w" + names[1]); w.mkdir()
        audio.build_episode(seg, w, tmp_path / "nada", w / "ep", True, .08, song)
        assert size(w / "full.wav") > size(song) + 4


def test_trofeu_e_pagode_antes_da_despedida(monkeypatch):
    from app import zoeira as z, script_writer as sw
    base = lambda: sw.Script([sw.Turn("Caio", "", "Oi, Grupo!"), sw.Turn("Bia", "", "O Rui perdeu a chave no bar."), sw.Turn("Caio", "", "Tchau!", True), sw.Turn("Bia", "", "Até amanhã!")])
    d = {"quem": "Rui", "premio": "E o Troféu Vacilão do Dia vai para o Rui, que perdeu a chave no bar.", "deixa": "Solta o pagode, maestro!"}
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: json.dumps(d))
    s = z.homenagem(base(), main.S, "", "x_pagode_1")
    assert [t.text for t in s][-2:] == ["Tchau!", "Até amanhã!"] and "Troféu" in s[2].text and s[3].sfx == "x_pagode_1"
    assert z.homenagem(base(), main.S)[3].sfx == ""
    d["quem"] = "Zezinho Inventado"
    assert len(z.homenagem(base(), main.S)) == 4  # vencedor que não está no roteiro: sai sem troféu


def _tom(seg, f=180, rate=24000, vol=.3):
    import numpy as np
    return vol * np.sin(2 * np.pi * f * np.arange(int(rate * seg)) / rate)


def test_audio_real_e_escolhido_cortado_e_chamado(tmp_path, monkeypatch):
    import numpy as np
    from app import reais, media, jingle, zoeira as z, script_writer as sw
    f = jingle._write(tmp_path / "z.wav", np.concatenate([_tom(3), np.zeros(12000), _tom(3), np.zeros(12000), _tom(3)]))
    notas = {"m1": 9, "m2": 3, "m3": 8, "m4": 9}
    ouvidos = []
    evo = SimpleNamespace(media_base64=lambda mid: (ouvidos.append(mid) or f.read_bytes(), "audio/ogg; codecs=opus"))
    monkeypatch.setattr(media, "ask_about", lambda s, d, m, p: json.dumps({"nota": notas[ouvidos[-1]], "inicio": 3.4, "fim": 6.4, "fala": "vai tomar no cu" if ouvidos[-1] != "m4" else "seu viado"}))
    got = reais.clips(main.S, evo, [("m1", "Rui Silva", "porra mano", 1), ("m2", "Ana", "bom dia", 2), ("m3", "Leo", "caralho", 3), ("m4", "Bia", "puta merda", 4)], tmp_path)
    assert [(c["sfx"], c["who"]) for c in got] == [("audio_1", "Rui Silva"), ("audio_2", "Leo")]  # nota baixa e ofensa preconceituosa ficam fora
    assert 2.6 < len(reais._read(tmp_path / "audio_1.wav")) / 24000 < 3.8
    T = sw.Turn
    sc = sw.Script([T("Caio", "", "Oi"), T("Bia", "", "O Rui surtou, escuta:", sfx="audio_1"), T("Caio", "", "Que isso!"), T("Bia", "", "fim"), T("Caio", "", "Outro assunto", True), T("Bia", "", "Tchau", True), T("Caio", "", "Falou", sfx="audio_9")])
    z._call_clips(sc, got, main.S)
    s = sw.limit_sfx(sc, {"rimshot": "x"})
    assert [t.sfx for t in s if t.sfx.startswith("audio_")] == ["audio_1", "audio_2"] and "Leo" in next(t.text for t in s if t.sfx == "audio_2")


def test_banda_entra_no_trofeu_e_audio_real_toca(tmp_path):
    import numpy as np, wave
    from app import audio, jingle, voice
    from app.script_writer import Turn
    turns = [Turn("Caio", "", "a"), Turn("Bia", "", "escuta", sfx="audio_1"), Turn("Caio", "", "b"), Turn("Bia", "", "troféu", True), Turn("Caio", "", "zoa"), Turn("Bia", "", "solta", sfx="x_pagode_base"), Turn("Caio", "", "tchau", True)]
    assert voice._stops(turns) == {1: "audio_1", 5: "banda"}
    seg = voice.Segments(jingle._write(tmp_path / f"s{i}.wav", _tom(2)) for i in range(4))
    seg.sfx_names = ["", "audio_1", "entra", "banda"]
    clip, band = jingle._write(tmp_path / "audio_1.wav", _tom(3, 300, vol=.05)), jingle._write(tmp_path / "b.wav", _tom(40, 90))
    w = tmp_path / "w"; w.mkdir()
    audio.build_episode(seg, w, tmp_path / "nada", w / "ep", True, .08, None, band, {"audio_1": clip})
    x = audio._read(w / "full.wav"); R = 24000
    lead = 2.8; ini = lead + 2 + .18 + 3 + .12 + 2 + .35  # onde começa a fala do troféu
    def forca(f, a, b):
        y = x[int(a * R):int(b * R)]; t = np.arange(len(y)) / R
        return abs((y * np.exp(-2j * np.pi * f * t)).mean())
    assert forca(300, lead + 2.5, lead + 5) > .05  # a voz real está no volume dos apresentadores
    assert forca(90, lead + .5, lead + 5) < .004 < .02 < forca(90, ini + 2.8, ini + 6.5)  # a banda só aparece no troféu, e cheia quando fica sozinha
    assert forca(90, ini + .5, ini + 1.8) < forca(90, ini + 2.8, ini + 6.5) * .6  # baixinha sob a fala


def test_reacao_do_grupo_e_lida_uma_vez(tmp_path, monkeypatch):
    from app import reais, script_writer as sw
    n = []
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: n.append(1) or json.dumps({"riu": ["a piada do Nunes"], "nao_gostou": []}))
    talk = [("Rui", "kkkk o Nunes"), ("Ana", "ri demais"), ("Leo", "top")]
    assert reais.reaction(main.S, tmp_path, [], talk[:1], False)["riu"] == [] and not n  # quase ninguém comentou
    assert reais.reaction(main.S, tmp_path, [], talk, True)["riu"] == ["a piada do Nunes"]
    reais.reaction(main.S, tmp_path, [], talk, True)
    assert len(n) == 1


LETRA = {"versos": ["Começou a tal da guerra", "o Rui logo se escondeu", "Procuraram no castelo", "só voltou quando perdeu"],
         "refrao": ["Ê, Rui! Volta aqui, Rui!", "Até o boss apareceu!", "Ê, Rui! Larga o lanche, Rui!", "que o castelo já morreu!"]}


def test_letra_do_pagode_e_conferida(monkeypatch):
    from app import zoeira as z, script_writer as sw
    ruim = {**LETRA, "versos": [*LETRA["versos"][:3], "só voltou de madrugada"]}
    fila = [ruim, {**LETRA, "refrao": ["Ê, Zé!", *LETRA["refrao"][1:2], "Ê, Zé, volta!", LETRA["refrao"][3]]}, LETRA]
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: json.dumps(fila.pop(0)))
    assert z.letra("Rui", "fugiu", "", main.S) == LETRA and not fila  # sem rima e sem o nome dele: pede outra
    fila[:] = [ruim] * 4
    assert z.letra("Rui", "fugiu", "", main.S) == ruim  # só faltou a rima: melhor cantar assim do que nada
    fila[:] = [{**LETRA, "versos": ["a"]}] * 4
    assert z.letra("Rui", "fugiu", "", main.S) == {}
    assert z._strangers("Com conta vencida na Embasa, vai pro Rui", "O Rui ficou sem água da Cesan") == ["Embasa"]
    assert not z._strangers("E o Troféu Vacilão do Dia vai pro Rui! Parabéns, Rui.", "O Rui caiu")


def test_trofeu_nao_repete_o_vencedor_de_ontem(monkeypatch):
    from app import zoeira as z, script_writer as sw
    T = sw.Turn
    base = lambda: sw.Script([T("Caio", "", "Oi!"), T("Bia", "", "O Rui perdeu a chave. O Leo caiu."), T("Caio", "", "Tchau!", True), T("Bia", "", "Falou!")])
    premio = lambda n: json.dumps({"quem": n, "premio": f"E o Troféu Vacilão do Dia vai para o {n}, que passou vergonha.", "deixa": "Solta!"})
    fila = [premio("Rui"), premio("Leo"), '{"foi_o_premiado":true}', json.dumps({"letras": [LETRA, LETRA]}).replace("Rui", "Leo"), '{"melhor":0}']
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: fila.pop(0))
    s = z.homenagem(base(), main.S, "", "x_pagode_base", "O Troféu Vacilão do Dia vai para o Rui!")
    assert "Leo" in s[2].text and "Leo" in s.song["refrao"][0] and s[3].sfx == "x_pagode_base"


def _cantado(linhas, rate=24000):
    """Canto de mentira: uma nota por sílaba e a última de cada linha bem longa."""
    import numpy as np
    out = [np.zeros(rate // 5)]
    for k, n in enumerate(linhas):
        for j in range(n):
            seg = .62 if j == n - 1 else .2
            t = np.arange(int(rate * seg)) / rate
            f = 220 * 2 ** ([0, 2, 4, 5, 7][(j + k) % 5] / 12)
            out.append(.3 * sum(np.sin(2 * np.pi * f * h * t) / h for h in (1, 2, 3, 4)) * np.minimum(1, t / .01) * np.minimum(1, (seg - t) / .03))
        out.append(np.zeros(int(rate * .3)))
    return np.concatenate(out)


def _batida(seg=45, bpm=103, rate=24000):
    import numpy as np
    x, rng = np.zeros(int(seg * rate)), np.random.default_rng(1)
    for i in range(int(seg * bpm / 60 * 4) - 2):
        a = int(i * 15 / bpm * rate)
        n = int(.05 * rate)
        x[a:a + n] += rng.normal(size=n) * np.exp(-np.arange(n) / (.012 * rate)) * (.6 if i % 4 == 0 else .2)
    return x


def test_canto_encaixa_na_batida(tmp_path, monkeypatch):
    import numpy as np
    pytest.importorskip("pedalboard")
    from app import canto, jingle, voice
    n = lambda ls: [canto._syl(x) for x in ls]
    v, r = n(LETRA["versos"]), n(LETRA["refrao"])
    f = jingle._write(tmp_path / "voz.wav", np.concatenate([_cantado(v), _cantado(r), _cantado(v), _cantado(r), _cantado([3])]))
    band = jingle._write(tmp_path / "b.wav", _batida())
    bpm = 60 / canto.beat(_batida())[0]
    assert abs(bpm - 103) < .5
    monkeypatch.setattr(voice, "_gemini_chunk", lambda s, turns: f.read_bytes())
    out = canto.make(LETRA, main.S, band, tmp_path, tmp_path / "canto.wav")
    assert out and 24 < len(canto._read(out)) / 24000 < 27
    fala = jingle._write(tmp_path / "fala.wav", np.random.default_rng(2).normal(size=24000 * 30) * .1)  # não é canto: só a banda
    monkeypatch.setattr(voice, "_gemini_chunk", lambda s, turns: fala.read_bytes())
    assert canto.make(LETRA, main.S, band, tmp_path, tmp_path / "c2.wav") is None
    assert canto.drawn("o Rui se escondeu") == "o Rui se escondeeeu" and canto.drawn("de madrugada") == "de madrugaaada"


def test_pagode_cantado_toca_depois_da_deixa(tmp_path):
    from app import audio, jingle, voice
    seg = voice.Segments(jingle._write(tmp_path / f"s{i}.wav", _tom(2)) for i in range(4))
    seg.sfx_names = ["", "", "entra", "banda"]
    band, song = jingle._write(tmp_path / "b.wav", _tom(40, 90)), jingle._write(tmp_path / "c.wav", _tom(25, 500))
    w = tmp_path / "w"; w.mkdir()
    audio.build_episode(seg, w, tmp_path / "nada", w / "ep", True, .08, None, band, None, song)
    import numpy as np
    x = audio._read(w / "full.wav"); R = 24000
    def forca(f, a, b):
        y = x[int(a * R):int(b * R)]; t = np.arange(len(y)) / R
        return abs((y * np.exp(-2j * np.pi * f * t)).mean())
    ini = 2.8 + 2 + .2 + 2 + .35 + 2  # acabou a deixa
    assert forca(500, ini + 1, ini + 24) > .08 and forca(90, ini + 1, ini + 24) < .005  # só o pagode cantado
    assert forca(500, ini - 2, ini - .2) < .005 and len(x) / R > ini + 25 + 2


def test_abreviacao_de_whatsapp_vira_fala():
    from app.script_writer import speakable
    assert speakable("Minha pica na mão de vcs") == "Minha pica na mão de vocês"
    assert speakable("virou puta kakaka") == "virou puta" and speakable("o leite acabou kkk!") == "o leite acabou!"
    assert speakable("duzentas e setenta e setenta e nove") == "duzentas e setenta e nove"
    assert speakable("de o cu a ele") == "dê o cu a ele" and speakable("O Kaká e o rs") == "O Kaká e o rs"


def test_conta_e_comenta_em_vez_de_ler(monkeypatch):
    from app import zoeira as z, script_writer as sw
    T = lambda t: sw.Turn("Caio", "", t)
    lido = [T("O Rui mandou no grupo: vou virar Blue!"), T("E o Leo respondeu: vai nada."), T("O Leo assumiu a Red e já saiu recrutando todo mundo."), T("Zoando o Rui, Ana soltou: tchau")]
    assert z._reading(lido) == [1]
    assert z._reading([T(f"O Rui mandou: {i}") if i % 2 == 0 else T("Que isso.") for i in range(16)]) == [14]  # sete passam, o resto é contado
    x = lambda tipo, t, c, n=5: {"tipo": tipo, "titulo": t, "contexto": c, "nota": n, "falas": [], "who": [], "when": ""}
    dia = [x("outro", "Leo assume a Red", "Leo virou líder e a Blue foi para a reserva"), x("zoeira", "Churrasco", "Rui queimou a carne", 9), x("guerra", "Caça na pista", "mataram quem estava parado"), x("perola", "", "sobre a guild Red")]
    assert [i["titulo"] for i in z.saga(dia)] == ["Leo assume a Red", "Caça na pista"]


def test_letra_mais_engracada_e_escolhida(monkeypatch):
    from app import zoeira as z, script_writer as sw
    outra = {**LETRA, "versos": [*LETRA["versos"][:3], "voltou quando amanheceu"]}
    sem = {**LETRA, "refrao": [LETRA["refrao"][0], "Que surto sem explicação!", LETRA["refrao"][2], "Virou o rei do vacilão!"]}
    fila = [{"letras": [sem, LETRA, outra]}, {"melhor": 1}]
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: json.dumps(fila.pop(0)))
    assert z.letra("Rui", "fugiu", "", main.S) == outra and not fila
    melhor = {**LETRA, "versos": ["Correu da guerra chorando", "o Rui logo se escondeu", "Foi achado no banheiro", "disse que não era o seu"]}
    fila[:] = [{"letras": [LETRA, outra]}, {"melhor": 0, "letra": melhor}]
    assert z.letra("Rui", "fugiu", "", main.S) == melhor  # a revisão consertou
    fila[:] = [{"letras": [LETRA, outra]}, {"melhor": 1, "letra": {"versos": ["a"]}}]
    assert z.letra("Rui", "fugiu", "", main.S) == outra  # conserto torto: fica a escolhida


def test_trofeu_vai_para_quem_fez_e_nao_para_quem_contou(monkeypatch):
    from app import zoeira as z, script_writer as sw
    T = sw.Turn
    sc = sw.Script([T("Caio", "", "Oi!"), T("Bia", "", "O Rui entregou que o Leo fugiu da guerra."), T("Caio", "", "O item tá pelado e a bigorna cuspiu na cara dele!"), T("Bia", "", "Tchau!", True), T("Caio", "", "Falou!")])
    p = lambda n: json.dumps({"quem": n, "premio": f"E o Troféu Vacilão do Dia vai pro {n}, que fugiu da guerra.", "reacao": "O item tá pelado, a bigorna cuspiu na cara dele!", "deixa": "Solta!"})
    fila = [p("Rui"), '{"quem_fez":"Leo","foi_o_premiado":false}', p("Leo"), '{"foi_o_premiado":true}']
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: fila.pop(0))
    s = z.homenagem(sc, main.S, "", "", "", "Rui contou que Leo fugiu")
    txt = [t.text for t in s]
    assert any("vai pro Leo" in x for x in txt) and sum("bigorna" in x for x in txt) == 1  # a piada repetida sai


def test_ranking_de_mensagem_so_no_placar_e_rolo_completo(monkeypatch):
    from app import zoeira as z, script_writer as sw
    T = lambda t, **k: sw.Turn("Caio", "", t, **k)
    sc = sw.Script([T("Oi!"), T("Foram mil mensagens, com o Rui mandando duzentas e oitenta."), T("O Rui caiu."), T("O Leo mandou duzentas e oito mensagens de madrugada.", transition=True), T("E o Zé riu."), T("Tchau"), T("Falou")])
    z._no_ranking(sc)
    assert len(sc) == 6 and sc[3].transition
    x = lambda a, b: {"tipo": "guerra", "titulo": a, "contexto": b, "nota": 8, "falas": [], "who": [], "when": "", }
    rolo = [x("Blue reserva metade", "guarda metade jogadores banco"), x("Lucas assume comando", "virou lider vermelho ontem"), x("Recrutamento contra exilados", "chamou turma Halloween deserto")]
    novo = {"turns": [{"speaker": "Caio", "text": t} for t in ("Oi!", "A Blue botou metade dos jogadores na reserva, guardou no banco.", "Lucas assume o comando e virou lider vermelho.", "Recrutamento contra os exilados, chamou a turma do Halloween.", "Tchau", "Falou")]}
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: json.dumps(novo))
    assert len(z.left_out(rolo, z.sew(sc, rolo, main.S))) < 3
    monkeypatch.setattr(sw, "_generate", lambda *a, **k: "{}")
    assert z.sew(sc, rolo, main.S) is sc


def test_trofeu_e_do_personagem_do_dia(monkeypatch):
    from app import zoeira as z, script_writer as sw
    x = lambda tipo, who, n=7: {"tipo": tipo, "who": who, "nota": n, "titulo": "", "contexto": "", "falas": []}
    stars = z._stars([x("treta", ["Leo", "Rui"]), x("guerra", ["Leo", "Ana"]), x("treta", ["Leo"]), x("zoeira", ["Zé"], 10), x("perola", ["Zé"])])
    assert stars[0] == "Leo"
    vistos = []
    monkeypatch.setattr(sw, "_generate", lambda s, p, **k: vistos.append(p) or "{}")
    sc = lambda: sw.Script([sw.Turn("Caio", "", t) for t in ("Oi!", "O Leo brigou com o Rui e com a Ana.", "Tchau", "Falou")])
    z.homenagem(sc(), main.S, "", "", "", "", stars)
    assert "O personagem do dia é Leo" in vistos[0]
    vistos.clear(); z.homenagem(sc(), main.S, "", "", "Troféu para o Leo", "", stars)
    assert "O personagem do dia é Leo" not in vistos[0]  # ganhou ontem: descansa
