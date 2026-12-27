import secrets
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://safewebgpt:safewebgpt@localhost:5432/safewebgpt"
    # Without a SECRET_KEY, a random one is used and everyone is signed out on restart.
    secret_key: str = ""
    data_dir: Path = ROOT / "data"

    # "demo" uses fixed rules and no AI. "claude" calls a pretrained LLM (version V1 in the project plan).
    llm_provider: str = "demo"
    llm_model: str = "claude-opus-5-6"
    llm_effort: str = "medium"
    input_price_per_million: float = 4.0
    output_price_per_million: float = 20.0
    candidates_per_violation: int = 3
    # Version V2 (optional): add matching WCAG / ARIA notes to the prompt.
    rag_enabled: bool = False

    # Private addresses are blocked. List exceptions as host:port, separated by commas.
    allowed_private_hosts: str = "localhost:8000"
    max_pages: int = 5
    max_source_bytes: int = 3_000_000
    chromium_path: str = ""

    @property
    def private_hosts(self) -> set[str]:
        return {h.strip().lower() for h in self.allowed_private_hosts.split(",") if h.strip()}


settings = Settings()
if not settings.secret_key:
    settings.secret_key = secrets.token_hex(32)
