from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="QUERYPILOT_", env_file=".env", extra="ignore"
    )

    @field_validator("auction_host", "auction_database", "auction_schema")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Configuration value must not be blank")
        return value

    app_name: str = Field(default="QueryPilot", min_length=1)
    auction_host: str = Field(default="127.0.0.1", min_length=1)
    auction_port: int = Field(default=5433, ge=1, le=65535)
    auction_database: str = Field(default="querypilot_dev", min_length=1)
    auction_schema: str = Field(default="auction", min_length=1)
    reader_password: SecretStr | None = None
