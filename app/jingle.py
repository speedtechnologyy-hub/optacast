"""Vinheta e música de fundo originais, sintetizadas em código (sem direitos autorais).

Se você colocar `assets/intro.mp3`, `assets/outro.mp3` ou `assets/fundo.mp3`,
esses arquivos têm prioridade sobre os gerados aqui.
"""
import wave
from pathlib import Path

import numpy as np

RATE = 24000


def _write(path: Path, x: np.ndarray) -> Path:
    x = np.clip(x, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return path


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _bell(freq: float, dur: float, amp: float = 1.0) -> np.ndarray:
    """Nota tipo sino/marimba: harmônicos com decaimento rápido."""
    t = np.arange(int(RATE * dur)) / RATE
    env = np.exp(-t * 5.0) * np.minimum(1, t / 0.005)
    x = (
        np.sin(2 * np.pi * freq * t)
        + 0.45 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t * 4)
        + 0.2 * np.sin(2 * np.pi * freq * 3.01 * t) * np.exp(-t * 7)
    )
    return amp * env * x


def _place(buf: np.ndarray, note: np.ndarray, at: float) -> None:
    i = int(at * RATE)
    n = min(len(note), len(buf) - i)
    if n > 0:
        buf[i : i + n] += note[:n]


def make_intro(path: Path) -> Path:
    """Vinheta de abertura (~4 s): arpejo animado + acorde; a voz entra por cima no fim."""
    buf = np.zeros(int(RATE * 4.2))
    for k, m in enumerate([60, 64, 67, 72, 67, 72, 76, 79]):
        _place(buf, _bell(_hz(m), 0.9, 0.5), k * 0.13)
    for k, m in enumerate([48, 48, 55, 55]):
        _place(buf, _bell(_hz(m), 0.7, 0.45), k * 0.26)
    for m in (60, 64, 67, 71, 76, 84):
        _place(buf, _bell(_hz(m), 3.0, 0.28), 1.15)
    _place(buf, _bell(_hz(36), 2.8, 0.5), 1.15)
    t = np.arange(int(RATE * 0.45)) / RATE
    noise = np.random.default_rng(7).standard_normal(len(t))
    k = np.hanning(64)
    noise = np.convolve(noise, k / k.sum(), mode="same")
    _place(buf, noise * (t / 0.45) ** 2 * 0.12, 0.7)
    buf *= 0.9 / max(1e-6, np.abs(buf).max())
    fade = int(RATE * 1.4)
    buf[-fade:] *= np.linspace(1, 0, fade)
    return _write(path, buf)


def make_outro(path: Path) -> Path:
    """Vinheta de encerramento (~3.5 s): arpejo descendente que resolve."""
    buf = np.zeros(int(RATE * 4.0))
    for k, m in enumerate([79, 76, 72, 67]):
        _place(buf, _bell(_hz(m), 0.8, 0.45), k * 0.2)
    for m in (60, 64, 67, 72):
        _place(buf, _bell(_hz(m), 2.6, 0.3), 0.8)
    _place(buf, _bell(_hz(36), 2.4, 0.45), 0.8)
    buf *= 0.9 / max(1e-6, np.abs(buf).max())
    fade = int(RATE * 0.8)
    buf[-fade:] *= np.linspace(1, 0, fade)
    return _write(path, buf)


def make_bed(path: Path, seconds: float = 32.0) -> Path:
    """Música de fundo suave e repetível: pad + pulso leve, 4 acordes em loop."""
    bpm = 96
    beat = 60 / bpm
    bar = 4 * beat
    prog = [
        (48, [60, 64, 67, 71]),  # Cmaj7
        (45, [57, 60, 64, 67]),  # Am7
        (41, [53, 57, 60, 64]),  # Fmaj7
        (43, [55, 59, 62, 65]),  # G7
    ]
    n_bars = int(round(seconds / bar))
    buf = np.zeros(int(RATE * n_bars * bar))
    for b in range(n_bars):
        root, chord = prog[b % 4]
        start = b * bar
        t = np.arange(int(RATE * bar)) / RATE
        pad = np.zeros_like(t)
        for m in chord:
            pad += np.sin(2 * np.pi * _hz(m) * t) + 0.5 * np.sin(2 * np.pi * _hz(m) * 2 * t) * 0.3
        env = np.minimum(1, t / 0.25) * np.minimum(1, (bar - t) / 0.25)
        _place(buf, pad * env * 0.07, start)
        # baixo em colcheias suaves
        for k in range(8):
            _place(buf, _bell(_hz(root), 0.4, 0.22), start + k * beat / 2)
        # notas agudas esparsas (sensação de "groove")
        for k, off in enumerate((0.5, 1.5, 2.5, 3.0)):
            m = chord[(b + k) % 4] + 12
            _place(buf, _bell(_hz(m), 0.5, 0.10), start + off * beat)
    # suaviza e normaliza
    kern = np.hanning(9)
    kern /= kern.sum()
    buf = np.convolve(buf, kern, mode="same")
    buf *= 0.9 / max(1e-6, np.abs(buf).max())
    return _write(path, buf)


def make_sfx(path: Path) -> Path:
    """Efeito curtinho de troca de assunto (~0,9 s): dois "dings" subindo + um sopro suave."""
    buf = np.zeros(int(RATE * 1.0))
    _place(buf, _bell(_hz(88), 0.7, 0.55), 0.0)
    _place(buf, _bell(_hz(93), 0.8, 0.55), 0.13)
    t = np.arange(int(RATE * 0.3)) / RATE
    noise = np.random.default_rng(3).standard_normal(len(t))
    k = np.hanning(48)
    noise = np.convolve(noise, k / k.sum(), mode="same")
    _place(buf, noise * np.sin(np.pi * t / 0.3) * 0.08, 0.0)
    buf *= 0.55 / max(1e-6, np.abs(buf).max())
    fade = int(RATE * 0.25)
    buf[-fade:] *= np.linspace(1, 0, fade)
    return _write(path, buf)
