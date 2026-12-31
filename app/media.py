"""Entende áudios e imagens do grupo com o Gemini (transcreve / descreve) para o podcast comentar."""
import logging
import threading
import time

from .config import Settings
from .textutil import gemini_keys
from .db import DB
from .evolution import Evolution
from .webhook import ParsedMessage

log = logging.getLogger("media")

MAX_AUDIO_SECONDS = 240
MAX_AUDIO_BYTES = 12 * 1024 * 1024
MAX_IMAGE_BYTES = 6 * 1024 * 1024
MAX_TEXT = 700

PROMPTS = {
    "audio": (
        "Transcreva este áudio de WhatsApp em português do Brasil, de forma fiel e natural. "
        "Se a fala for longa, resuma mantendo o essencial (no máximo 600 caracteres). "
        "Responda SOMENTE com o texto. Se não houver fala (só música ou ruído), responda: (sem fala)"
    ),
    "image": (
        "Descreva em UMA frase curta, em português do Brasil, o que aparece nesta imagem de WhatsApp. "
        "Se houver texto legível importante (print, aviso, promoção), resuma o conteúdo. "
        "Não identifique pessoas pelo rosto. Responda SOMENTE com a descrição."
    ),
}

_lock = threading.Lock()
_busy: dict[str, threading.Lock] = {}
_done: dict[str, int] = {}
_quota = {"day": "", "n": 0}


def _allow_today(limit: int) -> bool:
    day = time.strftime("%Y-%m-%d")
    with _lock:
        if _quota["day"] != day:
            _quota["day"], _quota["n"] = day, 0
        if _quota["n"] >= limit:
            return False
        _quota["n"] += 1
        return True


def understand(s: Settings, kind: str, data: bytes, mime: str) -> str:
    return " ".join(ask_about(s, data, mime, PROMPTS[kind]).split())[:MAX_TEXT]


def ask_about(s: Settings, data: bytes, mime: str, prompt: str) -> str:
    """Uma pergunta sobre um áudio ou uma imagem, para a IA leve."""
    from google import genai
    from google.genai import types

    # áudio e imagem usam a IA leve: a cota da principal fica guardada para escrever o roteiro
    light = [x.strip() for x in (s.text_fallbacks or "").split(",") if "lite" in x]
    last: Exception | None = None
    for model in light or [s.text_model]:
        for key in gemini_keys(s):
            try:
                resp = genai.Client(api_key=key).models.generate_content(
                    model=model, contents=[types.Part.from_bytes(data=data, mime_type=(mime or "").split(";")[0] or "audio/ogg"), prompt])
                return resp.text or ""
            except Exception as e:  # noqa: BLE001
                last = e
    raise last or RuntimeError("sem modelo para mídia")


def worth_processing(s: Settings, m: ParsedMessage) -> bool:
    if not (s.media_ai and s.gemini_api_key and m.media):
        return False
    if m.media == "audio":
        return m.seconds <= MAX_AUDIO_SECONDS and (not m.size or m.size <= MAX_AUDIO_BYTES)
    return not m.size or m.size <= MAX_IMAGE_BYTES


def _default_mime(kind: str, mime: str) -> str:
    mime = (mime or "").split(";")[0].strip()
    if mime:
        return mime
    return "audio/ogg" if kind == "audio" else "image/jpeg"


def process(s: Settings, db: DB, evo: Evolution, m: ParsedMessage) -> None:
    """Roda em segundo plano: baixa a mídia, entende e troca o texto da mensagem guardada."""
    with _lock:
        one = _busy.setdefault(m.msg_id, threading.Lock())
        while len(_busy) > 500:
            _busy.pop(next(iter(_busy)))
    with one:  # a mesma mensagem chega pelas duas conexões: só uma gasta cota; a outra entra se a primeira falhar
        if m.msg_id not in _done and _process(s, db, evo, m):
            _done[m.msg_id] = 1
            while len(_done) > 2000:
                _done.pop(next(iter(_done)))


def _process(s: Settings, db: DB, evo: Evolution, m: ParsedMessage) -> bool:
    if not _allow_today(s.media_max_per_day):
        log.info("limite diário de mídia atingido; deixando %s como está", m.msg_id)
        return False
    try:
        data, mime = evo.media_base64(m.msg_id)
        limit = MAX_AUDIO_BYTES if m.media == "audio" else MAX_IMAGE_BYTES
        if not data or len(data) > limit:
            return False
        text = understand(s, m.media, data, _default_mime(m.media, mime))
        if not text:
            return False
        if m.media == "audio":
            new = f"[áudio] {text}"
        else:
            caption = m.text.split("]", 1)[-1].strip()
            new = f"[imagem: {text}]" + (f" {caption}" if caption else "")
        db.update_message_text(m.msg_id, new)
        log.info("mídia %s entendida (%d caracteres)", m.media, len(text))
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("não consegui entender a mídia %s: %s", m.msg_id, e)
    return False
