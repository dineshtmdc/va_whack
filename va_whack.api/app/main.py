# ==============================================================================
# This is the main entry point for the FastAPI application.
# It creates the FastAPI app instance, includes the main API router,
# Schema setup is performed separately by the deployment operator.
# va_whack.api\app\main.py
# ==============================================================================

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .db import bootstrap
from .api.endpoints import players_api, auth_api, games_api, email_verification_api, password_reset_api
from .core.config import settings

# Schema setup is an explicit deployment step: python -m app.db.bootstrap.
bootstrap.ensure_admin_user()

app = FastAPI(
    title="Vision Testing App API",
    description="API for a Vision Testing App with Gamification.",
    version="1.0.0",
    debug=True
)

# Set up CORS middleware
origins = settings.CORS_ORIGINS.split(",") if settings.CORS_ORIGINS else []

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Include the endpoint routers
app.include_router(players_api.router, prefix="/players", tags=["Players"])
app.include_router(email_verification_api.router, prefix="/players", tags=["Report email"])
app.include_router(auth_api.router, prefix="/auth", tags=["Authentication"])
app.include_router(password_reset_api.router, prefix="/auth", tags=["Password recovery"])
app.include_router(games_api.router, prefix="/api", tags=["Games API"])


@app.get("/", tags=["Health Check"])
def read_root():
    """A simple health check endpoint to confirm the API is running."""
    return {"status": "ok", "message": "Welcome to the Vision Testing App API!"}
