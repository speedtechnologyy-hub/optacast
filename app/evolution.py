import base64
import logging
from pathlib import Path

import httpx

from .config import Settings

log = logging.getLogger("evolution")


class Evolution:
    def __init__(self, s: Settings, instance: str | None = None, http: httpx.Client | None = None):
        self.s = s
        self.instance = instance or s.evolution_instance
        self.http = http or httpx.Client(
            base_url=s.evolution_url,
            headers={"apikey": s.evolution_api_key},
            timeout=120,
        )

    def for_instance(self, instance: str | None) -> "Evolution":
        """Mesmo servidor, outro número (instância). Sem nome = o número principal."""
        if not instance or instance == self.instance:
            return self
        return Evolution(self.s, instance, self.http)

    def create_instance(self, name: str, webhook_url: str) -> dict:
        """Cria SÓ a instância nova (nunca mexe nas existentes) e liga o webhook de mensagens."""
        r = self.http.post(
            "/instance/create",
            json={"instanceName": name, "integration": "WHATSAPP-BAILEYS", "qrcode": True},
        )
        r.raise_for_status()
        d = r.json()
        hook = {"enabled": True, "url": webhook_url, "events": ["MESSAGES_UPSERT"]}
        w = self.http.post(f"/webhook/set/{name}", json={"webhook": {**hook, "webhookByEvents": False,
                                                                       "webhookBase64": False}})
        if not w.is_success:
            w = self.http.post(f"/webhook/set/{name}", json={**hook, "webhookByEvents": False,
                                                              "webhookBase64": False})
        if not w.is_success:
            log.warning("webhook da instância %s não foi aplicado (%s): %s", name, w.status_code, w.text[:200])
        qr = d.get("qrcode") or {}
        return {"base64": qr.get("base64"), "pairingCode": qr.get("pairingCode"), "webhook_ok": w.is_success}

    def groups(self) -> list[dict]:
        r = self.http.get(
            f"/group/fetchAllGroups/{self.instance}",
            params={"getParticipants": "false"},
        )
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else []

    def find_messages(self, jid: str, since_ts: int, max_pages: int = 25, page_size: int = 100) -> list[dict]:
        """Busca no histórico da própria Evolution as mensagens do grupo (rede de segurança se o webhook falhar).
        Só LÊ; não altera nada na Evolution."""
        out: list[dict] = []
        for page in range(1, max_pages + 1):
            r = self.http.post(
                f"/chat/findMessages/{self.instance}",
                json={"where": {"key": {"remoteJid": jid}}, "page": page, "offset": page_size},
            )
            r.raise_for_status()
            d = r.json()
            box = d.get("messages") if isinstance(d, dict) else d
            recs = box.get("records") if isinstance(box, dict) else box
            if not recs:
                break
            recs = [x for x in recs if isinstance(x, dict)]
            out += recs
            # a Evolution devolve da mais nova para a mais antiga: para quando já passou do começo da janela
            tss = []
            for x in recs:
                try:
                    t = int(x.get("messageTimestamp"))
                    tss.append(t // 1000 if t > 10_000_000_000 else t)
                except (TypeError, ValueError):
                    pass
            if tss and min(tss) < since_ts:
                break
            pages = (box.get("pages") if isinstance(box, dict) else 1) or 1
            if page >= pages:
                break
        return out

    def connection_state(self) -> str:
        r = self.http.get(f"/instance/connectionState/{self.instance}")
        r.raise_for_status()
        d = r.json()
        return (d.get("instance") or {}).get("state") or d.get("state") or "unknown"

    def connect_qr(self) -> dict:
        r = self.http.get(f"/instance/connect/{self.instance}")
        r.raise_for_status()
        d = r.json()
        return {"base64": d.get("base64"), "pairingCode": d.get("pairingCode")}

    def group_participants(self, jid: str) -> list[dict]:
        """Participantes do grupo (liga o identificador interno ao telefone). Só lê."""
        r = self.http.get(f"/group/participants/{self.instance}", params={"groupJid": jid})
        r.raise_for_status()
        d = r.json()
        recs = d.get("participants") if isinstance(d, dict) else d
        return [x for x in (recs or []) if isinstance(x, dict)]

    def contact_name(self, pid: str, phone: str = "") -> str:
        """Nome do perfil de alguém que a Evolution conhece (só lê). Vazio se não achar."""
        ids = [pid + "@lid"] + ([phone + "@s.whatsapp.net"] if phone else []) + [pid + "@s.whatsapp.net"]
        for rid in ids:
            try:
                r = self.http.post(f"/chat/findContacts/{self.instance}", json={"where": {"remoteJid": rid}})
                if not r.is_success:
                    continue
                for c in (r.json() or []):
                    name = (c.get("pushName") or "").strip()
                    if name:
                        return name
            except Exception:  # noqa: BLE001
                continue
        return ""

    def restart(self) -> None:
        """Reinicia SÓ esta instância (não apaga nada, não mexe nas outras)."""
        r = self.http.post(f"/instance/restart/{self.instance}")
        r.raise_for_status()

    def logout(self) -> None:
        """Desconecta SÓ este número da Evolution (depois é preciso ler o QR de novo)."""
        r = self.http.delete(f"/instance/logout/{self.instance}")
        if r.status_code not in (200, 400, 404):  # 400/404: já estava desconectado
            r.raise_for_status()

    def media_base64(self, msg_id: str) -> tuple[bytes, str]:
        """Baixa a mídia (áudio/imagem) de uma mensagem já recebida. Devolve (bytes, mimetype)."""
        r = self.http.post(
            f"/chat/getBase64FromMediaMessage/{self.instance}",
            json={"message": {"key": {"id": msg_id}}, "convertToMp4": False},
        )
        r.raise_for_status()
        d = r.json()
        b64 = d.get("base64") or ""
        if "," in b64[:80]:  # data:...;base64,xxxx
            b64 = b64.split(",", 1)[1]
        return base64.b64decode(b64), str(d.get("mimetype") or "")

    def profile_name(self) -> str:
        """Nome do perfil do número conectado (o seu), se a Evolution informar."""
        try:
            r = self.http.get("/instance/fetchInstances", params={"instanceName": self.instance})
            r.raise_for_status()
            data = r.json()
            item = data[0] if isinstance(data, list) and data else {}
            item = item.get("instance", item) if isinstance(item, dict) else {}
            return (item.get("profileName") or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def all_contacts(self) -> list[dict]:
        """Todos os contatos que a Evolution conhece (nome de perfil por identificador). Só lê."""
        r = self.http.post(f"/chat/findContacts/{self.instance}", json={"where": {}})
        r.raise_for_status()
        d = r.json()
        return [x for x in d if isinstance(x, dict)] if isinstance(d, list) else []

    def owner_jid(self) -> str | None:
        """Número do próprio bot (para avisos ao dono)."""
        try:
            r = self.http.get("/instance/fetchInstances", params={"instanceName": self.instance})
            r.raise_for_status()
            data = r.json()
            item = data[0] if isinstance(data, list) and data else {}
            item = item.get("instance", item) if isinstance(item, dict) else {}
            return item.get("ownerJid") or item.get("owner") or None
        except Exception:  # noqa: BLE001
            return None

    def send_text(self, jid: str, text: str) -> str | None:
        r = self.http.post(
            f"/message/sendText/{self.instance}",
            json={"number": jid, "text": text},
        )
        r.raise_for_status()
        return _msg_id(r)

    def send_image(self, jid: str, img: Path, caption: str = "") -> str | None:
        r = self.http.post(
            f"/message/sendMedia/{self.instance}",
            json={"number": jid, "mediatype": "image", "mimetype": "image/jpeg", "caption": caption,
                  "media": base64.b64encode(img.read_bytes()).decode(), "fileName": img.name},
        )
        r.raise_for_status()
        return _msg_id(r)

    def send_audio(self, jid: str, ogg: Path, mp3: Path) -> str | None:
        """Tenta como mensagem de voz; se a sua versão da API recusar, manda como arquivo mp3."""
        b64 = base64.b64encode(ogg.read_bytes()).decode()
        r = self.http.post(
            f"/message/sendWhatsAppAudio/{self.instance}",
            json={"number": jid, "audio": b64, "encoding": True},
        )
        if r.is_success:
            return _msg_id(r)
        log.warning("sendWhatsAppAudio falhou (%s): %s", r.status_code, r.text[:200])
        b64 = base64.b64encode(mp3.read_bytes()).decode()
        r = self.http.post(
            f"/message/sendMedia/{self.instance}",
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
