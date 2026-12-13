import subprocess
import wave
from pathlib import Path

RATE = 24000


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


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


def find_asset(assets_dir: Path, stem: str) -> Path | None:
    for ext in (".mp3", ".wav", ".ogg", ".m4a"):
        p = assets_dir / f"{stem}{ext}"
        if p.exists():
            return p
    return None


def _duration(wav: Path) -> float:
    with wave.open(str(wav), "rb") as w:
        return w.getnframes() / w.getframerate()


def mix_bed(voice: Path, bed: Path, dst: Path, volume: float) -> Path:
    """Coloca a música de fundo (em loop) baixinho por baixo da conversa."""
    dur = _duration(voice)
    fade_out = min(2.5, max(0.5, dur / 4))
    _ffmpeg(
        "-i", str(voice),
        "-stream_loop", "-1", "-i", str(bed),
        "-filter_complex",
        f"[1:a]volume={volume},afade=t=in:d=1.5,atrim=0:{dur + 1.5:.2f},"
        f"afade=t=out:st={dur + 1.5 - fade_out:.2f}:d={fade_out:.2f}[b];"
        "[0:a][b]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[m]",
        "-map", "[m]", "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", str(dst),
    )
    return dst


def build_episode(
    voice_wavs: list[Path],
    work: Path,
    assets_dir: Path,
    out_base: Path,
    bg_music: bool = True,
    bg_volume: float = 0.14,
) -> tuple[Path, Path]:
    """Vinheta + conversa (com música de fundo) + vinheta -> .ogg (voz do WhatsApp) e .mp3."""
    from . import jingle

    def asset(stem: str, make) -> Path:
        a = find_asset(assets_dir, stem)
        if a:
            return to_wav(a, work / f"{stem}.wav")
        return make(work / f"{stem}.wav")

    speech = concat_wavs(voice_wavs, work / "fala.wav")
    if bg_music:
        bed = asset("fundo", jingle.make_bed)
        speech = mix_bed(speech, bed, work / "fala_fundo.wav", bg_volume)
    parts = [asset("intro", jingle.make_intro), speech, asset("outro", jingle.make_outro)]
    full = concat_wavs(parts, work / "full.wav", gap_seconds=0.15)
    ogg = out_base.with_suffix(".ogg")
    mp3 = out_base.with_suffix(".mp3")
    _ffmpeg("-i", str(full), "-c:a", "libopus", "-b:a", "32k", "-ar", "24000", "-ac", "1", str(ogg))
    _ffmpeg("-i", str(full), "-c:a", "libmp3lame", "-b:a", "64k", str(mp3))
    return ogg, mp3
