from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.responses import JSONResponse

from .config import settings
from .db import db
from .errors import register_exception_handlers
from .logging import RequestIdMiddleware, configure_logging, logger
from .migrations import apply_migrations   


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    await db.connect()
    await apply_migrations(db.pool)
    logger.info("startup_complete", port=settings.port, app_env=settings.app_env)
    try:
        yield
    finally:
        await db.disconnect()
        logger.info("shutdown_complete")


app = FastAPI(title="Bhagavad Gita AI Knowledge Agent", lifespan=lifespan)
app.add_middleware(RequestIdMiddleware)
register_exception_handlers(app)


@app.get("/health")
async def health() -> JSONResponse:
    db_ok = await db.check_connection()
    return JSONResponse(
        status_code=status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": "ok" if db_ok else "unavailable",
            "dependencies": {"database": "ok" if db_ok else "down"},
        },
    )
