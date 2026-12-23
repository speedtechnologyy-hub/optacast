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


def _ep(freq: float, dur: float, amp: float) -> np.ndarray:
    """Piano elétrico estilo Rhodes (FM suave): timbre quente, ataque macio, decaimento natural."""
    t = np.arange(int(RATE * dur)) / RATE
    idx = 1.6 * np.exp(-t * 5.0)
    x = np.sin(2 * np.pi * freq * t + idx * np.sin(2 * np.pi * freq * t))
    x += 0.25 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t * 6)
    env = np.minimum(1, t / 0.008) * np.exp(-t * 2.4) * np.minimum(1, (dur - t) / 0.15)
    return x * env * amp


def _lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    a = np.exp(-2 * np.pi * cutoff / RATE)
    out = np.empty_like(x)
    y = 0.0
    for i, v in enumerate(x):
        y = (1 - a) * v + a * y
        out[i] = y
    return out


def make_bed(path: Path, seconds: float = 32.0) -> Path:
    """Fundo lo-fi de podcast: piano elétrico com acordes de jazz, baixo, bateria leve e chiado de vinil.

    80 bpm, 4 acordes em loop (Dm9 – G13 – Cmaj9 – Am9), com swing leve. Emenda sem estalo.
    """
    bpm = 80
    beat = 60 / bpm
    bar = 4 * beat
    prog = [
        (38, [57, 60, 64, 67, 72]),  # Dm9  (D F A C E)
        (43, [59, 62, 65, 69, 76]),  # G13
        (36, [55, 59, 62, 64, 71]),  # Cmaj9
        (33, [55, 60, 64, 67, 71]),  # Am9
    ]
    n_bars = max(4, int(round(seconds / bar / 4)) * 4)
    total = int(RATE * n_bars * bar)
    buf = np.zeros(total + RATE * 2)  # sobra para a cauda das notas, que volta ao início
    rng = np.random.default_rng(7)
    swing = 0.08 * beat

    for b in range(n_bars):
        root, chord = prog[b % 4]
        t0 = b * bar
        # acorde: duas batidas "dedilhadas" por compasso, notas levemente desencontradas (humaniza)
        for hit, off in enumerate((0.0, 2.5 * beat + swing)):
            for k, m in enumerate(chord):
                _place(buf, _ep(_hz(m), 2.2 * beat, 0.11), t0 + off + k * 0.018 + rng.uniform(0, 0.006))
        # melodia esparsa e simples
        for off, idx in ((1.0, 4), (3.0, 3)):
            if (b + int(off)) % 3:
                _place(buf, _ep(_hz(chord[idx] + 12), 1.4 * beat, 0.07), t0 + off * beat + swing)
        # baixo
        _place(buf, _ep(_hz(root), 1.8 * beat, 0.30), t0)
        _place(buf, _ep(_hz(root + 7), 1.0 * beat, 0.20), t0 + 2.5 * beat + swing)
        # bateria leve: bumbo 1 e 3, caixa 2 e 4, hi-hat em colcheias com swing
        for k in range(4):
            at = t0 + k * beat
            if k in (0, 2):
                tt = np.arange(int(RATE * 0.25)) / RATE
                kick = np.sin(2 * np.pi * (45 + 70 * np.exp(-tt * 28)) * tt) * np.exp(-tt * 14)
                _place(buf, kick * 0.55, at)
            else:
                tt = np.arange(int(RATE * 0.2)) / RATE
                snare = rng.standard_normal(len(tt)) * np.exp(-tt * 26) * 0.16
                snare += np.sin(2 * np.pi * 190 * tt) * np.exp(-tt * 30) * 0.18
                _place(buf, snare, at)
        for k in range(8):
            at = t0 + k * beat / 2 + (swing if k % 2 else 0)
            tt = np.arange(int(RATE * 0.06)) / RATE
            hat = rng.standard_normal(len(tt)) * np.exp(-tt * 70)
            hat = np.diff(hat, prepend=0)  # realça agudos
            _place(buf, hat * (0.10 if k % 2 else 0.06), at)

    # cauda que passou do fim volta ao começo => loop sem emenda
    tail = buf[total:]
    buf = buf[:total]
    buf[: len(tail)] += tail[: len(buf)]

    buf = _lowpass(buf, 3800)  # som "abafado" de lo-fi
    # chiado de vinil bem baixinho + estalinhos raros
    noise = _lowpass(rng.standard_normal(total), 6000) * 0.012
    pops = (rng.random(total) > 0.99985) * rng.standard_normal(total) * 0.05
    buf = buf + noise + pops
    # leve oscilação de pitch/volume (fita)
    t = np.arange(total) / RATE
    buf *= 1 + 0.03 * np.sin(2 * np.pi * 0.35 * t)
    f = int(RATE * 0.01)
    buf[:f] *= np.linspace(0, 1, f)
    buf[-f:] *= np.linspace(1, 0, f)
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


def _drum(freq0: float, freq1: float, dur: float, amp: float, snare: float = 0.0, seed: int = 1) -> np.ndarray:
    """Tambor sintético: seno que cai de tom (bumbo/tom) + ruído opcional (caixa)."""
    t = np.arange(int(RATE * dur)) / RATE
    f = freq1 + (freq0 - freq1) * np.exp(-t * 22)
    x = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 14)
    if snare:
        n = np.random.default_rng(seed).standard_normal(len(t))
        x = x + snare * n * np.exp(-t * 26)
    return amp * x * np.minimum(1, t / 0.002)


def make_rimshot(path: Path) -> Path:
    """Bateria de piada ("ba-dum-tss", ~1,3 s): dois tons + caixa e prato de ataque."""
    buf = np.zeros(int(RATE * 1.5))
    _place(buf, _drum(190, 110, 0.25, 0.9), 0.0)
    _place(buf, _drum(150, 85, 0.3, 0.95), 0.19)
    _place(buf, _drum(220, 150, 0.2, 0.5, snare=0.9, seed=5), 0.42)  # caixa
    t = np.arange(int(RATE * 1.0)) / RATE
    n = np.random.default_rng(11).standard_normal(len(t))
    n = n - np.convolve(n, np.ones(6) / 6, mode="same")  # tira graves: sobra o "tss"
    _place(buf, n * np.exp(-t * 4.2) * 0.55, 0.42)  # prato
    buf *= 0.7 / max(1e-6, np.abs(buf).max())
    fade = int(RATE * 0.2)
    buf[-fade:] *= np.linspace(1, 0, fade)
    return _write(path, buf)


def _horn(freq_start: float, freq_end: float, dur: float, vib: float = 0.0) -> np.ndarray:
    """Nota de trombone: dente de serra suavizado, com "wah" (filtro abre e fecha) e glissando."""
    n = int(RATE * dur)
    t = np.arange(n) / RATE
    f = np.linspace(freq_start, freq_end, n) * (1 + vib * np.sin(2 * np.pi * 5.5 * t) * (t / dur))
    ph = np.cumsum(f) / RATE
    x = np.zeros(n)
    for h in range(1, 9):  # poucos harmônicos = timbre de metal abafado
        x += np.sin(2 * np.pi * h * ph) / h
    env = np.minimum(1, t / 0.04) * np.minimum(1, (dur - t) / 0.06)
    return x * env


def make_trombone(path: Path) -> Path:
    """Trombone triste ("uóm, uóm, uóm, uóóóm", ~2,6 s) descendo de tom."""
    buf = np.zeros(int(RATE * 2.9))
    notes = [(233, 220, 0.42, 0.0), (220, 208, 0.42, 0.5), (208, 196, 0.42, 1.0), (196, 150, 1.3, 1.5)]
    for k, (f0, f1, d, at) in enumerate(notes):
        _place(buf, _horn(f0, f1, d, vib=0.03 if k == 3 else 0.0), at)
    buf = _lowpass(buf, 1500)
    buf *= 0.6 / max(1e-6, np.abs(buf).max())
    fade = int(RATE * 0.2)
    buf[-fade:] *= np.linspace(1, 0, fade)
    return _write(path, buf)


SFX_MAKERS = {"rimshot": make_rimshot, "trombone": make_trombone}
