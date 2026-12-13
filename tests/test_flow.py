import math
import os
import struct
import tempfile
import time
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
    def connection_state(self): return "open"
    def connect_qr(self): return {"base64": "data:image/png;base64,AAAA", "pairingCode": None}
    def send_text(self, jid, text): self.sent.append(("text", jid, text)); return "T1"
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


def wait_done(timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        eps = client.get("/api/episodes").json()
        if eps and eps[0]["status"] != "gerando":
            return eps
        time.sleep(0.2)
    raise AssertionError("episódio não terminou")


def test_generate_listen_then_send(monkeypatch):
    monkeypatch.setattr(script_writer, "write_script", fake_turns)
    def fake_chunk(s, turns):
        p = main.S.data_dir / "tmp.wav"; tone(p); return p.read_bytes()
    monkeypatch.setattr(voice, "_gemini_chunk", fake_chunk)

    assert client.post("/api/groups/nao@g.us/run").status_code == 404
    assert client.post(f"/api/groups/{JID}/run?send=false").status_code == 200
    eps = wait_done()
    assert eps[0]["status"] == "gerado" and eps[0]["sent"] is False and eps[0]["audio"]
    assert client.get(eps[0]["audio"]).headers["content-type"] == "audio/mpeg"
    assert fake.sent == []  # teste não manda nada no grupo

    assert client.post(f"/api/groups/{JID}/run?send=true").status_code == 200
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
    client.post(f"/api/groups/{JID}/run?send=false")
    time.sleep(0.3)
    assert wait_done()[0]["engine"] == "edge"
    # falha total vira episódio com erro, sem derrubar nada
    def bad(t, s, *a, **k): raise RuntimeError("sem roteiro")
    monkeypatch.setattr(script_writer, "write_script", bad)
    client.post(f"/api/groups/{JID}/run?send=false")
    time.sleep(0.3)
    top = wait_done()[0]
    assert top["status"] == "erro" and "sem roteiro" in top["error"]


def test_schedule_rules():
    g = {"enabled": 1, "post_hour": 19, "post_minute": 0, "last_auto_date": ""}
    at = lambda h, m: datetime(2026, 12, 14, h, m)
    assert not schedule.is_due(g, at(18, 59))
    assert schedule.is_due(g, at(19, 0)) and schedule.is_due(g, at(19, 59))
    assert not schedule.is_due(g, at(20, 0))
    assert not schedule.is_due({**g, "last_auto_date": "2026-12-14"}, at(19, 5))
    assert not schedule.is_due({**g, "enabled": 0}, at(19, 5))
    assert client.post("/api/connect/qr").json()["base64"].startswith("data:image")
