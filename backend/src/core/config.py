from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BASE_DIR / ".env"


class Config(BaseSettings):
    DB_HOST: str
    DB_PORT: int
    DB_USER: str 
    DB_PASS: str 
    DB_NAME: str 

    SECRET_KEY: str
    ALGORITHM: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int
    REFRESH_TOKEN_EXPIRE_DAYS: int

    UPLOAD_DIR: Path
    AVATAR_DIR: Path

    APP_NAME: str
    DEBUG: bool 
    CORS_ORIGINS: list[str]

    REDIS_URL: str

    TTL_SECONDS_5_MINUTE: int = 300

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def URL_DATABASE(self) -> str:
        return (
            f"postgresql+asyncpg://"
            f"{self.DB_USER}:{self.DB_PASS}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

settings = Config()
