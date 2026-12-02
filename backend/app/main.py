from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import router as api_router
from app.core.clock import FixedClock, set_clock
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.services.seed import ensure_reference_data


def apply_test_clock() -> None:
    settings = get_settings()
    if settings.env != "test":
        return
    raw = settings.fixed_today.strip()
    if not raw:
        return
    year_text, month_text, day_text = raw.split("-")
    set_clock(FixedClock(datetime(int(year_text), int(month_text), int(day_text), 4, 0, tzinfo=timezone.utc)))


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    apply_test_clock()
    session = get_session_factory()()
    try:
        ensure_reference_data(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    app = FastAPI(title="FinPilot AI", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
