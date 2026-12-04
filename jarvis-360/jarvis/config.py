"""Configuración desde variables de entorno. Nunca se guardan secretos en el código."""
import os
import secrets
from dataclasses import dataclass, field


@dataclass
class Settings:
    env: str = field(default_factory=lambda: os.getenv("JARVIS_ENV", "dev"))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./jarvis.db"))
    secret_key: str = field(default_factory=lambda: os.getenv("JARVIS_SECRET_KEY", ""))
    token_minutes: int = field(default_factory=lambda: int(os.getenv("JARVIS_TOKEN_MINUTES", "480")))
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"))
    monthly_budget_usd: float = field(default_factory=lambda: float(os.getenv("JARVIS_MONTHLY_BUDGET_USD", "20")))
    max_login_failures: int = 5

    def __post_init__(self):
        if not self.secret_key:
            if self.env != "dev":
                raise RuntimeError("JARVIS_SECRET_KEY es obligatorio fuera de JARVIS_ENV=dev")
            # En dev se genera por proceso: los tokens dejan de valer al reiniciar.
            self.secret_key = secrets.token_urlsafe(48)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def set_settings(s: Settings | None) -> None:
    global _settings
    _settings = s
