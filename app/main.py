from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .core.config import settings
from .core.deps import DB
from .core.errors import register_error_handlers
from .routers import admin, auth, classes, members, memberships, payments, trainers

docs = settings.environment != "production"
app = FastAPI(title="Gym Membership API", version="1.0.0",
              docs_url="/api/docs" if docs else None, redoc_url=None,
              openapi_url="/api/openapi.json" if docs else None)

register_error_handlers(app)
# Added last, so it is the outermost layer and every response gets CORS headers
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])

for module in (auth, members, memberships, classes, trainers, payments, admin):
    app.include_router(module.router, prefix="/api/v1")


@app.get("/api/health", tags=["health"])
def health(db: DB):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
