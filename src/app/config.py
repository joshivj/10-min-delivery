from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    flask_env: str = "development"
    flask_debug: bool = True
    secret_key: str = "dev-secret-key"
    database_url: str | None = None


def get_settings() -> Settings:
    return Settings()
