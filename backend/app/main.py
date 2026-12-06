from fastapi import FastAPI

from app.core.body_limit import MaxBodySizeMiddleware
from app.core.config import get_settings
from app.routers import discover_routers

_is_prod = get_settings().APP_ENV == "production"

app = FastAPI(
    title="NTMA Web API",
    docs_url=None if _is_prod else "/api/docs",
    openapi_url=None if _is_prod else "/api/openapi.json",
    redoc_url=None,
)

app.add_middleware(MaxBodySizeMiddleware)

for router in discover_routers():
    app.include_router(router)
