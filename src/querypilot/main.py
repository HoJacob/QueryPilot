# we do not connect to postgreSQL here just prepare the infor needed to connect later

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from querypilot.config import Settings
from querypilot.database.environments import build_environment_registry
from querypilot.queries.router import router as queries_router


# Application factory: creates a new FastAPI application each time.
# Allows us to create isolated application instances for testing.
def create_app(settings: Settings | None = None) -> FastAPI:
    # if no settings are provided then use the default
    if settings is None:
        settings = Settings()

    app = FastAPI(title=settings.app_name)
    app.state.settings = settings  # the access card
    app.state.environment_registry = build_environment_registry(settings)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # FastAPI includes the input (sometimes the entire body) in validation errors.
        detail = [
            {key: issue[key] for key in ("loc", "msg", "type")}
            for issue in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    # take all the endpoints defined in this router
    # and make them available through our application
    app.include_router(queries_router)

    # now our application knows about both health and queries
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
