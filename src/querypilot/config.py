from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="QUERYPILOT_", env_file=".env", extra="ignore"
    )

    app_name: str = Field(default="QueryPilot", min_length=1)
