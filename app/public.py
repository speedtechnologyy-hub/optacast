"""Páginas públicas (só quem tem o link secreto abre): player do episódio e feed RSS do grupo."""
import html
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse

from .config import Settings
from .db import DB


def _base(request: Request, s: Settings) -> str:
    if getattr(s, "public_url", ""):
        return s.public_url.rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost"
    return f"{proto}://{host}"


def _audio_path(ep: dict | None) -> Path | None:
    if not ep or not ep["mp3_path"]:
        return None
    p = Path(ep["mp3_path"])
    return p if p.exists() else None


PAGE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{title}</title>
<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#f0f5f1;
font:16px/1.5 system-ui,sans-serif;color:#14231b}}main{{background:#fff;border:1px solid #e1eae4;
border-radius:20px;padding:28px;width:min(440px,92vw);box-shadow:0 2px 12px rgba(15,60,40,.08)}}
i{{display:grid;place-items:center;width:44px;height:44px;border-radius:12px;background:#0f6b4a;
color:#fff;font-style:normal;font-size:22px;margin-bottom:14px}}h1{{font-size:21px;margin:0 0 4px}}
p{{color:#69796f;margin:0 0 18px;font-size:14px}}audio{{width:100%}}
a{{display:inline-block;margin-top:16px;color:#0f6b4a;font-weight:600;font-size:14px}}</style></head>
<body><main><i>🎙</i><h1>{podcast}</h1><p>{group} · {date}</p>
<audio controls preload="metadata" src="{src}"></audio>
<a href="{src}" download="{fname}">Baixar o áudio</a></main></body></html>"""


def make_router(db: DB, s: Settings) -> APIRouter:
    r = APIRouter()

    @r.get("/e/{token}", response_class=HTMLResponse)
    def episode_page(token: str):
        ep = db.get_episode_by_token(token)
        if not _audio_path(ep):
            raise HTTPException(404)
        g = db.get_group(ep["group_jid"]) or {}
        date = datetime.fromtimestamp(ep["created_at"]).strftime("%d/%m/%Y")
        return PAGE.format(
            title=html.escape(f"{g.get('podcast_name') or s.podcast_name} · {date}"),
            podcast=html.escape(g.get("podcast_name") or s.podcast_name),
            group=html.escape(ep["group_name"] or ""), date=date,
            src=f"/e/{html.escape(token)}/audio.mp3", fname=f"podcast-{date.replace('/', '-')}.mp3",
        )

    @r.get("/e/{token}/audio.mp3")
    def episode_audio(token: str):
        p = _audio_path(db.get_episode_by_token(token))
        if not p:
            raise HTTPException(404)
        return FileResponse(p, media_type="audio/mpeg")

    @r.get("/feed/{token}.xml")
    def feed(token: str, request: Request):
        g = db.group_by_feed_token(token)
        if not g:
            raise HTTPException(404)
        base = _base(request, s)
        podcast = g.get("podcast_name") or s.podcast_name
        title = escape(f"{podcast} — {g['name']}")
        items = []
        for ep in db.list_episodes(g["jid"], limit=40):
            p = _audio_path(ep)
            if not p or ep["status"] not in ("gerado", "enviado"):
                continue
            when = datetime.fromtimestamp(ep["created_at"], timezone.utc)
            url = f"{base}/e/{ep['share_token']}/audio.mp3"
            items.append(
                "<item>"
                f"<title>{escape(podcast)} · {when.astimezone():%d/%m/%Y}</title>"
                f"<description>{escape('Resumo do dia no grupo ' + (g['name'] or ''))} "
                f"({ep['messages']} mensagens)</description>"
                f"<guid isPermaLink=\"false\">optacast-{ep['id']}-{ep['share_token']}</guid>"
                f"<pubDate>{format_datetime(when)}</pubDate>"
                f"<enclosure url=\"{escape(url)}\" length=\"{p.stat().st_size}\" type=\"audio/mpeg\"/>"
                "</item>"
            )
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
            f"<title>{title}</title><link>{escape(base)}</link><language>pt-br</language>"
            f"<description>{title}: o resumo diário do grupo em formato de podcast.</description>"
            "<itunes:explicit>false</itunes:explicit>" + "".join(items) + "</channel></rss>"
        )
        return Response(xml, media_type="application/rss+xml; charset=utf-8")

    return r
