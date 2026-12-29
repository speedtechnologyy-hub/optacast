"""Chaves do Gemini trocadas pelo painel. Ficam só no servidor (arquivo com permissão restrita, fora do backup do banco)
e nunca voltam inteiras para a tela. Sem chave no painel, vale a do .env."""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

_lock = threading.Lock()
_saved: dict[str, str] = {}
_file: Path | None = None
VALID = re.compile(r"[A-Za-z0-9._\-]{20,200}")


def load(data_dir: Path) -> None:
    global _file
    with _lock:
        _file = Path(data_dir) / "keys.json"
        _saved.clear()
        try:
            d = json.loads(_file.read_text())
            _saved.update({k: v for k, v in d.items() if k in ("1", "2") and isinstance(v, str) and v})
        except (OSError, ValueError, AttributeError):
            pass


def save(slot: str, key: str) -> None:
    """Chave vazia volta para a do .env."""
    with _lock:
        new = {**_saved, slot: key}
        new = {k: v for k, v in new.items() if v}
        if _file is not None:
            tmp = _file.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(new, f)
            os.replace(tmp, _file)
        _saved.clear()
        _saved.update(new)


def current(s, slot: str) -> tuple[str, str]:
    """(chave em uso, de onde veio: "painel", "servidor" ou "")."""
    if _saved.get(slot):
        return _saved[slot], "painel"
    env = s.gemini_api_key if slot == "1" else getattr(s, "gemini_api_key_2", "")
    return env or "", "servidor" if env else ""


def in_use(s) -> list[str]:
    return list(dict.fromkeys(k for k in (current(s, "1")[0], current(s, "2")[0]) if k))


def check(key: str) -> str:
    """Confere a chave sem gastar cota (só lista os modelos). Devolve "" se serve, ou o motivo."""
    from google import genai
    from google.genai import types
    try:
        c = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=20_000, retry_options=types.HttpRetryOptions(attempts=1)))
        next(iter(c.models.list()), None)
        return ""
    except Exception as e:  # noqa: BLE001
        t = str(e).lower()
        if any(k in t for k in ("429", "resource_exhausted", "quota")):
            return ""  # a chave existe, só está sem cota agora
        if any(k in t for k in ("api key", "api_key", "401", "403", "permission", "unauthenticated", "invalid")):
            return "O Google não aceitou essa chave. Confira se copiou inteira e se ela está ativa."
        return "Não consegui falar com o Google agora para conferir a chave. Tente de novo em instantes."
