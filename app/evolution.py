import base64
import logging
from pathlib import Path

import httpx

from .config import Settings

log = logging.getLogger("evolution")


class Evolution:
    def __init__(self, s: Settings):
        self.s = s
        self.http = httpx.Client(
            base_url=s.evolution_url,
            headers={"apikey": s.evolution_api_key},
            timeout=120,
        )

    def groups(self) -> list[dict]:
        r = self.http.get(
            f"/group/fetchAllGroups/{self.s.evolution_instance}",
            params={"getParticipants": "false"},
        )
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else []

    def find_group_jid(self, name: str) -> str | None:
        wanted = name.strip().lower()
        for g in self.groups():
            if str(g.get("subject", "")).strip().lower() == wanted:
                return g.get("id")
        return None

    def send_text(self, jid: str, text: str) -> str | None:
        r = self.http.post(
            f"/message/sendText/{self.s.evolution_instance}",
            json={"number": jid, "text": text},
        )
        r.raise_for_status()
        return _msg_id(r)

    def send_audio(self, jid: str, ogg: Path, mp3: Path) -> str | None:
        """Tenta como mensagem de voz; se a sua versão da API recusar, manda como arquivo mp3."""
        b64 = base64.b64encode(ogg.read_bytes()).decode()
        r = self.http.post(
            f"/message/sendWhatsAppAudio/{self.s.evolution_instance}",
            json={"number": jid, "audio": b64, "encoding": True},
        )
        if r.is_success:
            return _msg_id(r)
        log.warning("sendWhatsAppAudio falhou (%s): %s", r.status_code, r.text[:200])
        b64 = base64.b64encode(mp3.read_bytes()).decode()
        r = self.http.post(
            f"/message/sendMedia/{self.s.evolution_instance}",
            json={
                "number": jid,
                "mediatype": "audio",
                "mimetype": "audio/mpeg",
                "media": b64,
                "fileName": mp3.name,
            },
        )
        r.raise_for_status()
        return _msg_id(r)


def _msg_id(r: httpx.Response) -> str | None:
    try:
        return (r.json().get("key") or {}).get("id")
    except Exception:
        return None
