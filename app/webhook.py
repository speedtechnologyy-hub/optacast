"""Lê o aviso (webhook) da Evolution API e extrai a mensagem do grupo."""
import time
from dataclasses import dataclass

from .textutil import clean_sender, phone_digits


@dataclass
class ParsedMessage:
    msg_id: str
    group_jid: str
    sender: str
    text: str
    ts: int
    media: str = ""  # "audio" ou "image" quando dá para entender com IA
    seconds: int = 0
    size: int = 0
    from_me: bool = False
    pid: str = ""   # identificador da pessoa (número ou LID)
    push: str = ""  # nome do perfil, quando veio
    tag: str = ""    # etiqueta da pessoa neste grupo, quando vem na mensagem
    phone: str = ""  # telefone real (só dígitos), quando a Evolution informa


def find_tag(node, depth: int = 0) -> str:
    """Etiqueta de membro do grupo ("memberLabel"), em qualquer ponto da mensagem. Não entra na mensagem citada."""
    if not isinstance(node, dict) or depth > 7:
        return ""
    for k, v in node.items():
        if k.lower() == "memberlabel":
            t = v.get("label") if isinstance(v, dict) else v
            if isinstance(t, str) and t.strip():
                return clean_sender(t)[:40]
    for k, v in node.items():
        if isinstance(v, dict) and k.lower() != "quotedmessage":
            if t := find_tag(v, depth + 1):
                return t
    return ""


def _text_of(message: dict) -> str | None:
    if not isinstance(message, dict):
        return None
    if message.get("conversation"):
        return message["conversation"]
    ext = message.get("extendedTextMessage")
    if isinstance(ext, dict) and ext.get("text"):
        return ext["text"]
    for key, label in (
        ("imageMessage", "mandou uma imagem"),
        ("videoMessage", "mandou um vídeo"),
        ("documentMessage", "mandou um documento"),
    ):
        part = message.get(key)
        if isinstance(part, dict):
            cap = part.get("caption") or ""
            return f"[{label}] {cap}".strip()
    if "audioMessage" in message:
        return "[mandou um áudio]"
    return None  # figurinha, reação, mensagem de sistema etc.


def _int(v) -> int:
    if isinstance(v, dict):
        v = v.get("low")
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _ts_of(data: dict) -> int:
    raw = data.get("messageTimestamp")
    if isinstance(raw, dict):
        raw = raw.get("low") or raw.get("_serialized")
    try:
        value = int(raw)
        return value // 1000 if value > 10_000_000_000 else value
    except (TypeError, ValueError):
        return int(time.time())


def parse_event(payload: dict, owner_name: str = "Eu") -> list[ParsedMessage]:
    event = str(payload.get("event", "")).lower().replace("_", ".")
    if event and event != "messages.upsert":
        return []
    data = payload.get("data")
    items = data if isinstance(data, list) else [data]
    out: list[ParsedMessage] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        key = item.get("key") or {}
        jid = key.get("remoteJid", "")
        if not jid.endswith("@g.us"):
            continue
        text = _text_of(item.get("message") or {})
        if not text:
            continue
        part = key.get("participant") or ""
        pid = part.split("@")[0]
        phone = ""
        for alt in (key.get("participantAlt"), key.get("participantPn"), item.get("senderPn"), part):
            if isinstance(alt, str) and alt.endswith("@s.whatsapp.net"):
                phone = alt.split("@")[0]
                break
        push = "" if key.get("fromMe") else clean_sender(item.get("pushName") or "")
        if phone_digits(push):  # perfil cujo "nome" é o próprio telefone: não serve de nome
            push = ""
        if key.get("fromMe"):
            sender = owner_name  # as minhas mensagens: nunca "Você", que soaria como se falasse com o ouvinte
        else:
            sender = push or pid or "alguém"
        msg = item.get("message") or {}
        media, seconds, size = "", 0, 0
        if isinstance(msg.get("audioMessage"), dict):
            media = "audio"
            seconds = _int(msg["audioMessage"].get("seconds"))
            size = _int(msg["audioMessage"].get("fileLength"))
        elif isinstance(msg.get("imageMessage"), dict):
            media = "image"
            size = _int(msg["imageMessage"].get("fileLength"))
        out.append(
            ParsedMessage(
                msg_id=str(key.get("id") or f"{jid}-{time.time_ns()}"),
                group_jid=jid,
                sender=sender,
                text=text,
                ts=_ts_of(item),
                media=media, seconds=seconds, size=size, from_me=bool(key.get("fromMe")), pid=pid, push=push, phone=phone, tag=find_tag(item),
            )
        )
    return out
