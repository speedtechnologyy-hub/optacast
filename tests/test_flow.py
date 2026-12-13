import math
import os
import struct
import subprocess
import time
import wave

os.environ.update(
    WEBHOOK_SECRET="segredo", GROUP_JID="123@g.us", EVOLUTION_URL="http://evo.test",
    EVOLUTION_API_KEY="k", EVOLUTION_INSTANCE="podcast", GEMINI_API_KEY="x",
    MIN_MESSAGES="3",
)
import tempfile
os.environ["DATA_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from app import main, pipeline, script_writer, voice  # noqa: E402
from app.script_writer import Turn  # noqa: E402


def tone(path, seconds=0.5, freq=440):
    n = int(24000 * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / 24000))) for i in range(n)))


def event(msg_id, text, jid="123@g.us", from_me=False, ts=None):
    return {"event": "messages.upsert", "data": {
        "key": {"remoteJid": jid, "fromMe": from_me, "id": msg_id, "participant": "5511999@s.whatsapp.net"},
        "pushName": "Ana", "message": {"conversation": text},
        "messageTimestamp": ts or int(time.time()) - 60}}


client = TestClient(main.app)


def post(payload, secret="segredo"):
    return client.post(f"/webhook/{secret}/messages-upsert", json=payload)


def test_webhook_rules():
    assert post(event("a1", "oi"), secret="errado").status_code == 404
    assert post(event("a1", "oi")).status_code == 200
    post(event("a1", "oi duplicada"))                # mesmo id: não duplica
    post(event("o1", "outro grupo", jid="999@g.us"))  # outro grupo: não guarda
    post({"event": "messages.upsert", "data": {"key": {"remoteJid": "123@g.us", "id": "s1"}, "message": {"stickerMessage": {}}}})
    post(event("a2", "tudo bem?")); post(event("a3", "bora jogar hoje"))
    rows = main.db.messages_between("123@g.us", 0, int(time.time()) + 10)
    assert [r[1] for r in rows] == ["oi", "tudo bem?", "bora jogar hoje"]


def fake_turns(s, transcript):
    return [Turn("Caio", "animado", "Fala galera! <laugh>"), Turn("Bia", "curiosa", "O que rolou hoje?")]


class FakeEvo:
    def __init__(self): self.sent = []
    def send_text(self, jid, text): self.sent.append(("text", text)); return "T1"
    def send_audio(self, jid, ogg, mp3): self.sent.append(("audio", ogg.stat().st_size)); return "A1"


def test_episode_gemini(monkeypatch):
    monkeypatch.setattr(script_writer, "write_script", fake_turns)
    def fake_chunk(s, turns):
        tone(main.S.data_dir / "tmp.wav"); return (main.S.data_dir / "tmp.wav").read_bytes()
    monkeypatch.setattr(voice, "_gemini_chunk", fake_chunk)
    evo = FakeEvo()
    r = pipeline.run_episode(main.S, main.db, evo)
    assert r["status"] == "enviado" and r["voz"] == "gemini"
    assert [k for k, _ in evo.sent] == ["text", "audio"] and evo.sent[1][1] > 1000
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", r["arquivo"]]))
    assert dur > 0.4
    # o que o bot mandou não entra no próximo resumo, e a janela avançou
    post({"event": "messages.upsert", "data": {"key": {"remoteJid": "123@g.us", "fromMe": True, "id": "A1"}, "message": {"audioMessage": {}}}})
    assert main.db.messages_between("123@g.us", int(time.time()) - 5, int(time.time()) + 5) == []
    assert pipeline.run_episode(main.S, main.db, evo)["status"] == "poucas_mensagens"


def test_fallback_to_edge(monkeypatch):
    monkeypatch.setattr(script_writer, "write_script", fake_turns)
    monkeypatch.setattr(voice.time, "sleep", lambda s: None)
    def boom(s, turns): raise RuntimeError("RESOURCE_EXHAUSTED")
    def fake_edge(s, turn, out):
        tone(out.with_suffix(".wav")); out.write_bytes(out.with_suffix(".wav").read_bytes())
    monkeypatch.setattr(voice, "_gemini_chunk", boom)
    monkeypatch.setattr(voice, "_edge_turn", fake_edge)
    r = pipeline.run_episode(main.S, main.db, FakeEvo(), dry=True, force=True)
    assert r["status"] == "gerado" and r["voz"] == "edge"
