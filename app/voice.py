"""Transforma o roteiro em áudio. Gemini primeiro (mais humano); Edge TTS se o Gemini falhar."""
import asyncio
import base64
import logging
import re
import subprocess
import time
from pathlib import Path

from .audio import to_wav
from .config import Settings
from .script_writer import Turn, speakable

log = logging.getLogger("voice")

CHUNK_CHARS = 2200
DEFAULT_STYLE = "conversa natural e descontraída entre amigos"


last_error = [""]  # motivo da última queda do Gemini para o Edge (aparece no painel)


class Segments(list):
    """Lista de wavs em ordem; `sfx_before[i]` diz se toca o efeito de transição antes do trecho i."""

    sfx_before: list[bool]


def _chunks(turns: list[Turn]) -> list[list[Turn]]:
    out: list[list[Turn]] = []
    cur: list[Turn] = []
    size = 0
    for t in turns:
        if cur and (size + len(t.text) > CHUNK_CHARS or t.transition):
            out.append(cur)
            cur, size = [], 0
        cur.append(t)
        size += len(t.text)
    if cur:
        out.append(cur)
    return out


_TTS_FALLBACKS = ("gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview")
_good_model: list[str] = []  # modelo que já funcionou (evita tentar os outros de novo)


def _gemini_call(client, model: str, turns: list[Turn], s: Settings) -> bytes:
    content = [
        {
            "type": "text",
            "text": t.text,
            "annotations": [
                {
                    "type": "speech_metadata",
                    "speaker": t.speaker,
                    "style": t.style or DEFAULT_STYLE,
                }
            ],
        }
        for t in turns
    ]
    interaction = client.interactions.create(
        model=model,
        input=[{"type": "user_input", "content": content}],
        response_format={"type": "audio"},
        generation_config={
            "speech_config": {
                "speakers": [
                    {"speaker": s.host_a, "voice": s.host_a_voice},
                    {"speaker": s.host_b, "voice": s.host_b_voice},
                ]
            }
        },
    )
    return base64.b64decode(interaction.output_audio.data)


def _gemini_chunk(s: Settings, turns: list[Turn]) -> bytes:
    from google import genai
    from google.genai import types

    # a voz do Gemini só existe na API v1beta
    client = genai.Client(api_key=s.gemini_api_key, http_options=types.HttpOptions(api_version="v1beta", timeout=90_000))
    models = list(dict.fromkeys([*_good_model, s.tts_model, *_TTS_FALLBACKS]))
    last: Exception | None = None
    for model in models:
        try:
            raw = _gemini_call(client, model, turns, s)
            _good_model[:] = [model]
            return raw
        except Exception as e:  # noqa: BLE001
            last = e
            if "not found" not in str(e).lower() and "404" not in str(e):
                raise  # outro tipo de erro (cota, chave...): não adianta trocar de modelo
            log.warning("modelo de voz %s indisponível: %s", model, e)
    raise last  # type: ignore[misc]


def _edge_turn(s: Settings, turn: Turn, out_path: Path) -> None:
    import edge_tts

    voice = s.host_a_edge if turn.speaker == s.host_a else s.host_b_edge
    text = re.sub(r"<[^>]+>", " ", turn.text).strip() or "..."

    async def go():
        await asyncio.wait_for(edge_tts.Communicate(text, voice).save(str(out_path)), timeout=90)

    asyncio.run(go())


def _gemini_blocked(err: Exception | None) -> bool:
    """Cota esgotada, limite ou tempo estourado: tentar de novo só atrasa; cai logo na voz de reserva."""
    if err is None:
        return False
    t = f"{type(err).__name__} {err}".lower()
    return any(k in t for k in ("429", "resource_exhausted", "quota", "timeout", "timed out", "deadline"))


def _with_gemini(s: Settings, turns: list[Turn], work: Path) -> Segments:
    wavs = Segments()
    wavs.sfx_before = []
    parts = _chunks(turns)
    for i, chunk in enumerate(parts):
        log.info("voz Gemini: bloco %d de %d", i + 1, len(parts))
        last: Exception | None = None
        for attempt in range(2):
            if _gemini_blocked(last):
                break
            try:
                raw = _gemini_chunk(s, chunk)
                src = work / f"g{i}.raw"
                src.write_bytes(raw)
                wavs.append(to_wav(src, work / f"g{i}.wav"))
                wavs.sfx_before.append(bool(chunk[0].transition) and i > 0)
                last = None
                break
            except Exception as e:  # noqa: BLE001
                last = e
                log.warning("gemini tts bloco %d, tentativa %d: %s", i, attempt + 1, e)
                time.sleep(3)
        if last:
            raise last
    return wavs


def _with_edge(s: Settings, turns: list[Turn], work: Path) -> Segments:
    wavs = Segments()
    wavs.sfx_before = []
    for i, t in enumerate(turns):
        mp3 = work / f"e{i}.mp3"
        _edge_turn(s, t, mp3)
        wavs.append(to_wav(mp3, work / f"e{i}.wav"))
        wavs.sfx_before.append(bool(t.transition) and i > 0)
    return wavs


def apply_pronunciations(text: str, rules: str) -> str:
    """Linhas "Jool = Djul": troca a grafia só para a voz (o texto do episódio não muda)."""
    for line in (rules or "").splitlines():
        if "=" not in line:
            continue
        a, b = (x.strip() for x in line.split("=", 1))
        if a and b:
            text = re.sub(rf"(?<!\w){re.escape(a)}(?!\w)", b, text, flags=re.I)
    return text


def synthesize(turns: list[Turn], s: Settings, work: Path) -> tuple[list[Path], str]:
    """Devolve (lista de wavs em ordem, motor usado). Nunca mistura os dois motores."""
    work.mkdir(parents=True, exist_ok=True)
    for t in turns:
        t.text = apply_pronunciations(speakable(t.text), s.pronunciations) or "..."
    last_error[0] = ""
    try:
        wavs, engine = _with_gemini(s, turns, work), "gemini"
    except Exception as e:  # noqa: BLE001
        log.warning("Gemini TTS falhou (%s). Usando Edge TTS.", e)
        last_error[0] = f"{type(e).__name__}: {e}"[:260]
        wavs, engine = _with_edge(s, turns, work), "edge"
    return _speed_up(s, wavs, work), engine


def _speed_up(s: Settings, wavs: Segments, work: Path) -> Segments:
    """Acelera a fala sem mudar o tom (ffmpeg atempo)."""
    if not 1.01 <= s.voice_speed <= 2.0:
        return wavs
    out = Segments()
    out.sfx_before = wavs.sfx_before
    for i, w in enumerate(wavs):
        dst = work / f"fast{i}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(w), "-filter:a", f"atempo={s.voice_speed}",
             "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(dst)], check=True)
        out.append(dst)
    return out


def check_gemini(s: Settings) -> dict:
    """Pede uma fala curta ao Gemini e devolve {"ok": True} ou o motivo da falha."""
    try:
        raw = _gemini_chunk(s, [
            Turn(s.host_a, "animado", "Boa noite, galera! Bem-vindos a mais um episódio."),
            Turn(s.host_b, "curioso", "Hoje o papo foi animado, hein?"),
        ])
        return {"ok": len(raw) > 1000}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[:400]}
