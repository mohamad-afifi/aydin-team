import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class Config:
    """Base configuration for DESKORA."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "deskora-dev-secret-change-in-production")
    DATABASE = os.environ.get("DATABASE_PATH", str(BASE_DIR / "instance" / "deskora.db"))
    APP_NAME = "DESKORA"
    APP_VERSION = "0.1.0"
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    TESTING = False


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    DATABASE = ":memory:"


class ProductionConfig(Config):
    DEBUG = False


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
