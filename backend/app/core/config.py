from decimal import Decimal
from functools import lru_cache
from typing import List

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DEV_JWT_SECRET = "dev-change-me-in-production-32-byte-secret-key"
DEFAULT_DEV_CREDENTIALS_KEY = "dev-only-scc-credentials-encryption-key-change-in-prod"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Supplier Contract Control API"
    APP_VERSION: str = "1.0.0-milestone1"
    ENVIRONMENT: str = "development"

    DATABASE_URL: str = (
        "postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control"
    )

    JWT_SECRET_KEY: str = DEFAULT_DEV_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    # Server-side encryption master key for stored external source credentials (env: SCC_CREDENTIALS_ENCRYPTION_KEY)
    SCC_CREDENTIALS_ENCRYPTION_KEY: str = DEFAULT_DEV_CREDENTIALS_KEY
    SCC_CREDENTIALS_KEY_ID: str = "k1"
    # Optional comma-separated trusted internal hosts for PoC source testing
    SCC_TRUSTED_SOURCE_HOSTS: str = "apex_erp_api:8101,apex_dms_api:8102,apex_qms_api:8103,apex_mail_api:8104"

    # Phase 1 Task 6: Document Intelligence Foundation (MinIO / S3-compatible + ClamAV)
    DOC_STORAGE_PROVIDER: str = "s3_compatible"
    DOC_STORAGE_ENDPOINT: str = "http://minio:9000"
    DOC_STORAGE_BUCKET: str = "scc-documents"
    DOC_STORAGE_REGION: str = "us-east-1"
    DOC_STORAGE_ACCESS_KEY: str = ""
    DOC_STORAGE_SECRET_KEY: str = ""
    DOC_STORAGE_ENCRYPTION_AT_REST: str = "AES256"
    DOC_MAX_FILE_SIZE_BYTES: int = 25 * 1024 * 1024  # 25 MB

    CLAMAV_HOST: str = "clamav"
    CLAMAV_PORT: int = 3310
    CLAMAV_TIMEOUT_SECONDS: float = 15.0
    CLAMAV_MAX_SCAN_BYTES: int = 25 * 1024 * 1024

    # Phase 1 Task 7: Semantic Extraction LLM Privacy Gate (DISABLED by default until approved)
    LLM_PROVIDER: str = "openai"
    LLM_MODEL: str = "gpt-4.1"
    LLM_EXTERNAL_ENABLED: bool = False
    LLM_ZDR_VERIFIED: bool = False
    LLM_ENDPOINT_RETENTION_VERIFIED: bool = False
    LLM_INDIA_REGION_REQUIRED: bool = True
    LLM_INDIA_REGION_VERIFIED: bool = False
    LLM_ADMIN_APPROVED: bool = False
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    LLM_TIMEOUT_SECONDS: float = 20.0
    LLM_MAX_RETRIES: int = 2

    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_RATE_LIMIT_WINDOW_MINUTES: int = 15

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    DUAL_APPROVAL_THRESHOLD_USD: Decimal = Decimal("50000.0000")

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.ENVIRONMENT.lower() == "production":
            if self.JWT_SECRET_KEY == DEFAULT_DEV_JWT_SECRET or len(self.JWT_SECRET_KEY) < 32:
                raise ValueError(
                    "Production startup blocked: JWT_SECRET_KEY must be a non-default secret "
                    "of at least 32 characters."
                )
            if (
                self.SCC_CREDENTIALS_ENCRYPTION_KEY == DEFAULT_DEV_CREDENTIALS_KEY
                or len(self.SCC_CREDENTIALS_ENCRYPTION_KEY) < 32
            ):
                raise ValueError(
                    "Production startup blocked: SCC_CREDENTIALS_ENCRYPTION_KEY must be a non-default secret "
                    "of at least 32 characters."
                )
        return self

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
