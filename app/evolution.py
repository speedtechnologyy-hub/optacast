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

    def connection_state(self) -> str:
        r = self.http.get(f"/instance/connectionState/{self.s.evolution_instance}")
        r.raise_for_status()
        d = r.json()
        return (d.get("instance") or {}).get("state") or d.get("state") or "unknown"

    def connect_qr(self) -> dict:
        r = self.http.get(f"/instance/connect/{self.s.evolution_instance}")
        r.raise_for_status()
        d = r.json()
        return {"base64": d.get("base64"), "pairingCode": d.get("pairingCode")}

    def media_base64(self, msg_id: str) -> tuple[bytes, str]:
        """Baixa a mídia (áudio/imagem) de uma mensagem já recebida. Devolve (bytes, mimetype)."""
        r = self.http.post(
            f"/chat/getBase64FromMediaMessage/{self.s.evolution_instance}",
            json={"message": {"key": {"id": msg_id}}, "convertToMp4": False},
        )
        r.raise_for_status()
        d = r.json()
        b64 = d.get("base64") or ""
        if "," in b64[:80]:  # data:...;base64,xxxx
            b64 = b64.split(",", 1)[1]
        return base64.b64decode(b64), str(d.get("mimetype") or "")

    def owner_jid(self) -> str | None:
        """Número do próprio bot (para avisos ao dono)."""
        try:
            r = self.http.get("/instance/fetchInstances", params={"instanceName": self.s.evolution_instance})
            r.raise_for_status()
            data = r.json()
            item = data[0] if isinstance(data, list) and data else {}
            item = item.get("instance", item) if isinstance(item, dict) else {}
            return item.get("ownerJid") or item.get("owner") or None
        except Exception:  # noqa: BLE001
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
