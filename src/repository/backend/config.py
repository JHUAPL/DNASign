# repository/backend/config.py
from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATA_DIR: Path = Path(__file__).resolve().parents[1] / "data"

    class ConfigDict:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
