# from pydantic_settings import BaseSettings, SettingsConfigDict
# from typing import List

# class Settings(BaseSettings):
#     APP_NAME: str = "DigiCRM AI"
#     APP_ENV: str = "development"
#     DEBUG: bool = True
#     API_V1_PREFIX: str = "/api/v1"

#     DATABASE_URL: str

#     SECRET_KEY: str
#     ALGORITHM: str = "HS256"
#     ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
#     REFRESH_TOKEN_EXPIRE_DAYS: int = 7

#     CORS_ORIGINS: str = "http://localhost:8080", "http://localhost:8081", "http://localhost:5173", "http://127.0.0.1:8080", "http://127.0.0.1:8081", "http://127.0.0.1:5173"
#     FRONTEND_URL: str = "http://localhost:8080", "http://localhost:5173"
#     WEBHOOK_BASE_URL: str = "http://localhost:8000/webhook", "http://localhost:5173/webhook"

#     # SMTP Settings (naya)
#     SMTP_HOST: str = "smtp.gmail.com"
#     SMTP_PORT: int = 587
#     SMTP_USER: str = ""
#     SMTP_PASSWORD: str = ""
#     SMTP_FROM_EMAIL: str = "noreply@digicrm.ai"
#     SMTP_FROM_NAME: str = "DigiCRM AI"
#     SMTP_USE_TLS: bool = True

#     BHARAT_VERIFY_BASE_URL: str = "http://192.168.1.54:8001"
#     BHARAT_VERIFY_JWT_KEY: str = ""
#     BHARAT_VERIFY_PARTNER_ID: str = "ESP00062"
   

#     # Token expiry
#     RESET_TOKEN_EXPIRE_MINUTES: int = 30

#     @property
#     def cors_origins_list(self) -> List[str]:
#         return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

#     model_config = SettingsConfigDict(
#         env_file=".env",
#         env_file_encoding="utf-8",
#         extra="ignore",
#     )

# settings = Settings()



from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List


class Settings(BaseSettings):
    APP_NAME: str = "DigiCRM AI"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str

    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # CORS origins (comma-separated string)
    # Values from .env override this default.
    CORS_ORIGINS: str = (
        "http://localhost:5173,"
        "http://127.0.0.1:5173"
    )

    # Frontend URLs (comma-separated string)
    FRONTEND_URL: str = (
        "http://localhost:8080,"
        "http://localhost:5173,"
        "http://192.168.0.106:5173,"
        "http://192.168.0.108:5173,"
        "http://192.168.0.117:5173"
    )

    WEBHOOK_BASE_URL: str = (
        "http://localhost:8000/webhook,"
        "http://localhost:5173/webhook"
    )

    # SMTP
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@digicrm.ai"
    SMTP_FROM_NAME: str = "DigiCRM AI"
    SMTP_USE_TLS: bool = True

    BHARAT_VERIFY_BASE_URL: str = "http://192.168.1.54:8001"
    BHARAT_VERIFY_JWT_KEY: str = ""
    BHARAT_VERIFY_PARTNER_ID: str = "ESP00062"

    RESET_TOKEN_EXPIRE_MINUTES: int = 30

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse comma-separated CORS_ORIGINS into a list."""
        if isinstance(self.CORS_ORIGINS, (list, tuple)):
            return [
                str(origin).strip().rstrip("/")
                for origin in self.CORS_ORIGINS
                if str(origin).strip()
            ]

        return [
            origin.strip().rstrip("/")
            for origin in str(self.CORS_ORIGINS).split(",")
            if origin.strip()
        ]

    @property
    def frontend_url_list(self) -> List[str]:
        """Parse comma-separated FRONTEND_URL into a list."""
        if isinstance(self.FRONTEND_URL, (list, tuple)):
            return [
                str(url).strip().rstrip("/")
                for url in self.FRONTEND_URL
                if str(url).strip()
            ]

        return [
            url.strip().rstrip("/")
            for url in str(self.FRONTEND_URL).split(",")
            if url.strip()
        ]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
