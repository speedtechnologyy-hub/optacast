from datetime import datetime


def is_due(group: dict, now: datetime) -> bool:
    """O grupo está ligado, ainda não rodou hoje e já passou do horário (até 1h de tolerância)."""
    if not group.get("enabled"):
        return False
    if group.get("last_auto_date") == now.strftime("%Y-%m-%d"):
        return False
    scheduled = group["post_hour"] * 60 + group["post_minute"]
    current = now.hour * 60 + now.minute
    return 0 <= current - scheduled < 60
