"""Pagode do Troféu Vacilão do Dia: os próprios apresentadores cantam a letra do dia em cima da banda enviada pelo dono.

A voz do Gemini canta solta, sem banda. Aqui o código acha as sílabas fortes de cada verso, encaixa uma linha por compasso, aproxima as
notas do que a banda toca naquele instante e mistura. Se a gravação não ficar boa, devolve None e toca só a banda."""
from __future__ import annotations

import logging
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

from .audio import RATE, _read, to_wav
from .jingle import _write

log = logging.getLogger("canto")

HOP = 240  # 10 ms
LINES = 4  # versos da estrofe e do refrão; cada um ocupa um compasso, ou dois quando o verso é comprido
STYLE_A = ("CANTANDO de verdade um samba de pagode, com melodia, voz afinada, segurando a última vogal forte de cada verso, "
           "ritmo rápido e animado de roda de samba a 103 BPM, um verso por compasso, debochado, sem falar")
STYLE_B = "cantando o refrão de um pagode, rápido e animado, melodia alegre, debochada, segurando as vogais, sem falar"


# ---------- escuta: volume, ataques das sílabas e notas ----------

def _frames(x: np.ndarray, win: int, hop: int = HOP) -> np.ndarray:
    pad = np.pad(x, (win // 2, win // 2 + hop))
    return np.lib.stride_tricks.sliding_window_view(pad, win)[::hop][:len(x) // hop + 1]


def _mel_bank(n_fft: int, bands: int = 80, top: float = 6000) -> np.ndarray:
    hz = lambda m: 700 * (10 ** (m / 2595) - 1)
    edges = hz(np.linspace(0, 2595 * np.log10(1 + top / 700), bands + 2))
    f = np.fft.rfftfreq(n_fft, 1 / RATE)
    lo, mid, hi = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    return np.maximum(0, np.minimum((f - lo) / (mid - lo), (hi - f) / (hi - mid))) * (2 / (hi - lo))


def _flux(x: np.ndarray) -> np.ndarray:
    win = np.hanning(2048)
    power = np.concatenate([np.abs(np.fft.rfft(part * win, axis=1)) ** 2 @ _mel_bank(2048).T for part in np.array_split(_frames(x, 2048), max(1, len(x) // (RATE * 20)))])
    db = 10 * np.log10(np.maximum(power, 1e-10))
    db = np.maximum(db, db.max() - 80)
    return np.maximum(0, np.diff(db, axis=0, prepend=db[:1])).mean(axis=1)


def _peaks(flux: np.ndarray) -> np.ndarray:
    k = np.ones(21) / 21
    base = np.convolve(flux, k, "same") + .12 * np.percentile(flux, 99.5)
    wide = np.lib.stride_tricks.sliding_window_view(np.pad(flux, 3), 7).max(axis=1)
    out: list[int] = []
    for i in np.flatnonzero((flux >= wide) & (flux > base)):
        if not out or i - out[-1] > 8:
            out.append(int(i))
    return np.array(out, dtype=int)


def _pitch(x: np.ndarray, lo: float = 75, hi: float = 600) -> np.ndarray:
    """Nota (em semitons MIDI) a cada 10 ms, NaN onde não há voz. Autocorrelação normalizada, sem saltos de oitava."""
    win, top = 1200, int(RATE / lo) + 2
    fr = _frames(x, win + top)
    n = 1 << int(np.ceil(np.log2(win + 2 * top)))
    out, prev = np.full(len(fr), np.nan), np.nan
    for s in range(0, len(fr), 1000):
        f = fr[s:s + 1000] - fr[s:s + 1000].mean(axis=1, keepdims=True)
        a = np.fft.irfft(np.fft.rfft(f, n) * np.conj(np.fft.rfft(f[:, :win], n)))[:, :top]
        sq = np.cumsum(np.pad(f ** 2, ((0, 0), (1, 0))), axis=1)
        energy = sq[:, win:win + top] - sq[:, :top]
        r = a / np.sqrt(energy[:, :1] * energy[:, :a.shape[1]] + 1e-9)
        first = int(RATE / hi)
        for i, row in enumerate(r):
            seg = row[first:top - 1]
            pk = np.flatnonzero((seg[1:-1] >= seg[:-2]) & (seg[1:-1] > seg[2:])) + 1
            if not len(pk) or seg[pk].max() < .55 or energy[i, 0] / win < 2e-5:
                prev = np.nan
                continue
            good = pk[seg[pk] > .86 * seg[pk].max()]
            note = 69 + 12 * np.log2(RATE / (good + first) / 440)
            k = 0 if np.isnan(prev) else int(np.argmin(np.abs(note - prev) - 4 * seg[good]))
            j = good[k]
            y0, y1, y2 = seg[j - 1], seg[j], seg[j + 1]
            lag = j + first + .5 * (y0 - y2) / (y0 - 2 * y1 + y2 - 1e-12)
            out[s + i] = prev = 69 + 12 * np.log2(RATE / lag / 440)
    return out


def _notes(m: np.ndarray, least: int = 8) -> list[tuple[int, int, float]]:
    """Trechos em que a voz segura uma nota: (começo, fim, nota), em quadros de 10 ms."""
    out, i = [], 0
    while i < len(m):
        if np.isnan(m[i]):
            i += 1
            continue
        j = i + 1
        while j < len(m) and not np.isnan(m[j]) and abs(m[j] - np.median(m[i:j])) < .8:
            j += 1
        if j - i >= least:
            out.append((i, j, float(np.median(m[i:j]))))
        i = j
    return out


class Take:
    """Uma gravação já analisada."""

    def __init__(self, x: np.ndarray):
        self.x = x.astype("float32")
        self.flux = _flux(self.x)
        self.on = _peaks(self.flux)
        self.midi = _pitch(self.x)
        n = len(self.flux)
        self.midi = np.pad(self.midi, (0, max(0, n - len(self.midi))), constant_values=np.nan)[:n]
        fr = np.pad(self.x, (0, HOP * 2))[:n * HOP].reshape(-1, HOP) if len(self.x) + HOP * 2 >= n * HOP else np.zeros((n, HOP))
        self.env = np.sqrt((fr ** 2).mean(axis=1))
        self.loud = float(np.percentile(self.env, 90)) or 1.0
        self.voice = self.env > .12 * self.loud

    def hold(self, i: int) -> float:
        """Quanto tempo a voz continua depois de um ataque (até 0,8 s): sílaba longa é sílaba cantada."""
        j = i + 4
        while j < len(self.env) and j - i < 84 and self.voice[j] and not np.isnan(self.midi[j]):
            j += 1
        return max(0, j - i - 4) / 100

    def sung(self, a: int, b: int) -> float:
        """Parte do tempo de voz em nota segura. Canto fica bem acima da fala."""
        m = np.where(self.voice[a:b], self.midi[a:b], np.nan)
        return sum(j - i for i, j, _n in _notes(m, 15)) / max(1, int(self.voice[a:b].sum()))


# ---------- corte: estrofe, refrão e linhas ----------

def _syl(text: str) -> int:
    t = re.sub(r"([aeiouáéíóúâêôãõà])\1+", r"\1", re.sub(r"[^a-zà-ú ]", "", text.lower()))
    t = re.sub(r"([aeo])\s+(?=[aeoiuáéíóúâêô])", r"\1", t)
    return max(1, len(re.findall(r"[aeiouyáéíóúâêôãõà]+", t.replace("qu", "k").replace("gu", "g"))))


def split(take: Take, lines: list[str]) -> list[tuple[int, int]] | None:
    """Onde cada linha começa e acaba (em quadros), pelas pausas mais longas perto de onde a letra diz que elas deviam estar."""
    talk = np.flatnonzero(take.voice)
    if len(talk) < 200:
        return None
    a0, b0 = int(talk[0]), int(talk[-1]) + 1
    gaps, i = [], a0
    while i < b0:
        if take.voice[i]:
            i += 1
            continue
        j = i
        while j < b0 and not take.voice[j]:
            j += 1
        if j - i >= 5:
            gaps.append((i, j))
        i = j
    # o cantor às vezes emenda dois versos sem respirar: os vales de volume também servem de corte, mas valem menos
    soft = np.convolve(take.env, np.ones(9) / 9, "same")
    low = np.lib.stride_tricks.sliding_window_view(np.pad(soft, 15, mode="edge"), 31).min(axis=1)
    gaps += [(int(i), int(i) + 1) for i in np.flatnonzero(soft == low) if a0 + 40 < i < b0 - 40 and soft[i] < .6 * take.loud
             and not any(g - 12 <= i <= h + 12 for g, h in gaps)]
    gaps.sort()
    need = len(lines) - 1
    if len(gaps) < need:
        return None
    size = np.array([_syl(t) + .8 for t in lines], float)
    # escolhe as pausas em ordem: longas, e com linhas de duração parecida com a letra
    quiet = sum(j - i for i, j in gaps if j - i > 1)
    unit = (b0 - a0 - .6 * quiet) / size.sum()
    best = {0: [(0.0, a0, [])]}
    for k in range(need):
        nxt: dict[int, tuple] = {}
        for cost, start, cut in best[k]:
            for i, j in gaps:
                if i <= start + 40:
                    continue
                c = cost + 2.2 * np.log((i - start) / (unit * size[k])) ** 2 - (.9 * min(j - i, 60) / 60 if j - i > 1 else -.35)
                if j not in nxt or c < nxt[j][0]:
                    nxt[j] = (c, j, cut + [(i, j)])
        if not nxt:
            return None
        best[k + 1] = list(nxt.values())
    ends = [(c + 2.2 * np.log(max(1, b0 - s) / (unit * size[-1])) ** 2, cut) for c, s, cut in best[need]]
    cut = min(ends)[1]
    edge = [a0] + [v for g in cut for v in g] + [b0]
    return [(edge[2 * k], edge[2 * k + 1]) for k in range(len(lines))]


# ---------- encaixe: sílabas na batida ----------

ACCENT = np.array([-.25, .9, .45, .9, 0, .9, .45, .9, -.05, .9, .45, .9, 0, .9, .45, .9])


def _stress(take: Take, a: int, b: int) -> int:
    """A última sílaba forte da linha: a mais longa da metade final."""
    cand = [i for i in take.on if a + .45 * (b - a) <= i < b - 6] or [i for i in take.on if a <= i < b] or [a + (b - a) // 2]
    return int(max(cand, key=lambda i: take.hold(i) + .012 * take.flux[i] + .1 * (i - a) / (b - a)))


def plan(take: Take, lines: list[tuple[int, int]], step: float, per: int = 1, loose: bool = False) -> tuple[list[int], list[int], float] | None:
    """Em que semicolcheia cai cada sílaba. O fim de cada linha cai na cabeça do compasso seguinte. Devolve também o esforço (menor = melhor)."""
    a, b = lines[0][0], lines[-1][1]
    fix = {_stress(take, *ln): 16 * per * (k + 1) for k, ln in enumerate(lines)}
    os = sorted({int(i) for i in take.on if a <= i <= b and (take.flux[i] > 4.2 or take.hold(i) > .25)} | set(fix))
    os = [i for k, i in enumerate(os) if i in fix or all(abs(i - f) > 7 for f in fix)]
    wt = [min(take.hold(i), .6) / .6 + min(float(take.flux[i]), 12) / 24 for i in os]
    marks = sorted(fix)
    pace = (fix[marks[-1]] - 16 * per) * step * 100 / max(1, marks[-1] - marks[0])
    top = 16 * per * len(lines) + 12
    cost, back = np.full((len(os), top), 1e9), np.zeros((len(os), top), int)
    if os[0] in fix:
        cost[0, 16 * per] = 0
    else:
        for g in range(0, 16 * per - 1):
            cost[0, g] = ACCENT[g % 16] * wt[0]
    for n in range(1, len(os)):
        d = (os[n] - os[n - 1]) / 100
        gap = float((~take.voice[os[n - 1]:os[n]]).mean())
        for g in ([fix[os[n]]] if os[n] in fix else range(1, top)):
            h = np.arange(max(0, g - 30 * per), g)
            r = (g - h) * step / d
            c = cost[n - 1, h] + 4 * (1 - .75 * gap) * np.log(r / pace) ** 2 * min(1, d * 2.2)
            c = np.where((r < (.2 if loose else .38)) | (r > (5 if loose else 2.3) + 3 * gap), 1e9, c)
            k = int(c.argmin())
            cost[n, g], back[n, g] = c[k] + ACCENT[g % 16] * wt[n], h[k]
    g = int(cost[-1].argmin())
    total = cost[-1, g]
    if total > 1e8:
        return None if loose else plan(take, lines, step, per, True)
    path = [g]
    for n in range(len(os) - 1, 0, -1):
        g = int(back[n, g])
        path.append(g)
    return os, path[::-1], float(total / len(os) + 1.5 * abs(np.log(pace)))


def _timeline(take: Take, lines, os, path, step):
    """Pares (tempo na gravação, tempo na música), em segundos, do começo ao fim do trecho."""
    a, b = lines[0][0] / 100 - .05, lines[-1][1] / 100 + .06
    a, b = max(0.0, a), min(len(take.x) / RATE, b)
    src = [a] + [i / 100 for i in os if a + .02 < i / 100 < b - .02] + [b]
    dst = [g * step for i, g in zip(os, path) if a + .02 < i / 100 < b - .02]
    return np.array(src), np.array([dst[0] - (src[1] - a)] + dst + [dst[-1] + (b - src[-2])])


# ---------- banda ----------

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
        at = np.arange(0, len(flux) - 2, p / 4)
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
    return period, first + max(0, round((start - first) / period)) * period


def _chroma(x: np.ndarray) -> np.ndarray:
    """Força de cada uma das 12 notas na banda, 50 vezes por segundo."""
    n = 8192
    f = np.fft.rfftfreq(n, 1 / RATE)
    use = np.flatnonzero((f > 110) & (f < 1800))
    note = 69 + 12 * np.log2(f[use] / 440)
    near = np.round(note).astype(int)
    bank = np.zeros((12, len(use)))
    bank[near % 12, np.arange(len(use))] = np.maximum(0, 1 - 2 * np.abs(note - near))
    out = []
    for part in np.array_split(_frames(x, n, 480), max(1, len(x) // (RATE * 10))):
        mag = np.abs(np.fft.rfft(part * np.hanning(n), axis=1))[:, use]
        out.append(np.sqrt(mag) @ bank.T)
    c = np.concatenate(out)
    return (c / (c.max(axis=1, keepdims=True) + 1e-9)).T


def _key(take: Take, src, dst, at: float, chroma) -> float:
    """Quantos semitons subir ou descer o trecho inteiro para combinar com a banda (no máximo um e meio)."""
    t = np.arange(src[0], src[-1], .03)
    i = (t * 100).astype(int).clip(0, len(take.midi) - 1)
    ok = ~np.isnan(take.midi[i]) & take.voice[i]
    col = ((at + np.interp(t[ok], src, dst)) * 50).astype(int).clip(0, chroma.shape[1] - 1)
    best = (-1e9, 0.0)
    for tr in np.arange(-1.5, 1.51, .25):
        q = (take.midi[i][ok] + tr) % 12
        lo = np.floor(q).astype(int)
        v = chroma[lo % 12, col] * (1 - q + lo) + chroma[(lo + 1) % 12, col] * (q - lo)
        best = max(best, (float(v.mean()) - .004 * abs(tr), float(tr)))
    return best[1]


def _sing(take: Take, src, dst, at: float, chroma) -> np.ndarray:
    """O trecho esticado no compasso, com cada nota puxada de leve para a da banda. O timbre e o balanço da voz ficam."""
    from pedalboard import time_stretch

    tr = _key(take, src, dst, at, chroma)
    n0, n1 = int(src[0] * RATE), int(src[-1] * RATE)
    y = take.x[n0:n1]
    speed = np.diff(src) / np.maximum(np.diff(dst), 1e-3)
    k = speed[(np.searchsorted(src, np.arange(n0, n1) / RATE, "right") - 1).clip(0, len(speed) - 1)]
    w = int(.02 * RATE)
    c = np.cumsum(np.pad(np.pad(k, w, "edge"), (1, 0)))
    k = (c[2 * w + 1:] - c[:-2 * w - 1]) / (2 * w + 1)
    i0 = int(src[0] * 100)
    m = np.where(take.voice, take.midi, np.nan)[i0:int(src[-1] * 100)] + tr
    fix = np.zeros(len(m))
    for i, j, mid in _notes(m):
        q0, q1 = (int((at + np.interp((i0 + v) / 100, src, dst)) * 50) for v in (i, j))
        h = chroma[:, max(0, q0):q1 + 1].mean(axis=1) if q1 >= 0 and q0 < chroma.shape[1] else np.zeros(12)
        goal = max(range(int(mid) - 1, int(mid) + 3), key=lambda z: h[z % 12] - .45 * abs(z - mid))
        fix[i:j] = np.clip(goal - mid, -1, 1) * .8
    fix = np.convolve(np.pad(fix, 4, "edge"), np.ones(9) / 9, "valid") + tr
    pitch = np.interp(np.arange(len(y)) / HOP, np.arange(len(fix)), fix)
    z = time_stretch(y, RATE, stretch_factor=k.astype("float64"), pitch_shift_in_semitones=pitch.astype("float64"), high_quality=True,
                     transient_mode="smooth", retain_phase_continuity=True, preserve_formants=True)[0].astype(float)
    f = int(.015 * RATE)
    z[:f] *= np.linspace(0, 1, f)
    z[-6 * f:] *= np.linspace(1, 0, 6 * f)
    return _level(z)


def _level(z: np.ndarray, to: float = .16) -> np.ndarray:
    on = np.abs(z) > .1 * np.abs(z).max()
    return z * to / (np.sqrt((z[on] ** 2).mean()) + 1e-9) if on.any() else z


def _crowd(shout: np.ndarray) -> np.ndarray:
    """O grito final em várias alturas, levemente fora de tempo, como a roda toda respondendo."""
    from pedalboard import time_stretch

    out = np.zeros(int(len(shout) * 1.1) + RATE // 4)
    for pitch, late, gain, speed in ((0, 0, .55, 1.0), (-12, .02, .6, 1.0), (-5, .035, .4, .98), (-12.2, .05, .4, 1.03), (.15, .06, .35, 1.02), (-7, .028, .4, 1.0)):
        z = time_stretch(shout.astype("float32"), RATE, stretch_factor=speed, pitch_shift_in_semitones=float(pitch), high_quality=True,
                         preserve_formants=pitch > -3)[0]
        z, i = _level(z.astype(float)) * gain, int(late * RATE)
        n = min(len(z), len(out) - i)
        out[i:i + n] += z[:n]
    return out


# ---------- tudo junto ----------

def judge(take: Take, texts: list[str], step: float, short: bool = False):
    """Encaixa um trecho e dá a nota: (esforço, linhas, sílabas, posições, compassos), ou None se não dá para usar."""
    lines = split(take, texts)
    if not lines:
        notes.append("sem versos")
        return None
    sung = take.sung(lines[0][0], lines[-1][1])
    best = None
    for per in (1, 2):  # verso cantado devagar ganha dois compassos; aí o refrão fica só com a primeira metade, para não alongar
        if per == 2 and best and best[0] < .36:
            break
        part = lines[:2] if per == 2 and short else lines
        p = plan(take, part, step, per)
        if p is None:
            continue
        src, dst = _timeline(take, part, p[0], p[1], step)
        warp = np.diff(dst) / np.diff(src)
        rough = float(np.average(np.abs(np.log(np.clip(warp, .2, 5))), weights=np.diff(src)))  # quanto a voz é esticada, em média
        if best is None or rough < best[0]:
            best = (rough, p, part, per)
    if best is None:
        notes.append(f"canto {sung:.2f}, sem encaixe")
        return None
    rough, p, part, per = best
    notes.append(f"canto {sung:.2f}, estica {rough:.2f}, {per} por verso")
    log.info("canto: %s", notes[-1])
    if sung < MIN_SUNG or rough > MAX_ROUGH:
        return None
    return p[2] + rough * 2 - sung, part, p[0], p[1], per * len(part)


MIN_SUNG, MAX_ROUGH = .17, .55  # a fala do podcast dá perto de 0,1 e o canto aprovado deu 0,45


def mix(verse, chorus, shout: np.ndarray | None, band: Path, work: Path, out: Path) -> Path | None:
    """`verse` e `chorus`: lista de (áudio, letra) candidatos, do mesmo trecho; fica o melhor de cada. Um compasso de banda, quatro de
    estrofe, quatro de refrão e o grito final."""
    from pedalboard import Compressor, HighpassFilter, PeakFilter, Pedalboard, Reverb

    music = _read(to_wav(band, work / "canto_banda.wav")).astype(float)
    period, first = beat(music)
    step, bar = period / 4, period * 4
    picks = []
    for short, options in ((False, verse), (True, chorus)):
        ok = []
        for x, texts in options:
            t = Take(x)
            j = judge(t, texts, step, short)
            if j:
                ok.append((j[0], len(ok), t, j))
        if not ok:
            return None
        picks.append(min(ok)[2:])
    sung = sum(p[1][4] for p in picks)  # compassos cantados
    length = 1 + sung + 1.9
    need = int((first + length * bar) * RATE)
    if len(music) < need:  # banda curta: repete em compassos inteiros
        n = int((len(music) / RATE - first) // bar)
        if n < 2:
            return None
        loop = music[int(first * RATE):int((first + n * bar) * RATE)]
        music = np.concatenate([music[:int(first * RATE)]] + [loop] * (int(length // n) + 2))
    last = int((len(music) / RATE - first) / bar - length)
    size = int(length * bar * RATE)
    power = [float((music[int((first + b * bar) * RATE):][:size] ** 2).mean()) for b in range(last + 1)]
    start = first + int(np.argmax(power)) * bar  # a parte mais cheia da banda
    chroma = _chroma(music)
    vox = np.zeros(size + 4 * RATE)

    def place(z: np.ndarray, sec: float) -> None:
        i = max(0, int(sec * RATE))
        vox[i:i + len(z)] += z[:len(vox) - i]

    at = bar
    for take, (_c, lines, os, path, bars) in picks:
        src, dst = _timeline(take, lines, os, path, step)
        place(_sing(take, src, dst, start + at, chroma), at + dst[0])
        at += bars * bar
    if shout is not None and len(shout) > RATE // 4:
        place(_crowd(shout), (1 + sung) * bar + 8 * step)
    fx = Pedalboard([HighpassFilter(150), PeakFilter(350, -2, 1), PeakFilter(3500, 3.5, .9), Compressor(-22, 3, 4, 80),
                     Reverb(room_size=.25, damping=.6, wet_level=.11, dry_level=.95, width=0)])
    vox = _level(fx(vox[None].astype("float32"), RATE)[0][:size].astype(float))
    m = music[int(start * RATE):][:size].copy()
    m *= .16 / np.sqrt((m ** 2).mean())
    spec = np.fft.rfft(m)  # abre espaço só onde mora a voz: a batida não some quando eles cantam
    f = np.fft.rfftfreq(len(m), 1 / RATE)
    middle = np.fft.irfft(spec / np.sqrt(1 + (600 / np.maximum(f, 1)) ** 4) / np.sqrt(1 + (f / 4500) ** 4), len(m))
    e = np.cumsum(np.pad(np.abs(vox), (2401, 2400)))
    talk = np.clip((e[4801:] - e[:-4801]) / 4801 / .05, 0, 1)[:size]
    m = m * (.95 - .2 * talk[:len(m)]) - middle * .38 * talk[:len(m)]
    fade = int(.9 * bar * RATE)
    m[-fade:] *= np.linspace(1, 0, fade) ** 1.3
    y = np.tanh((m + vox[:len(m)]) * 1.25)
    return _write(out, y * .9 / np.abs(y).max())


def drawn(line: str) -> str:
    """Estica a última vogal forte do verso na escrita ("madrugada" vira "madrugaaada"): é o que faz a voz segurar a nota."""
    m = re.search(r"[^\W\d_]+(?=\W*$)", line)
    if not m:
        return line
    w = m[0]
    runs = list(re.finditer(r"[aeiouáéíóúâêôãõà]+", w, re.I))
    if not runs or re.search(r"([aeiouáéíóúâêôãõà])\1\1", w, re.I):
        return line
    mark = next((r for r in runs if re.search(r"[áéíóúâêôãõ]", r[0], re.I)), None)
    end = re.search(r"([rlzxi]|[iu]s?|ns?|[aeo][iu]s?)$", w, re.I)
    weak = re.search(r"[aeo]m$", w, re.I)
    pick = mark or (runs[-1] if (end and not weak) or len(runs) == 1 else runs[-2])
    v = re.search(r"[áéíóúâêôãõ]", pick[0], re.I) or re.search(r"[aeo]", pick[0], re.I) or re.search(r".", pick[0])
    i = m.start() + pick.start() + v.start()
    return line[:i] + line[i] * 3 + line[i + 1:]


_works: list[bool] = []


def _ready() -> bool:
    """Testa a ferramenta de esticar voz num processo à parte: se ela travar neste servidor, o sistema continua de pé."""
    if not _works:
        test = ("import numpy as np; from pedalboard import time_stretch as t, Pedalboard, Reverb; x = np.zeros(9600, 'float32'); n = np.ones(9600)"
                "; t(x, 24000, stretch_factor=n, pitch_shift_in_semitones=n * 0, high_quality=True); Pedalboard([Reverb()])(x[None], 24000)")
        try:
            _works.append(subprocess.run([sys.executable, "-c", test], capture_output=True, timeout=60).returncode == 0)
        except (OSError, subprocess.TimeoutExpired):
            _works.append(False)
    return _works[0]


notes: list[str] = []  # medidas de cada trecho gravado: o painel mostra se não der para cantar
last_error = [""]  # por que o último pagode não saiu cantado, para o painel


def make(song: dict, s, band: Path, work: Path, out: Path) -> Path | None:
    """Grava a letra do dia (um pedido de voz, com duas tentativas de cada parte) e monta o pagode. None = toca só a banda."""
    from . import voice
    from .script_writer import Turn, speakable

    last_error[0] = ""
    try:
        if not _ready():  # sem ela não dá para encaixar: nem gasta a voz
            last_error[0] = "a ferramenta de áudio não roda neste servidor"
            log.warning("canto: %s", last_error[0])
            return None
        say = lambda t: voice.apply_pronunciations(speakable(t), s.pronunciations)
        verse, chorus = [say(t) for t in song["versos"]], [say(t) for t in song["refrao"]]
        sheet = lambda ls: " ".join(drawn(t).rstrip(" ,.!?") + "!" for t in ls) + " <long pause>"
        turns = [Turn(s.host_a, STYLE_A, sheet(verse)), Turn(s.host_b, STYLE_B, sheet(chorus))] * 2
        turns.append(Turn(s.host_a, "gritando junto com a roda de samba, rindo", "Vacilããão!"))
        raw = work / "canto.raw"
        for tries in range(2):  # não ficou bom: grava só mais uma vez, para não gastar a cota da voz
            raw.write_bytes(voice._gemini_chunk(s, turns))
            x = _read(to_wav(raw, work / "canto_voz.wav")).astype(float)
            if done := _fit(x, verse, chorus, band, work, out):
                last_error[0] = ""
                return done
            log.warning("canto: tentativa %d: %s", tries + 1, last_error[0])
        return None
    except Exception as e:  # noqa: BLE001  a cantoria é enfeite: nunca derruba o episódio
        last_error[0] = (f"{type(e).__name__}: {e}" + (f" (antes: {last_error[0]})" if last_error[0] else ""))[:200]
        log.warning("canto: %s", last_error[0])
        return None


def _fit(x: np.ndarray, verse: list[str], chorus: list[str], band: Path, work: Path, out: Path) -> Path | None:
    """Uma gravação inteira (estrofe, refrão, estrofe, refrão, grito) -> pagode pronto, ou None com o motivo em last_error."""
    take = Take(x)
    lines = split(take, [*verse, *chorus, *verse, *chorus, "Vacilão"])
    if not lines:
        last_error[0] = f"não achei os versos na gravação de {len(x) / RATE:.0f} s"
        return None
    cut = lambda a, b: x[max(0, int((lines[a][0] / 100 - .12) * RATE)):int((lines[b][1] / 100 + .15) * RATE)]
    n = LINES
    notes.clear()
    done = mix([(cut(0, n - 1), verse), (cut(2 * n, 3 * n - 1), verse)], [(cut(n, 2 * n - 1), chorus), (cut(3 * n, 4 * n - 1), chorus)],
               cut(4 * n, 4 * n) if lines[-1][1] - lines[-1][0] < 250 else None, band, work, out)
    if not done:
        last_error[0] = "a voz não encaixou na batida (" + "; ".join(notes) + ")"
    return done
