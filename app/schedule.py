from datetime import datetime, timedelta


def skipped_today(group: dict, now: datetime) -> bool:
    """Pausado só por hoje, ou hoje é um dos dias da semana sem episódio (0=segunda ... 6=domingo)."""
    if group.get("skip_date") == now.strftime("%Y-%m-%d"):
        return True
    days = {int(x) for x in str(group.get("skip_days") or "").split(",") if x.strip().isdigit()}
    return now.weekday() in days


def is_due(group: dict, now: datetime) -> bool:
    """O grupo está ligado, não está pausado, ainda não rodou hoje e já passou do horário (até 3h, para recuperar quedas e reinícios)."""
    if not group.get("enabled") or skipped_today(group, now):
        return False
    if group.get("last_auto_date") == now.strftime("%Y-%m-%d"):
        return False
    scheduled = group["post_hour"] * 60 + group["post_minute"]
    current = now.hour * 60 + now.minute
    return 0 <= current - scheduled < 180


def next_run(group: dict, now: datetime) -> datetime | None:
    """Quando sai o próximo episódio automático de verdade (respeita pausa de hoje, dias sem episódio e o que já rodou)."""
    if not group.get("enabled"):
        return None
    if is_due(group, now):
        return now
    for i in range(8):
        day = (now + timedelta(days=i)).replace(hour=group["post_hour"], minute=group["post_minute"], second=0, microsecond=0)
        if day <= now or skipped_today(group, day):
            continue
        if group.get("last_auto_date") == day.strftime("%Y-%m-%d"):
            continue
        return day
    return None
