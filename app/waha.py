"""Segundo motor de WhatsApp (WAHA, motor GOWS/whatsmeow) lendo o mesmo grupo em paralelo à Evolution.

Só RECEBE: guarda as mensagens que a Evolution perdeu. Não envia nada e não mexe na Evolution.
"""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .textutil import clean_sender, phone_digits
from .webhook import ParsedMessage, find_tag

SESSION = "optacast"


def _g(d, *path, default=None):
    for p in path:
        if not isinstance(d, dict):
            return default
        d = d.get(p)
    return default if d is None else d


def _first(*vals) -> str:
    for v in vals:
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _digits(jid: str) -> str:
    return re.sub(r"\D", "", jid.split("@")[0]) if jid else ""


def _media_text(p: dict) -> str:
    mt = str(_g(p, "media", "mimetype", default="") or _g(p, "_data", "mimetype", default="")).lower()
    if mt.startswith("audio"):
        return "[mandou um áudio]"
    if mt.startswith("image"):
        return "[mandou uma imagem]"
    if mt.startswith("video"):
        return "[mandou um vídeo]"
    return "[mandou um documento]"


def parse_waha(payload: dict, owner_name: str = "") -> list[ParsedMessage]:
    """Lê um aviso do WAHA (evento "message") e devolve a mensagem de grupo. Tolerante: o formato varia por motor."""
    if str(payload.get("event", "")).lower() not in ("message", "message.any"):
        return []
    p = payload.get("payload")
    if not isinstance(p, dict) or p.get("fromMe") and p.get("source") == "api":
        return []
    info = _g(p, "_data", "Info", default={}) or _g(p, "_data", "info", default={}) or {}
    chat = _first(_g(info, "Chat"), _g(info, "chat"), p.get("from") if str(p.get("from", "")).endswith("@g.us") else "",
                  p.get("to") if str(p.get("to", "")).endswith("@g.us") else "")
    if not chat.endswith("@g.us"):
        return []
    raw_id = str(p.get("id") or "")
    parts = raw_id.split("_")  # "false_<grupo>@g.us_<ID>_<participante>"
    mid = _first(_g(info, "ID"), _g(info, "Id"), parts[2] if len(parts) >= 3 else "", raw_id)
    if not mid:
        return []
    part_from_id = parts[3] if len(parts) >= 4 else ""
    sender_jid = _first(p.get("participant") if isinstance(p.get("participant"), str) else "",
                        _g(p, "participant", "id"), _g(info, "Sender"), _g(info, "sender"), _g(p, "_data", "author"),
                        part_from_id)
    alt = _first(_g(info, "SenderAlt"), _g(info, "senderAlt"), _g(p, "participant", "pn"))
    push = _first(_g(info, "PushName"), _g(info, "pushName"), _g(p, "_data", "notifyName"), p.get("notifyName"),
                  _g(p, "_data", "pushName"))
    text = _first(p.get("body"), _g(p, "_data", "Message", "conversation"),
                  _g(p, "_data", "Message", "extendedTextMessage", "text"))
    media = ""
    if p.get("hasMedia"):
        mt = str(_g(p, "media", "mimetype", default="")).lower()
        if str(_g(info, "MediaType", default="")).lower() == "sticker" or mt == "image/webp":
            return []  # figurinha não vira assunto (igual à conexão principal)
        label = _media_text(p)
        media = "audio" if "áudio" in label else "image" if "imagem" in label else ""
        text = f"{label} {text}".strip()
    if not text:
        return []
    try:
        ts = int(p.get("timestamp") or time.time())
    except (TypeError, ValueError):
        ts = int(time.time())
    if ts > 10_000_000_000:
        ts //= 1000
    pid = _digits(sender_jid)
    phone = _digits(alt) if alt.endswith("@s.whatsapp.net") or alt.endswith("@c.us") else (
        pid if sender_jid.endswith(("@s.whatsapp.net", "@c.us")) else "")
    push = "" if p.get("fromMe") else clean_sender(push)
    if phone_digits(push):
        push = ""
    sender = owner_name if p.get("fromMe") and owner_name else push or pid or "-"
    secs = _g(p, "_data", "Message", "audioMessage", "seconds", default=0)
    return [ParsedMessage(
        msg_id=mid, group_jid=chat, sender=sender,
        media=media, seconds=secs if isinstance(secs, int) else 0, text=text, ts=ts,
        from_me=bool(p.get("fromMe")), pid=pid, push=push, phone=phone, tag=find_tag(p.get("_data") or {}),
    )]


class Waha:
    """Cliente mínimo da API do WAHA (só o que o painel precisa)."""

    def __init__(self, s):
        self.base = (s.waha_url or "").rstrip("/")
        self.key = s.waha_api_key
        self.hook = f"{s.waha_hook}/webhook/{s.webhook_secret}/waha"

    @property
    def configured(self) -> bool:
        return bool(self.base and self.key)

    def _req(self, method: str, path: str, **kw):
        r = httpx.request(method, self.base + path, headers={"X-Api-Key": self.key, "Accept": "application/json"},
                          timeout=20, **kw)
        r.raise_for_status()
        return r.json() if r.content else {}

    def status(self) -> dict:
        try:
            d = self._req("GET", f"/api/sessions/{SESSION}")
            return {"reachable": True, "exists": True, "status": d.get("status", "?"), "me": d.get("me")}
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return {"reachable": True, "exists": False, "status": "NONE"}
            return {"reachable": True, "exists": False, "status": f"erro {e.response.status_code}"}
        except Exception:  # noqa: BLE001
            return {"reachable": False, "exists": False, "status": "OFFLINE"}

    def start(self) -> dict:
        cfg = {"webhooks": [{"url": self.hook, "events": ["message"],
                             "retries": {"policy": "constant", "delaySeconds": 2, "attempts": 10}}]}
        st = self.status()
        if st["exists"]:
            try:
                self._req("PUT", f"/api/sessions/{SESSION}", json={"name": SESSION, "config": cfg})
            except Exception:  # noqa: BLE001
                pass
            if st["status"] in ("STOPPED", "FAILED"):
                self._req("POST", f"/api/sessions/{SESSION}/start")
        else:
            self._req("POST", "/api/sessions", json={"name": SESSION, "config": cfg})
        return self.status()

    def qr(self) -> str:
        d = self._req("GET", f"/api/{SESSION}/auth/qr")
        data, mt = d.get("data"), d.get("mimetype", "image/png")
        return f"data:{mt};base64,{data}" if data else ""

    def saved_contact(self, pid: str, phone: str = "") -> str:
        """Nome com que a pessoa está salva na agenda do número conectado. Só lê."""
        for cid in ([f"{phone}@c.us"] if phone else []) + ([f"{pid}@lid"] if len(pid) >= 14 else [f"{pid}@c.us"]):
            try:
                d = self._req("GET", "/api/contacts", params={"contactId": cid, "session": SESSION})
            except httpx.HTTPStatusError:
                continue
            name = clean_sender(str((d or {}).get("name") or (d or {}).get("pushname") or ""))
            if name and not phone_digits(name):
                return name
        return ""

    def logout(self) -> None:
        self._req("POST", f"/api/sessions/{SESSION}/logout")


class WahaMedia:
    """Baixa o áudio/imagem de uma mensagem que chegou pela conexão reserva."""

    def __init__(self, s, payload: dict):
        self.base, self.key = (s.waha_url or "").rstrip("/"), s.waha_api_key
        self.media = _g(payload, "payload", "media", default={}) or {}

    def media_base64(self, _msg_id: str) -> tuple[bytes, str]:
        path = urlparse(str(self.media.get("url") or "")).path
        if not path.startswith("/api/files/") or ".." in path:  # só arquivos do nosso próprio serviço
            return b"", ""
        r = httpx.get(self.base + path, headers={"X-Api-Key": self.key}, timeout=60)
        r.raise_for_status()
        return r.content, str(self.media.get("mimetype") or "")


def keep_sample(path: Path, payload: dict, keep: int = 30) -> None:
    """Guarda os últimos avisos crus de grupo, para conferir o formato real do WAHA."""
    try:
        raw = json.dumps(payload, ensure_ascii=False)
        item = payload if len(raw) <= 6000 else {"cortado": raw[:6000]}
        data = json.loads(path.read_text()) if path.exists() else []
        data.append({"t": int(time.time()), "p": item})
        path.write_text(json.dumps(data[-keep:], ensure_ascii=False))
    except Exception:  # noqa: BLE001
        pass
