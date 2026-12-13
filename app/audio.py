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


def build_episode(
    voice_wavs: list[Path], work: Path, assets_dir: Path, out_base: Path
) -> tuple[Path, Path]:
    """Junta vinheta + falas + vinheta e gera .ogg (mensagem de voz) e .mp3 (reserva)."""
    parts: list[Path] = []
    for stem in ("intro",):
        a = find_asset(assets_dir, stem)
        if a:
            parts.append(to_wav(a, work / f"{stem}.wav"))
    parts.extend(voice_wavs)
    outro = find_asset(assets_dir, "outro")
    if outro:
        parts.append(to_wav(outro, work / "outro.wav"))
    full = concat_wavs(parts, work / "full.wav")
    ogg = out_base.with_suffix(".ogg")
    mp3 = out_base.with_suffix(".mp3")
    _ffmpeg("-i", str(full), "-c:a", "libopus", "-b:a", "32k", "-ar", "24000", "-ac", "1", str(ogg))
    _ffmpeg("-i", str(full), "-c:a", "libmp3lame", "-b:a", "64k", str(mp3))
    return ogg, mp3
