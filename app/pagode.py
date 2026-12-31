"""Pagode do Troféu Vacilão do Dia: a banda é um arquivo enviado pelo dono (só instrumental) e os apresentadores mandam a letra do
dia por cima, no compasso. A voz não é afinada nem distorcida: só entra na hora certa da batida, falada com ritmo e deboche."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np

from .audio import RATE, _read, to_wav
from .jingle import _place, _write


def syllables(text: str) -> int:
    """Conta sílabas como se canta (grupos de vogais; "que o" e "de um" se juntam)."""
    t = re.sub(r"[^a-zà-ú ]", "", text.lower())
    t = re.sub(r"([aeo])\s+(?=[aeoiuáéíóúâêô])", r"\1", t)
    return max(1, len(re.findall(r"[aeiouyáéíóúâêôãõà]+", t.replace("qu", "k").replace("gu", "g"))))


def beat(x: np.ndarray) -> tuple[float, float]:
    """(segundos por batida, onde cai a primeira batida) da banda, pelos ataques dos instrumentos."""
    hop, win = RATE // 100, 1024
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, (0, win)), win)[::hop] * np.hanning(win)
    mag = np.log1p(50 * np.abs(np.fft.rfft(frames, axis=1)))
    flux = np.maximum(0, np.diff(mag, axis=0, prepend=mag[:1])).sum(axis=1)
    flux = np.maximum(0, flux - np.convolve(flux, np.ones(41) / 41, "same"))
    best = (-1.0, .6, 0.0)
    for bpm in np.arange(80, 126, .25):  # um pente na velocidade certa casa com os ataques a música inteira
        p = 6000 / bpm
        at = np.arange(0, len(flux) - 2, p / 4)  # semicolcheias: o que a banda toca o tempo todo
        w = np.where(np.arange(len(at)) % 4 == 0, 1.0, .45)
        for off in np.arange(0, p, 1.0):
            i = np.round(at + off).astype(int)
            ok = i < len(flux)
            score = float((flux[i[ok]] * w[ok]).sum() / w[ok].sum()) * (1 - abs(bpm - 100) / 400)
            if score > best[0]:
                best = (score, p / 100, off / 100)
    _s, period, first = best
    loud = np.flatnonzero(np.abs(x) > np.abs(x).max() * .08)
    start = loud[0] / RATE if len(loud) else 0.0
    return period, first + round(max(0.0, start - first) / period) * period


def split_lines(x: np.ndarray, texts: list[str]) -> list[np.ndarray] | None:
    """A letra vem numa gravação só, com uma pausa por frase: corta nas pausas mais longas. None se não der para confiar."""
    k = int(RATE * .03)
    env = np.convolve(np.abs(x), np.ones(k) / k, "same")
    talk = np.flatnonzero(env > np.percentile(env, 95) * .07)
    if len(talk) < RATE // 2:
        return None
    x, env = x[talk[0]:talk[-1] + 1], env[talk[0]:talk[-1] + 1]
    quiet = np.concatenate([[0], (env < np.percentile(env, 95) * .07).astype(int), [0]])
    d = np.diff(quiet)
    gaps = [(b - a, a, b) for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)) if b - a > .12 * RATE]
    need = len(texts) - 1
    if len(gaps) < need:
        return None
    parts, at = [], 0
    for _n, a, b in sorted(sorted(gaps, reverse=True)[:need], key=lambda g: g[1]):
        parts.append(x[at:a])
        at = b
    parts.append(x[at:])
    rate = [len(p) / RATE / syllables(t) for p, t in zip(parts, texts)]
    return parts if min(rate) > .06 and max(rate) < .7 else None


def _fit(x: np.ndarray, room: float, work: Path, name: str) -> np.ndarray:
    """Tira o silêncio das pontas e acelera ou segura um pouco a frase para caber no compasso, sem mudar o tom."""
    loud = np.flatnonzero(np.abs(x) > np.abs(x).max() * .06)
    x = x[max(0, loud[0] - 120):loud[-1] + 1200] if len(loud) else x
    k = float(np.clip(len(x) / RATE / room, .88, 1.4))
    if abs(k - 1) > .03:
        a, b = work / f"{name}_a.wav", work / f"{name}_b.wav"
        _write(a, x)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(a), "-filter:a", f"atempo={k:.3f}", "-ar", str(RATE), "-ac", "1", str(b)],
                       check=True, timeout=60)
        x = _read(b).astype(float)
    return x / (np.sqrt((x ** 2).mean()) * 8 + 1e-9)


def _room(x: np.ndarray) -> np.ndarray:
    """Um pouco de ambiente, para a voz parecer na roda junto com a banda."""
    out = np.concatenate([x, np.zeros(RATE // 3)])
    for d, g in ((.029, .16), (.047, .12), (.083, .07)):
        i = int(d * RATE)
        out[i:i + len(x)] += x * g
    return out


def make(verses: list[np.ndarray], answer: list[np.ndarray], base: Path, work: Path) -> Path:
    """`verses`: 4 versos e 2 frases de refrão do primeiro apresentador. `answer`: o refrão na voz do outro. Um compasso por frase;
    o refrão volta uma vez com os dois juntos."""
    music = _read(to_wav(base, work / "banda.wav")).astype(float)
    period, first = beat(music)
    bar = period * 4
    if len(music) / RATE < first + 9.5 * bar:  # banda curta: repete em compassos inteiros
        n = max(1, int((len(music) / RATE - first) // bar) - 1)
        a, b = int(first * RATE), int((first + n * bar) * RATE)
        music = np.concatenate([music[:b]] + [music[a:b]] * (int(10 // n) + 1))
    size = int((first + 9.7 * bar) * RATE)
    music = music[:size] / np.abs(music[:size]).max()
    vox, room = np.zeros(size + RATE * 2), bar * .9
    lines = [_fit(v, room, work, f"v{i}") for i, v in enumerate(verses[:6])]
    other = [_fit(v, room, work, f"r{i}") for i, v in enumerate(answer[:2])]
    for i, v in enumerate(lines):
        _place(vox, _room(v), first + (1 + i) * bar)
    for i in range(min(2, len(other))):  # repetição: os dois juntos, sem ficar perfeitamente iguais, como numa roda
        _place(vox, _room(lines[4 + i]) * .7, first + (7 + i) * bar + .025)
        _place(vox, _room(other[i]) * .85, first + (7 + i) * bar)
    vox = vox[:size]
    k = RATE // 5
    talk = np.clip(np.convolve(np.abs(vox), np.ones(k) / k, "same") / .03, 0, 1)
    mix = music * (.8 - .38 * talk) + vox * 1.05
    f = int(bar * .7 * RATE)
    mix[-f:] *= np.linspace(1, 0, f) ** 1.5
    return _write(work / "pagode_pronto.wav", mix * .9 / np.abs(mix).max())
