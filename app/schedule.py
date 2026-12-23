from datetime import datetime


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
