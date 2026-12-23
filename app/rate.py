"""Detecta a "surdez" da Evolution: o grupo continua ativo, mas só uma fração das mensagens chega ao sistema."""
import time
from datetime import datetime
from zoneinfo import ZoneInfo

ACTIVE_FROM, ACTIVE_TO = 9, 23  # horas em que o grupo costuma falar


def rate_drop(timestamps: list[int], tz: str, now: float | None = None, window_h: int = 2,
              ratio: float = 0.25, min_baseline: float = 8.0) -> tuple[bool, int, float]:
    """(caiu?, mensagens nas últimas window_h horas, média normal por janela de window_h horas).

    A média considera só mensagens dos 6 dias anteriores em horário ativo (9h-23h). Só avalia se a janela
    atual também está dentro do horário ativo e se o grupo costuma ter movimento (min_baseline)."""
    now = now or time.time()
    zone = ZoneInfo(tz)
    start = now - window_h * 3600
    if datetime.fromtimestamp(start, zone).hour < ACTIVE_FROM or datetime.fromtimestamp(now, zone).hour >= ACTIVE_TO:
        return False, 0, 0.0
    recent = sum(1 for t in timestamps if t >= start)
    hist = [t for t in timestamps if now - 6 * 86400 <= t < start - 3600
            and ACTIVE_FROM <= datetime.fromtimestamp(t, zone).hour < ACTIVE_TO]
    windows = 6 * (ACTIVE_TO - ACTIVE_FROM) / window_h
    baseline = len(hist) / windows
    return (baseline >= min_baseline and recent < ratio * baseline), recent, round(baseline, 1)
