import hashlib
import hmac
import time

COOKIE = "optacast_session"
TTL = 30 * 24 * 3600


def _key(panel_password: str, webhook_secret: str) -> bytes:
    return hashlib.sha256(f"{panel_password}|{webhook_secret}|optacast".encode()).digest()


def make_token(panel_password: str, webhook_secret: str) -> str:
    exp = str(int(time.time()) + TTL)
    sig = hmac.new(_key(panel_password, webhook_secret), exp.encode(), "sha256").hexdigest()
    return f"{exp}.{sig}"


def check_token(token: str | None, panel_password: str, webhook_secret: str) -> bool:
    if not token or "." not in token or not panel_password:
        return False
    exp, sig = token.split(".", 1)
    good = hmac.new(_key(panel_password, webhook_secret), exp.encode(), "sha256").hexdigest()
    return hmac.compare_digest(sig, good) and exp.isdigit() and int(exp) > time.time()
