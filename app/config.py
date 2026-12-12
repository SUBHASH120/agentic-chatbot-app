# Central application configuration loaded from the project-root .env file.
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict


# Resolve .env explicitly so it works regardless of the terminal working directory.
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    """Environment-backed settings for AI providers, Tavily, database, and server."""
    openai_api_key: str = ""
    openai_chat_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    tavily_api_key: str = ""
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5435/langgraph"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")


settings = Settings()
