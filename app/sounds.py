"""Biblioteca de sons de zoeira: os três de sempre mais os que o dono enviar (nome e "quando toca")."""
from __future__ import annotations

import json
import random
import re
import unicodedata
from pathlib import Path

BUILTIN = {
    "rimshot": ("Ba-dum-tss", "alguém deu um corte seco ou uma resposta afiada"),
    "trombone": ("Trombone triste", "alguém soltou uma pérola, se deu mal ou se corrigiu"),
    "socorro": ("Por favor me ajuda", "alguém não conseguiu fazer algo ou pediu ajuda no desespero"),
}
MAX_CUSTOM = 20
PER_EPISODE = 1


def _dir(data_dir: Path) -> Path:
    return Path(data_dir) / "assets"


def path(data_dir: Path, name: str) -> Path:
    return _dir(data_dir) / f"sfx_{name}.mp3"


def customs(data_dir: Path) -> dict[str, dict]:
    try:
        d = json.loads((_dir(data_dir) / "sons.json").read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if re.fullmatch(r"x_[a-z0-9_]{1,40}", k) and isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def save_customs(data_dir: Path, d: dict) -> None:
    _dir(data_dir).mkdir(parents=True, exist_ok=True)
    (_dir(data_dir) / "sons.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def slug(label: str, taken) -> str:
    base = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    base = "x_" + (re.sub(r"[^a-z0-9]+", "_", base).strip("_")[:30] or "som")
    name, n = base, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    return name


def library(data_dir: Path) -> list[dict]:
    """Todos os sons conhecidos; "ready" diz se dá para tocar (tem arquivo, ou o sistema faz um)."""
    out = [{"name": n, "label": lb, "when": w, "custom": path(data_dir, n).exists(), "builtin": n != "socorro", "mine": False}
           for n, (lb, w) in BUILTIN.items()]
    out += [{"name": n, "label": v.get("label", n), "when": v.get("when", ""), "custom": path(data_dir, n).exists(),
             "builtin": False, "mine": True} for n, v in customs(data_dir).items()]
    for x in out:
        x["ready"] = x["custom"] or x["builtin"]
    return out


def is_pagode(name: str) -> bool:
    """Som cujo nome começa com "Pagode": é o do Troféu Vacilão do Dia, toca só depois dele."""
    return str(name or "").startswith("x_pagode")


def is_base(name: str) -> bool:
    """Som cujo nome começa com "Pagode base": só a banda; os apresentadores cantam a letra do dia por cima."""
    return str(name or "").startswith("x_pagode_base")


def pagode_today(data_dir: Path, last_used: set[str]) -> str:
    """O pagode de hoje ("" = nenhum enviado). Com mais de um, não repete o de ontem."""
    ready = [x["name"] for x in library(data_dir) if x["ready"] and is_pagode(x["name"])]
    ready = [n for n in ready if is_base(n)] or ready  # com a banda, a letra é nova todo dia
    return random.choice([n for n in ready if n not in last_used] or ready or [""])


def for_today(data_dir: Path, last_used: set[str]) -> dict[str, str]:
    """Sons liberados hoje (nome -> quando toca). O do último episódio descansa."""
    ready = {x["name"]: x["when"] or x["label"] for x in library(data_dir) if x["ready"] and not is_pagode(x["name"])}
    fresh = {k: v for k, v in ready.items() if k not in last_used}
    return fresh if len(fresh) >= PER_EPISODE else ready
