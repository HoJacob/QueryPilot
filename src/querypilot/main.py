from fastapi import FastAPI

from querypilot.config import Settings
from querypilot.queries.router import router as queries_router


# Application factory: creates a new FastAPI application each time.
# Allows us to create isolated application instances for testing.
def create_app(settings: Settings | None = None) -> FastAPI:
    # if no settings are provided then use the default
    if settings is None:
        settings = Settings()

    app = FastAPI(title=settings.app_name)

    # take all the endpoints defined in this router
    # and make them available through our application
    app.include_router(queries_router)

    # now our application knows about both health and queries
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
