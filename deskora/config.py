import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class Config:
    """Base configuration for DESKORA."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "deskora-dev-secret-change-in-production")
    DATABASE = os.environ.get("DATABASE_PATH", str(BASE_DIR / "instance" / "deskora.db"))
    APP_NAME = "DESKORA"
    APP_VERSION = "0.1.0"
    TESTING = False

    # Google Gemini AI features (loaded from environment only; never hardcoded)
    GEMINI_API_KEY = None
    GEMINI_MODEL = None
    SENTIMENT_MAX_LENGTH = 5000
    SENTIMENT_RATE_LIMIT_PER_MIN = 20
    AUTOCATEGORY_MAX_LENGTH = 5000
    AUTOCATEGORY_RATE_LIMIT_PER_MIN = 20
    TRANSLATE_MAX_LENGTH = 5000
    TRANSLATE_RATE_LIMIT_PER_MIN = 20
    DRAFT_REPLY_MAX_LENGTH = 8000
    DRAFT_REPLY_RATE_LIMIT_PER_MIN = 20
    SUMMARY_MAX_LENGTH = 8000
    SUMMARY_RATE_LIMIT_PER_MIN = 20
    ACTION_CHECKLIST_MAX_LENGTH = 8000
    ACTION_CHECKLIST_RATE_LIMIT_PER_MIN = 20


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    DATABASE = ":memory:"
    SENTIMENT_RATE_LIMIT_PER_MIN = 0
    AUTOCATEGORY_RATE_LIMIT_PER_MIN = 0
    TRANSLATE_RATE_LIMIT_PER_MIN = 0
    DRAFT_REPLY_RATE_LIMIT_PER_MIN = 0
    SUMMARY_RATE_LIMIT_PER_MIN = 0
    ACTION_CHECKLIST_RATE_LIMIT_PER_MIN = 0


class ProductionConfig(Config):
    DEBUG = False


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
