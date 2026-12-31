"""Pagode da Zoeira: a banda é tocada em código e a voz do apresentador é afinada na melodia. Tudo original e de graça.

A letra chega falada pela voz do podcast, uma frase por vez. Aqui cada sílaba vai para a hora certa do compasso e
para a nota certa (PSOLA: muda tom e duração sem mudar o timbre), e entra por cima de cavaquinho, surdo, pandeiro e tamborim."""
from __future__ import annotations

import re
import wave
from pathlib import Path

import numpy as np

from .jingle import RATE, _drum, _hz, _place, _write

BPM = 98
BEAT = 60 / BPM
BAR = 4 * BEAT
STEP = BEAT / 4  # semicolcheia
# notas da melodia em semitons acima da tônica: 4 versos e 2 frases de refrão
VERSES = ([7, 7, 9, 7, 4, 4, 7, 4], [4, 4, 7, 9, 9, 7, 4, 9], [9, 9, 12, 9, 5, 5, 9, 5], [5, 5, 7, 5, 2, 2, -1, 2])
CHORUS = ([12, 12, 11, 12, 9, 7, 4, 7], [9, 9, 5, 2, 7, 5, 2, 0])
I, VI7, II, V7 = (0, 4, 7), (9, 13, 16, 19), (2, 5, 9), (7, 11, 14, 17)


def syllables(text: str) -> int:
    """Conta sílabas como se canta (grupos de vogais; "que o" e "de um" se juntam)."""
    t = re.sub(r"[^a-zà-ú ]", "", text.lower())
    t = re.sub(r"([aeo])\s+(?=[aeoiuáéíóúâêô])", r"\1", t)
    return max(1, len(re.findall(r"[aeiouyáéíóúâêôãõà]+", t.replace("qu", "k").replace("gu", "g"))))


# ---------------------------------------------------------------- voz
def _pitch(x: np.ndarray, hop: int) -> np.ndarray:
    """Tom da voz a cada `hop` amostras (0 = sem tom), por autocorrelação."""
    win = int(RATE * .04)
    lo, hi = int(RATE / 420), int(RATE / 70)
    pad = np.concatenate([np.zeros(win), x, np.zeros(win * 2)])
    out = np.zeros(len(x) // hop + 1)
    top = float(np.sqrt((x ** 2).mean())) or 1e-6
    for i in range(len(out)):
        f = pad[win + i * hop - win // 2: win + i * hop + win // 2 + hi]
        a = f[:win]
        if np.sqrt((a ** 2).mean()) < top * .2:
            continue
        a = a - a.mean()
        c = np.correlate(f, a, "valid")[:hi + 1]
        e = np.sqrt(np.convolve(f ** 2, np.ones(win), "valid")[:hi + 1] * (a ** 2).sum()) + 1e-9
        r = c / e
        k = lo + int(np.argmax(r[lo:hi]))
        if r[k] > .55:
            near = np.flatnonzero(r[lo:k + 1] > r[k] * .93)  # o primeiro pico bom: evita cair uma oitava
            j = lo + int(near[0]) if len(near) else k
            while j + 1 < hi and r[j + 1] > r[j]:
                j += 1
            out[i] = RATE / j
    v = out.copy()
    for i in range(2, len(v) - 2):  # tira erro isolado
        g = out[i - 2:i + 3]
        g = g[g > 0]
        v[i] = np.median(g) if len(g) >= 3 else 0
    return v


def _nuclei(x: np.ndarray, want: int) -> list[int]:
    """Onde está o meio de cada sílaba (picos de volume), no máximo `want`."""
    k = int(RATE * .045)
    w = np.hanning(k)
    env = np.convolve(np.abs(x), w / w.sum(), "same")
    peaks = [i for i in range(1, len(env) - 1, 1) if env[i] >= env[i - 1] and env[i] > env[i + 1] and env[i] > env.max() * .12]
    gap, chosen = len(x) / max(1, want) * .5, []
    for i in sorted(peaks, key=lambda i: -env[i]):
        if all(abs(i - j) > gap for j in chosen):
            chosen.append(i)
        if len(chosen) == want:
            break
    return sorted(chosen) or [len(x) // 2]


def _slots(n: int) -> list[float]:
    """Semicolcheia de cada sílaba: balanço de samba, com a última segurando até o fim do compasso."""
    base = {1: [0], 2: [0, 6], 3: [0, 4, 7], 4: [0, 3, 6, 9], 5: [0, 3, 5, 7, 10], 6: [0, 2, 4, 6, 8, 11], 7: [0, 2, 3, 5, 7, 9, 11],
            8: [0, 2, 3, 5, 6, 8, 10, 11], 9: [0, 1, 3, 4, 6, 7, 9, 10, 12]}
    return base[n] if n in base else [i * 12 / (n - 1) for i in range(n)]


def sing(x: np.ndarray, text: str, tune: list[int], tonic: float, shift: int = 0) -> np.ndarray:
    """Uma frase falada vira uma frase cantada de um compasso."""
    loud = np.flatnonzero(np.abs(x) > np.abs(x).max() * .04)
    x = x[max(0, loud[0] - 240): loud[-1] + 480] if len(loud) else x
    hop = RATE // 200
    f0 = _pitch(x, hop)
    nuc = _nuclei(x, min(14, syllables(text)))
    n = len(nuc)
    slots = _slots(n)
    size = int((BAR - STEP * .6) * RATE)
    at = [int((s * STEP + .07) * RATE) for s in slots]
    tin = np.array([0, *nuc, len(x)], float)
    tout = np.array([0, *at, size], float)
    for i in range(1, len(tout)):
        tout[i] = max(tout[i], tout[i - 1] + 1)
    note = [tune[round(i * (len(tune) - 1) / max(1, n - 1))] if n > 1 else tune[-1] for i in range(n)]
    edges = [0] + [(at[i] + at[i + 1]) / 2 - .03 * RATE for i in range(n - 1)] + [size]
    # alvo de tom ao longo da saída, com passagem curta entre as notas e vibrato na última
    grid = np.arange(0, size + hop, hop)
    goal = np.array([note[min(n - 1, max(0, int(np.searchsorted(edges, g, "right")) - 1))] for g in grid], float)
    k = 9
    goal = np.convolve(np.pad(goal, k // 2, "edge"), np.ones(k) / k, "valid")
    tail = np.clip((grid - at[-1] - .15 * RATE) / (.25 * RATE), 0, 1)
    goal += .35 * tail * np.sin(2 * np.pi * 5.6 * grid / RATE)
    hz = tonic * 2 ** ((goal + shift) / 12)
    # marcas de período na voz falada
    voiced, marks, i = np.interp(np.arange(len(x)), np.arange(len(f0)) * hop, f0 > 0) > .5, [], 0
    med = float(np.median(f0[f0 > 0])) if (f0 > 0).any() else 150.0
    while i < len(x):
        f = f0[min(len(f0) - 1, i // hop)] if voiced[i] else 0
        p = int(RATE / f) if f else int(RATE * .006)
        if f:
            a, b = max(0, i - p // 4), min(len(x), i + p // 4 + 1)
            i = a + int(np.argmax(x[a:b]))
        if not marks or i > marks[-1][0]:
            marks.append((i, p, bool(f)))
            i += p
        else:
            i = marks[-1][0] + p
    pos = np.array([m[0] for m in marks])
    out = np.zeros(size + RATE)
    t = 0.0
    while t < size:
        src = float(np.interp(t, tout, tin))
        c, p, v = marks[int(np.argmin(np.abs(pos - src)))]
        a, b = c - p, c + p
        g = np.zeros(2 * p)
        aa, bb = max(0, a), min(len(x), b)
        g[aa - a: bb - a] = x[aa:bb]
        j = int(t) - p
        g = g * np.hanning(2 * p)
        s0 = max(0, -j)
        out[j + s0: j + 2 * p] += g[s0:]
        t += RATE / float(np.interp(t, grid, hz)) if v else p
    out = out[:size]
    f = int(.02 * RATE)
    out[:f] *= np.linspace(0, 1, f)
    out[-3 * f:] *= np.linspace(1, 0, 3 * f)
    _ = med
    return out / (np.sqrt((out ** 2).mean()) * 7 + 1e-9)


def tonic_for(voices: list[np.ndarray]) -> float:
    """Tom da música perto da voz de quem canta: um pouco acima da fala, como todo mundo canta."""
    f = np.concatenate([_pitch(v, RATE // 100) for v in voices])
    f = f[f > 0]
    med = float(np.median(f)) if len(f) else 130.0
    midi = round(69 + 12 * np.log2(med / 440) + 2.5 - 6)  # 6 = altura média da melodia
    return _hz(midi)


# ---------------------------------------------------------------- banda
def _pluck(freq: float, dur: float, amp: float, seed: int, bright: float = .5) -> np.ndarray:
    """Corda dedilhada (Karplus-Strong): cavaquinho e baixo."""
    n, p = int(RATE * dur), max(2, int(round(RATE / freq)))
    noise = np.random.default_rng(seed).uniform(-1, 1, p)
    if bright < .5:
        noise = np.convolve(np.tile(noise, 3), np.ones(9) / 9, "same")[p:2 * p]
    rows, cur = [], noise
    damp = .5 ** (p / RATE / (.16 if bright >= .5 else .3))
    for _ in range(n // p + 1):
        rows.append(cur)
        cur = damp * (bright * cur + (1 - bright) * np.roll(cur, 1)) if bright >= .5 else damp * .5 * (cur + np.roll(cur, 1))
    x = np.concatenate(rows)[:n]
    return amp * x * np.minimum(1, (n - np.arange(n)) / (.02 * RATE))


def _noise(dur: float, decay: float, amp: float, seed: int) -> np.ndarray:
    t = np.arange(int(RATE * dur)) / RATE
    x = np.random.default_rng(seed).standard_normal(len(t))
    x = x - np.convolve(x, np.ones(5) / 5, "same")
    return amp * x * np.exp(-t * decay)


def band(bars: list[tuple], tonic: float, soft_from: int = 1) -> np.ndarray:
    """`bars`: um ou dois acordes por compasso. O primeiro é a chamada; o último, o breque final."""
    buf = np.zeros(int((len(bars) * BAR + 2.2) * RATE))
    cav = tonic
    while cav < 250:
        cav *= 2
    low = tonic
    while low > 82:
        low /= 2
    seed = 0
    for b, chords in enumerate(bars):
        t0, last = b * BAR, b == len(bars) - 1
        if last:  # breque: todo mundo junto
            for k, s in enumerate((0, 3, 6)):
                for q, m in enumerate((0, 4, 7, 12)):
                    _place(buf, _pluck(cav * 2 ** (m / 12), .3 if k < 2 else 1.6, .2, 900 + q + k), t0 + s * STEP + q * .008)
                _place(buf, _drum(95, 55, .45, .75), t0 + s * STEP)
                _place(buf, _noise(.25, 22, .22, k), t0 + s * STEP)
            break
        for s in range(16):
            at, ch = t0 + s * STEP + (.012 if s % 2 else 0), chords[min(len(chords) - 1, s * len(chords) // 16)]
            seed += 1
            _place(buf, _noise(.09, 60 if s % 4 else 34, .10 if s % 4 in (0, 3) else .05, seed), at)  # pandeiro: platinelas
            if s % 4 == 0:
                _place(buf, _drum(210, 150, .1, .16), at)
            if s in (0, 2, 4, 7, 9, 11, 14):  # tamborim
                _place(buf, _drum(900, 760, .05, .09) + _noise(.05, 90, .035, seed + 5000), at)
            if s in (4, 12):  # surdo: o dois forte
                _place(buf, _drum(88, 56, .5, .62), at)
            if s in (0, 8):
                _place(buf, _drum(110, 74, .16, .26), at)
            if s in (3, 6, 10, 11, 14):  # tantã
                _place(buf, _drum(180, 120, .16, .15), at)
            if s in (0, 3, 6, 8, 10, 13):  # cavaquinho
                for q, m in enumerate(ch):
                    m = m - 12 if m > 12 else m
                    _place(buf, _pluck(cav * 2 ** (m / 12), .2 if s != 0 else .3, .13, seed * 7 + q), at + q * .006)
            if s in (0, 6, 8, 14):  # baixo de sete cordas
                m = ch[0] % 12 + (7 if s in (6, 14) else 0)
                _place(buf, _pluck(low * 2 ** ((m - 12 if m > 9 else m) / 12), .32, .5, seed * 11, .3), at)
    return buf


def _room(x: np.ndarray) -> np.ndarray:
    out = np.concatenate([x, np.zeros(RATE // 2)])
    for d, g in ((.031, .20), (.047, .16), (.083, .11), (.131, .07)):
        k = int(d * RATE)
        out[k:k + len(x)] += x * g
    return out


def make(lines: list[tuple[str, np.ndarray]], path: Path) -> Path:
    """`lines`: 4 versos e 2 frases de refrão, cada uma (texto, voz falada). O refrão volta uma vez, com coro."""
    voices = [v for _t, v in lines]
    tonic = tonic_for(voices)
    bars = [(I, V7), (I,), (VI7,), (II,), (V7,), (I, VI7), (II, V7), (I, VI7), (II, V7), (I,)]
    music = band(bars, tonic)
    vox = np.zeros(len(music) + RATE)
    for i, (text, v) in enumerate(lines[:6]):
        tune = VERSES[i] if i < 4 else CHORUS[i - 4]
        _place(vox, _room(sing(v, text, tune, tonic)), (1 + i) * BAR)
        if i >= 4:  # repetição com coro: a mesma voz, dobrada fora do tempo e do tom
            _place(vox, _room(sing(v, text, tune, tonic)), (3 + i) * BAR)
            for det, late, g in ((.13, .018, .5), (-.14, .031, .5), (-5, .024, .35)):
                _place(vox, g * _room(sing(v, text, [n + det for n in tune], tonic)), (3 + i) * BAR + late)
    vox = vox[:len(music)]
    mix = music / np.abs(music).max() * .65 + vox * .95
    mix *= .85 / np.abs(mix).max()
    f = int(.3 * RATE)
    mix[-f:] *= np.linspace(1, 0, f)
    return _write(path, mix)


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
    cuts = sorted(sorted(gaps, reverse=True)[:need], key=lambda g: g[1])
    parts, at = [], 0
    for _n, a, b in cuts:
        parts.append(x[at:a])
        at = b
    parts.append(x[at:])
    rate = [len(p) / RATE / syllables(t) for p, t in zip(parts, texts)]
    return parts if min(rate) > .06 and max(rate) < .7 else None


def read(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32768
