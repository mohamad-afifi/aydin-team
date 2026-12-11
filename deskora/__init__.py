import os
from pathlib import Path
from flask import Flask, g, render_template, session
from .config import CONFIG_MAP
from .database import get_db, init_app as init_db_app, init_db, seed_db


def _load_dotenv_if_present() -> None:
    """Load KEY=VALUE pairs from the project root .env file without overriding existing env vars."""
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def create_app(config_name: str | None = None, test_config: dict | None = None) -> Flask:
    """Application factory for the DESKORA Support System."""
    if config_name != "testing":
        _load_dotenv_if_present()

    app = Flask(__name__, instance_relative_config=True)

    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    config_cls = CONFIG_MAP.get(env_name, CONFIG_MAP["development"])
    app.config.from_object(config_cls)

    if env_name != "testing":
        app.config["GEMINI_API_KEY"] = os.environ.get("GEMINI_API_KEY", "").strip()
        app.config["GEMINI_MODEL"] = os.environ.get("GEMINI_MODEL", "").strip()

    if test_config:
        app.config.update(test_config)

    # Register database lifecycle & CLI commands
    init_db_app(app)

    # Auto-initialize and seed database on startup (unless explicitly skipped)
    with app.app_context():
        init_db()
        if not app.config.get("SKIP_SEED", False):
            seed_db()

    @app.before_request
    def load_logged_in_user():
        user_id = session.get("user_id")
        if user_id is None:
            g.user = None
        else:
            db = get_db()
            g.user = db.execute(
                "SELECT id, full_name, email, role, department, company_id, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()

    @app.context_processor
    def inject_globals():
        return {
            "app_name": app.config["APP_NAME"],
            "app_version": app.config["APP_VERSION"],
            "current_user": g.get("user"),
        }

    # Register feature blueprints (aligned with Aydin Team ownership)
    from .landing.routes import landing_bp
    from .auth.routes import auth_bp
    from .faq.routes import faq_bp
    from .dashboard.routes import dashboard_bp
    from .inbox.routes import inbox_bp
    from .api.routes import api_bp

    app.register_blueprint(landing_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(faq_bp, url_prefix="/faq")
    app.register_blueprint(dashboard_bp, url_prefix="/dashboard")
    app.register_blueprint(inbox_bp, url_prefix="/dashboard/inbox")
    app.register_blueprint(api_bp, url_prefix="/api")

    # Error handlers
    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(error):
        return render_template("errors/500.html"), 500

    return app
