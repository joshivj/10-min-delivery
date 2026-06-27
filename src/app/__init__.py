from flask import Flask

from app.config import get_settings


def create_app(config_name: str | None = None) -> Flask:
    settings = get_settings()

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_mapping(
        ENV=settings.flask_env,
        DEBUG=settings.flask_debug,
        SECRET_KEY=settings.secret_key,
        DATABASE_URL=settings.database_url,
    )

    from app.routes.health import health_bp
    from app.routes.pages import pages_bp

    app.register_blueprint(health_bp)
    app.register_blueprint(pages_bp)

    return app
