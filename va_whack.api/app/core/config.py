# ==============================================================================
# This file is responsible for managing application-wide settings.
# It loads configuration from environment variables for security and flexibility.
# va_whack.api\app\core\security.py
# ==============================================================================

import os
from dotenv import load_dotenv
from datetime import timedelta

# Load variables from .env file for local development
load_dotenv()

# ==============================================================================
# Central settings class to hold all environment variables.
# ==============================================================================
class Settings:
    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL")
    
    # Email - SendGrid (optional fallback)
    SENDGRID_API_KEY: str = os.getenv("SENDGRID_API_KEY")
    SENDER_EMAIL: str = os.getenv("SENDER_EMAIL")
    PIN_EXPIRATION_MINUTES: int = 15

    # Gmail SMTP
    GMAIL_SMTP_USER: str = os.getenv("SMTP_USERNAME")
    GMAIL_SMTP_APP_PASSWORD: str = os.getenv("SMTP_PASSWORD")
    SMTP_SERVER: str = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", 587))
    
    # AI Reporting
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o")
    OPENAI_TEMPERATURE: float = float(os.getenv("OPENAI_TEMPERATURE", 0.6))
    OPENAI_MAX_TOKENS: int = int(os.getenv("OPENAI_MAX_TOKENS", 10000))

        # Gmail API
    GMAIL_API_CLIENT_ID: str = os.getenv("GMAIL_API_CLIENT_ID")
    GMAIL_API_CLIENT_SECRET: str = os.getenv("GMAIL_API_CLIENT_SECRET")
    GMAIL_API_REFRESH_TOKEN: str = os.getenv("GMAIL_API_REFRESH_TOKEN")
    GMAIL_API_USER: str = os.getenv("GMAIL_API_USER")  # usually your Gmail address

    # JWT Security
    SECRET_KEY: str = os.getenv("SECRET_KEY")
    ALGORITHM: str = os.getenv("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 30))

    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "http://localhost:5173")

    # Optional seed account: never created without an explicit password.
    ADMIN_USERNAME: str = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD")
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "admin@va-whack.local")
    ADMIN_NAME: str = os.getenv("ADMIN_NAME", "Administrator")
    
# Create a single, importable instance of the settings
settings = Settings()
