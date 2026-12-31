"""Transforma o roteiro em áudio. Gemini primeiro (mais humano); Edge TTS se o Gemini falhar."""
import asyncio
import base64
import logging
import re
import subprocess
import threading
import time
from pathlib import Path

from .audio import split_at_pauses, to_wav
from .textutil import gemini_keys
from .config import Settings
from .script_writer import Turn, speakable
from .sounds import is_pagode

log = logging.getLogger("voice")

CHUNK_CHARS = 2200
ONE_SHOT_CHARS = 7000  # até aqui, o episódio inteiro vai em UM pedido de voz (gasta menos cota)
HARD_TIMEOUT = 170  # segundos: prazo final por pedido, aconteça o que acontecer dentro do SDK
DEFAULT_STYLE = "conversa natural e descontraída entre amigos"


last_error = [""]  # motivo da última queda do Gemini para o Edge (aparece no painel)


class Segments(list):
    """Lista de wavs em ordem; `sfx_before[i]` diz se toca o efeito de transição antes do trecho i."""

    sfx_before: list[bool]
    sfx_names: list[str]  # efeito de piada antes do trecho i ("" = nenhum)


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


def _with_deadline(fn, seconds: float):
    """Roda fn em outra thread e desiste depois de `seconds` (a thread presa fica para trás)."""
    box: dict = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as e:  # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError(f"a voz do Gemini não respondeu em {int(seconds)} s")
    if "e" in box:
        raise box["e"]
    return box["v"]


def _gemini_chunk(s: Settings, turns: list[Turn]) -> bytes:
    return _with_deadline(lambda: _gemini_chunk_inner(s, turns), HARD_TIMEOUT)


def _gemini_chunk_inner(s: Settings, turns: list[Turn]) -> bytes:
    from google import genai
    from google.genai import types

    # a voz do Gemini só existe na API v1beta
    clients = [genai.Client(api_key=k, http_options=types.HttpOptions(
        api_version="v1beta", timeout=150_000, retry_options=types.HttpRetryOptions(attempts=1)
    )) for k in gemini_keys(s)]
    models = list(dict.fromkeys([s.tts_model, *_good_model, *_TTS_FALLBACKS]))
    last: Exception | None = None
    for model in models:
        for n, client in enumerate(clients):  # a mesma voz nas duas chaves antes de trocar de modelo
            try:
                raw = _gemini_call(client, model, turns, s)
                _good_model[:] = [model]
                return raw
            except Exception as e:  # noqa: BLE001
                last = last if n and last else e
                t = str(e).lower()
                # modelo inexistente ou com a cota do dia esgotada: tenta o próximo (cada modelo tem cota própria)
                if not n and not any(k in t for k in ("not found", "404", "429", "resource_exhausted", "rate limit", "quota")):
                    raise  # outro tipo de erro (chave inválida, rede...): trocar de modelo não ajuda
                log.warning("modelo de voz %s (chave %d) indisponível: %s", model, n + 1, str(e)[:160])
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
    wavs.sfx_names = []
    total = sum(len(t.text) for t in turns)
    parts = [turns] if total <= ONE_SHOT_CHARS else _chunks(turns)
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
                wav = to_wav(src, work / f"g{i}.wav")
                if len(parts) == 1:  # episódio inteiro: corta nas pausas onde entram os efeitos de piada
                    cuts, names, acc = [], [], 0
                    for t in turns:
                        acc += len(t.text)
                        if t.sfx and acc < total:  # o efeito toca DEPOIS desta fala
                            cuts.append(acc / max(1, total))
                            names.append("pagode" if is_pagode(t.sfx) else t.sfx)
                    kept: list[int] = []
                    segs = split_at_pauses(wav, cuts, work, kept=kept)
                    wavs.extend(segs)
                    wavs.sfx_before = [False] * len(segs)
                    wavs.sfx_names = [""] + [names[k] for k in kept][: len(segs) - 1]
                    wavs.sfx_names += [""] * (len(segs) - len(wavs.sfx_names))
                else:
                    wavs.append(wav)
                    wavs.sfx_before.append(False)
                    wavs.sfx_names.append("")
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
    wavs.sfx_names = []
    for i, t in enumerate(turns):
        mp3 = work / f"e{i}.mp3"
        _edge_turn(s, t, mp3)
        wavs.append(to_wav(mp3, work / f"e{i}.wav"))
        wavs.sfx_before.append(False)
        wavs.sfx_names.append("" if not i else "pagode" if is_pagode(turns[i - 1].sfx) else turns[i - 1].sfx)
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


def sing_lines(lines: list[str], singer: str, other: str, s: Settings, work: Path) -> tuple[list, list]:
    """Voz de cada frase do pagode: os 4 versos e o refrão com quem canta, e o refrão de novo com o outro. Se a voz do
    Gemini falhar, usa a de reserva."""
    from . import pagode
    said = [apply_pronunciations(speakable(x), s.pronunciations).rstrip(".,! ") + "!" for x in lines]
    said += said[4:6]
    who = [singer] * len(lines) + [other] * (len(said) - len(lines))
    style = "cantando pagode numa roda de samba, meio falado e meio cantado, debochado, no balanço, sorrindo, com pausa longa no fim da frase"
    try:
        src = work / "canto.raw"
        src.write_bytes(_gemini_chunk(s, [Turn(w, style, x + " <long pause>") for w, x in zip(who, said)]))
        parts = pagode.split_lines(pagode._read(to_wav(src, work / "canto.wav")).astype(float), said)
        if parts:
            return parts[:len(lines)], parts[len(lines):]
        log.warning("pagode: não achei a pausa de cada verso; usando a voz de reserva")
    except Exception as e:  # noqa: BLE001
        log.warning("pagode: voz do Gemini falhou (%s); usando a de reserva", str(e)[:140])
    parts = []
    for i, (w, x) in enumerate(zip(who, said)):
        mp3 = work / f"canto{i}.mp3"
        _edge_turn(s, Turn(w, "", x), mp3)
        parts.append(pagode._read(to_wav(mp3, work / f"canto{i}.wav")).astype(float))
    return parts[:len(lines)], parts[len(lines):]


def _speed_up(s: Settings, wavs: Segments, work: Path) -> Segments:
    """Acelera a fala sem mudar o tom (ffmpeg atempo)."""
    if not 1.01 <= s.voice_speed <= 2.0:
        return wavs
    out = Segments()
    out.sfx_before = wavs.sfx_before
    out.sfx_names = getattr(wavs, "sfx_names", [""] * len(wavs))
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
