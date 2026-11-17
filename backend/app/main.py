import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app import __version__
from app.auth import router as auth_router
from app.chat import router as chat_router
from app.chat_limits import ChatBodyLimit
from app.config import Settings
from app.db import create_db_engine
from app.errors import APIError
from app.health import router
from app.items import router as items_router
from app.providers import get_provider
from app.security import dummy_password_hash

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None, engine: Engine | None = None, provider_factory=get_provider
) -> FastAPI:
    config = settings or Settings()
    db_engine = engine if engine is not None else create_db_engine(config)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        dummy_password_hash()
        try:
            yield
        finally:
            if engine is None:
                db_engine.dispose()

    app = FastAPI(
        title="AI Life Companion API",
        description="Milestone 1C: authenticated persistent AI chat.",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.settings = config
    app.state.engine = db_engine
    app.state.provider_factory = provider_factory
    app.add_middleware(ChatBodyLimit)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        supplied_id = request.headers.get("X-Request-ID", "")
        try:
            request_id = str(UUID(supplied_id))
        except ValueError:
            request_id = str(uuid4())
        request.state.request_id = request_id
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error(
                "Unhandled request error (%s), request_id=%s", type(exc).__name__, request_id
            )
            response = JSONResponse(
                status_code=500,
                content={"error": {"code": "internal_error", "message": "Internal server error"}},
            )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith(("/api/v1/auth", "/api/v1/items", "/api/v1/conversations")):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Vary"] = "Cookie"
        return response

    @app.exception_handler(APIError)
    async def api_error(request: Request, exc: APIError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": exc.message}},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI's default includes rejected input, potentially containing passwords.
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": "Invalid request data"}},
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "service_unavailable",
                    "message": "Service temporarily unavailable",
                }
            },
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail)}},
            headers=exc.headers,
        )

    app.include_router(router, prefix="/api/v1")
    app.include_router(router, include_in_schema=False)
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(items_router, prefix="/api/v1")
    app.include_router(chat_router, prefix="/api/v1")
    # Outer CORS middleware also covers standardized error responses.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "X-CSRF-Token"],
        expose_headers=["X-Request-ID"],
    )
    return app


app = create_app()
