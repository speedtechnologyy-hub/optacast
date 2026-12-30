import re
import os
from dataclasses import dataclass
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# Abertura padrão: neutra, igual para qualquer grupo (nunca vem do .env: cada grupo é um podcast próprio).
DEFAULT_INTRO = (
    "🎙 *A HORA MAIS AGUARDADA DO DIA CHEGOU!* 🎙\n\n✨ {podcast} ✨\n\n"
    "🔥 O que rolou de mais importante no grupo hoje\n"
    "💬 As melhores discussões e insights\n"
    "📊 Resumo completo para quem perdeu alguma coisa"
)


@dataclass(frozen=True)
class Settings:
    evolution_url: str
    evolution_api_key: str
    evolution_instance: str
    webhook_secret: str
    panel_password: str
    gemini_api_key: str
    gemini_api_key_2: str  # segunda chave (opcional): entra quando a cota da primeira acaba
    text_model: str
    text_fallbacks: str
    tts_model: str
    podcast_name: str
    host_a: str
    host_a_voice: str
    host_a_edge: str
    host_b: str
    host_b_voice: str
    host_b_edge: str
    owner_name: str
    tz: str
    post_hour: int
    post_minute: int
    min_messages: int
    retention_days: int
    episode_retention_days: int
    intro_text: str
    data_dir: Path
    assets_dir: Path
    public_url: str
    tone: str
    pronunciations: str
    internal_url: str
    waha_url: str
    waha_hook: str
    waha_api_key: str
    voice_speed: float
    max_words: int
    max_words_busy: int
    busy_messages: int
    text_summary: bool
    map_threshold: int
    top_title: str
    media_ai: bool
    media_max_per_day: int
    alert_number: str
    weekly_day: int
    sign_off: str
    bg_music: bool
    bg_volume: float
    deadline: float = 0.0  # hora limite (time.time) para a IA de texto responder; 0 = sem limite


def get_settings() -> Settings:
    base = Path(__file__).resolve().parent.parent
    return Settings(
        evolution_url=_env("EVOLUTION_URL").rstrip("/"),
        evolution_api_key=_env("EVOLUTION_API_KEY"),
        evolution_instance=_env("EVOLUTION_INSTANCE"),
        webhook_secret=_env("WEBHOOK_SECRET"),
        panel_password=_env("PANEL_PASSWORD"),
        gemini_api_key=_env("GEMINI_API_KEY"),
        gemini_api_key_2=_env("GEMINI_API_KEY_2", ""),
        text_model=_env("GEMINI_TEXT_MODEL", "gemini-3.8-flash"),
        text_fallbacks=_env("GEMINI_TEXT_FALLBACKS", "gemini-3.6-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"),
        tts_model=_env("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts"),
        podcast_name=_env("PODCAST_NAME", "Papo do Dia"),
        host_a=_env("HOST_A_NAME", "Caio"),
        host_a_voice=_env("HOST_A_VOICE", "Puck"),
        host_a_edge=_env("HOST_A_EDGE_VOICE", "pt-BR-AntonioNeural"),
        host_b=_env("HOST_B_NAME", "Bia"),
        host_b_voice=_env("HOST_B_VOICE", "Kore"),
        host_b_edge=_env("HOST_B_EDGE_VOICE", "pt-BR-FranciscaNeural"),
        owner_name=_env("OWNER_NAME", "Eu"),
        tz=_env("TZ", "America/Sao_Paulo"),
        post_hour=int(_env("POST_HOUR", "19")),
        post_minute=int(_env("POST_MINUTE", "0")),
        min_messages=int(_env("MIN_MESSAGES", "5")),
        retention_days=int(_env("RETENTION_DAYS", "7")),
        episode_retention_days=int(_env("EPISODE_RETENTION_DAYS", "14")),
        intro_text=DEFAULT_INTRO,
        data_dir=Path(_env("DATA_DIR", str(base / "data"))),
        assets_dir=Path(_env("ASSETS_DIR", str(base / "assets"))),
        media_ai=_env("MEDIA_AI", "1").lower() not in ("0", "false", "nao", "não", "off"),
        media_max_per_day=int(_env("MEDIA_MAX_PER_DAY", "40")),
        alert_number=re.sub(r"\D", "", _env("ALERT_NUMBER", "")),
        weekly_day=int(_env("WEEKLY_DAY", "6")),
        public_url=_env("PUBLIC_URL", ""),
        tone=_env("TONE", ""),
        pronunciations=_env("PRONUNCIATIONS", ""),
        internal_url=_env("INTERNAL_URL", "http://optacast:8000").rstrip("/"),
        waha_url=_env("WAHA_URL", "http://waha:3000"),
        waha_hook=_env("WAHA_HOOK", "http://podcast:8000").rstrip("/"),
        waha_api_key=_env("WAHA_API_KEY", ""),
        voice_speed=float(_env("VOICE_SPEED", "1.0")),
        max_words=int(_env("MAX_WORDS", "400")),
        max_words_busy=int(_env("MAX_WORDS_BUSY", "440")),
        busy_messages=int(_env("BUSY_MESSAGES", "150")),
        text_summary=False,  # por grupo, no painel
        map_threshold=int(_env("MAP_THRESHOLD", "30000")),
        top_title=_env("TOP_TITLE", "Mestre da Escrita"),
        sign_off=_env("SIGN_OFF", "E bora pra cima!"),
        bg_music=_env("BG_MUSIC", "1").strip().lower() not in ("0", "false", "nao", "não", "off"),
        bg_volume=float(_env("BG_VOLUME", "0.08")),
    )
