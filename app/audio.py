import subprocess
import wave
from pathlib import Path

RATE = 24000
SOLO = 5.0  # segundos da banda sozinha, depois que o vencedor do troféu é chamado


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True, timeout=600)


def to_wav(src: Path, dst: Path) -> Path:
    """Converte qualquer áudio para wav mono 24 kHz 16 bits."""
    _ffmpeg("-i", str(src), "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", str(dst))
    return dst


def concat_wavs(parts: list[Path], dst: Path, gap_seconds: float = 0.2) -> Path:
    silence = b"\x00\x00" * int(RATE * gap_seconds)
    with wave.open(str(dst), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        for i, p in enumerate(parts):
            with wave.open(str(p), "rb") as w:
                out.writeframes(w.readframes(w.getnframes()))
            if i < len(parts) - 1:
                out.writeframes(silence)
    return dst


def find_asset(assets_dir, stem: str) -> Path | None:
    """Procura vinheta/fundo em uma ou mais pastas (a primeira que tiver o arquivo vence)."""
    dirs = assets_dir if isinstance(assets_dir, (list, tuple)) else [assets_dir]
    for d in dirs:
        for ext in (".mp3", ".wav", ".ogg", ".m4a"):
            p = Path(d) / f"{stem}{ext}"
            if p.exists():
                return p
    return None


def split_at_pauses(wav: Path, fractions: list[float], work: Path, window: float = 3.0,
                    kept: "list[int] | None" = None, min_pause: float = 0.2) -> list[Path]:
    """Divide uma fala longa em trechos, cortando SÓ em pausas de verdade perto de cada posição estimada.

    `fractions` são posições (0 a 1) do começo de cada trecho novo. Se não houver uma pausa real por perto,
    aquela posição é descartada (melhor sem efeito do que cortar uma fala no meio).
    Devolve len(cortes)+1 arquivos; `kept` recebe quais posições pedidas viraram corte.
    """
    import numpy as np

    x = _read(wav)
    n = len(x)
    k = max(1, int(RATE * 0.04))
    env = np.convolve(np.abs(x), np.ones(k) / k, mode="same")
    thr = max(0.003, 0.06 * float(np.percentile(env, 95)))
    quiet = env < thr
    pauses: list[tuple[int, int]] = []  # (centro, duração) de cada pausa de verdade
    i = 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            if (j - i) / RATE >= min_pause:
                pauses.append(((i + j) // 2, j - i))
            i = j
        else:
            i += 1
    cuts: list[int] = []
    for fi, f in enumerate(fractions):
        c, w = int(f * n), int(window * RATE)
        cand = [(dur / RATE - 0.12 * abs(pos - c) / RATE, pos) for pos, dur in pauses if abs(pos - c) <= w]
        if not cand:
            continue
        pos = max(cand)[1]
        if (not cuts or pos - cuts[-1] > 2 * RATE) and pos > 2 * RATE and n - pos > 2 * RATE:
            cuts.append(pos)
            if kept is not None:
                kept.append(fi)  # qual das posições pedidas virou corte de verdade
    if not cuts:
        return [wav]
    out: list[Path] = []
    bounds = [0, *cuts, n]
    for i in range(len(bounds) - 1):
        seg = x[bounds[i]: bounds[i + 1]]
        dst = work / f"{wav.stem}_p{i}.wav"
        with wave.open(str(dst), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(seg, -1, 1) * 32767).astype("<i2").tobytes())
        out.append(dst)
    return out


def _assemble_speech(wavs, marks, sfx, names=None, effects=None, where=None, solo=SOLO):
    """Junta os trechos de fala; entre trechos pode entrar um efeito (`names[i]` = efeito antes do trecho i)."""
    import numpy as np

    gap = np.zeros(int(RATE * 0.2), dtype="float32")
    out: list = []
    for i, w in enumerate(wavs):
        if i:
            eff = effects.get(names[i]) if (names and effects and i < len(names) and names[i]) else None
            if names and i < len(names) and names[i] in ("entra", "banda") and where is not None:
                hold = int(RATE * (0.35 if names[i] == "entra" else solo))  # a banda entra por baixo do troféu; depois toca sozinha
                where.append((names[i], sum(map(len, out)), hold))
                out += [np.zeros(hold, dtype="float32"), _read(w)]
                continue
            if eff is not None and where is not None and (names[i] == "pagode" or names[i].startswith("audio_")):
                where.append((names[i], sum(map(len, out)) + int(RATE * 0.18), len(eff)))
            if eff is not None:  # efeito de piada: um respiro, o efeito, e a fala seguinte
                out += [np.zeros(int(RATE * 0.18), dtype="float32"), eff, np.zeros(int(RATE * 0.12), dtype="float32")]
            elif marks[i] and sfx is not None:
                out += [np.zeros(int(RATE * 0.12), dtype="float32"), sfx,
                        np.zeros(int(RATE * 0.05), dtype="float32")]
            else:
                out.append(gap)
        out.append(_read(w))
    return np.concatenate(out) if out else np.zeros(1, dtype="float32")


def _read(wav: Path):
    import numpy as np

    with wave.open(str(wav), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("float32") / 32768


def _duck_curve(voice, n_total: int, offset: int):
    """0 = sem ninguém falando, 1 = falando. Sobe rápido, desce devagar (música volta nas pausas)."""
    import numpy as np

    step = RATE // 100  # 100 pontos por segundo
    m = len(voice) // step
    env = np.abs(voice[: m * step]).reshape(m, step).mean(axis=1)
    env = np.convolve(env, np.ones(8) / 8, mode="same")
    speaking = np.clip(env / 0.02, 0, 1)
    out = np.zeros(m, dtype="float32")
    cur = 0.0
    for i, v in enumerate(speaking):
        cur += (v - cur) * (0.35 if v > cur else 0.025)
        out[i] = cur
    xs = (np.arange(m) * step + offset) / RATE
    ts = np.arange(n_total) / RATE
    return np.interp(ts, xs, out, left=0.0, right=0.0).astype("float32")


def build_episode(
    voice_wavs: list[Path],
    work: Path,
    assets_dir: Path,
    out_base: Path,
    bg_music: bool = True,
    bg_volume: float = 0.08,
    pagode: "Path | None" = None,
    band: "Path | None" = None,
    clips: "dict[str, Path] | None" = None,
    song: "Path | None" = None,
) -> tuple[Path, Path]:
    """Vinheta + conversa + vinheta, com música de fundo contínua que abaixa quando alguém fala.

    A voz entra por cima do fim da vinheta e a vinheta final cobre o fim da conversa.
    Saída: .ogg (voz do WhatsApp) e .mp3 (reserva / player do painel).
    """
    import numpy as np

    from . import jingle

    def asset(stem: str, make) -> "np.ndarray":
        a = find_asset(assets_dir, stem)
        return _read(to_wav(a, work / f"{stem}.wav") if a else make(work / f"{stem}.wav"))

    # sem "bip" de transição: soava por cima da fala. O corte entre trechos agora é só uma pausa curta.
    marks = [False] * len(voice_wavs)
    sfx = None
    names = getattr(voice_wavs, "sfx_names", None)
    effects = {}
    for nm in {n for n in (names or []) if n and n not in ("entra", "banda") and n not in (clips or {})}:
        def _none(_p, nm=nm):  # sem arquivo enviado e sem versão sintética: sem efeito
            raise FileNotFoundError(nm)

        try:
            eff = asset(f"sfx_{nm}", jingle.SFX_MAKERS.get(nm, _none))
            pk = float(np.abs(eff).max()) or 1.0
            effects[nm] = eff * (0.85 / pk)  # arquivos enviados vêm em volumes bem diferentes: nivela
        except Exception:  # noqa: BLE001  efeito é enfeite: nunca derruba o episódio
            pass
    effects.pop("pagode", None)
    if pagode:
        x = _read(to_wav(pagode, work / "sfx_pagode.wav"))
        effects["pagode"] = x * (0.85 / (float(np.abs(x).max()) or 1.0))
    for nm, f in (clips or {}).items():  # voz real de alguém do grupo, no mesmo volume dos apresentadores
        if f.exists():
            x, ref = _read(to_wav(f, work / f"{nm}_ok.wav")), np.concatenate([_read(w) for w in voice_wavs])
            loud = lambda v: float(np.sqrt((v[np.abs(v) > 0.01] ** 2).mean())) if (np.abs(v) > 0.01).any() else 1.0
            effects[nm] = np.clip(x * min(8.0, 1.05 * loud(ref) / loud(x)), -0.95, 0.95).astype("float32")
    where: list = []
    sung = _read(song) if band and song else None  # o pagode cantado, já com a banda junto
    solo = len(sung) / RATE + 0.25 if sung is not None else SOLO
    voice = _assemble_speech(voice_wavs, marks, _read(sfx) if sfx else None, names, effects, where, solo)
    if sung is not None:
        on = lambda v: v[np.abs(v) > 0.02]
        ref = on(voice)
        sung = sung * (1.25 * float(np.sqrt((ref ** 2).mean())) / float(np.sqrt((on(sung) ** 2).mean()))) if len(ref) else sung
        sung = np.tanh(sung)
    if band and not any(n == "banda" for n, _a, _b in where):
        where.append(("banda", len(voice), int(RATE * solo)))
        voice = np.concatenate([voice, np.zeros(int(RATE * solo), dtype="float32")])
    if pagode and not any(n == "pagode" for n, _a, _b in where):  # não achou a pausa certa no meio: a música fecha o episódio
        where.append(("pagode", len(voice) + int(RATE * 0.2), len(effects["pagode"])))
        voice = np.concatenate([voice, np.zeros(int(RATE * 0.2), dtype="float32"), effects["pagode"]])
    intro = asset("intro", jingle.make_intro)
    outro = np.zeros(int(RATE * 1.6), dtype="float32") if band else asset("outro", jingle.make_outro)  # a banda fecha o episódio

    lead = int(min(2.8, len(intro) / RATE * 0.7) * RATE)  # onde a voz começa
    out_at = lead + len(voice) - int(0.8 * RATE)  # onde a vinheta final começa
    total = max(out_at + len(outro), lead + len(voice)) + int(0.3 * RATE)
    mix = np.zeros(total, dtype="float32")
    mix[lead : lead + len(voice)] += voice

    duck = _duck_curve(voice, total, lead)
    music = np.zeros(total, dtype="float32")
    music[: len(intro)] += intro * 0.9
    music[out_at : out_at + len(outro)] += outro * 0.9
    music *= 1.0 - 0.75 * duck  # vinhetas abaixam um pouco sob a voz
    if bg_music:
        bed = asset("fundo", jingle.make_bed)
        rms = float(np.sqrt((bed ** 2).mean())) or 1.0
        bed = bed * (0.11 / rms)  # nivela músicas de qualquer volume
        bed = np.clip(bed, -1.0, 1.0)
        loop = np.tile(bed, total // len(bed) + 1)[:total]
        fade = np.ones(total, dtype="float32")
        f = int(1.5 * RATE)
        fade[:f] = np.linspace(0, 1, f)
        tail = min(total, int(3.0 * RATE))
        fade[-tail:] *= np.linspace(1, 0, tail)
        gain = (0.28 * (1 - duck) + bg_volume * duck) * fade  # alto nas pausas, baixinho na fala
        tune = min((at for n, at, _l in where if n in ("entra", "banda")), default=None)
        for nm, at, n in where:  # o fundo cala enquanto toca o pagode ou um áudio de verdade
            if nm in ("entra", "banda"):
                at, n = tune, total
            a, b, r = lead + at, lead + at + n, int(0.4 * RATE)
            hush = np.interp(np.arange(total), [a - r, a, b - r, b], [1.0, 0.0, 0.0, 1.0])
            gain = gain * hush
        music += loop * gain
    mix += music
    if band:
        at = lead + min(a for n, a, _l in where if n in ("entra", "banda"))
        x = _read(to_wav(band, work / "banda.wav")).copy()
        x = x[:total - at] * (0.16 / (float(np.sqrt((x ** 2).mean())) or 1.0))
        g = 1.0 - 0.8 * duck[at:at + len(x)]  # baixinha sob a fala, cheia quando ninguém fala
        r, f = int(0.25 * RATE), min(len(x) // 3, int(1.8 * RATE))
        x[:r] *= np.linspace(0, 1, r)
        x[-f:] *= np.linspace(1, 0, f)
        if sung is not None:  # na hora do canto a banda é a do próprio pagode; a de baixo para e volta fraquinha na despedida
            go = lead + next(a for n, a, _l in where if n == "banda")
            r = int(0.3 * RATE)
            g = g * np.interp(np.arange(at, at + len(x)), [go - r, go, go + len(sung) - r, go + len(sung) + r], [1.0, 0.0, 0.0, 0.5])
            mix[go:go + len(sung)] += sung[:total - go]
        mix[at:at + len(x)] += x * g
    peak = float(np.abs(mix).max())
    if peak > 0.95:
        mix *= 0.95 / peak

    full = work / "full.wav"
    with wave.open(str(full), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((mix * 32767).astype("<i2").tobytes())
    ogg = out_base.with_suffix(".ogg")
    mp3 = out_base.with_suffix(".mp3")
    # padroniza o volume (-16 LUFS, como os podcasts) e corta graves de ruído
    norm = "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11"
    _ffmpeg("-i", str(full), "-af", norm, "-c:a", "libopus", "-b:a", "32k", "-ar", "24000",
            "-ac", "1", str(ogg))
    _ffmpeg("-i", str(full), "-af", norm, "-c:a", "libmp3lame", "-b:a", "64k", "-ar", "24000",
            "-ac", "1", str(mp3))
    return ogg, mp3
