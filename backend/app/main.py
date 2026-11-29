from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.auth import hash_password
from app.config import settings
from app.repository import get_repository
from app.routers import auth, beneficiaries

MAX_REQUEST_BODY_BYTES = 128 * 1024  # 128 KB for JSON requests
MAX_SCAN_BODY_BYTES = 11 * 1024 * 1024  # 11 MB for document OCR upload
DEV_DEFAULT_SECRET = "dev-secret-change-in-production-natal-missionario-2026"


def _resolve_static_dir() -> Path | None:
    candidate = settings.static_dir or "/app/static"
    path = Path(candidate)
    if path.is_dir() and (path / "index.html").is_file():
        return path.resolve()
    return None


def _validate_production_secrets() -> None:
    if settings.env.strip().lower() == "production":
        if not settings.secret_key or settings.secret_key == DEV_DEFAULT_SECRET or len(settings.secret_key) < 32:
            raise RuntimeError("SECRET_KEY forte (>= 32 chars) é obrigatório em produção.")
        if not settings.data_encryption_key or len(settings.data_encryption_key) < 32:
            raise RuntimeError("DATA_ENCRYPTION_KEY forte (>= 32 chars) é obrigatório em produção.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    _validate_production_secrets()
    repo = get_repository()
    repo.init_and_seed_admin(
        nome=settings.admin_name,
        email=settings.admin_email,
        password_hash=hash_password(settings.admin_password),
    )
    yield


is_production = settings.env.strip().lower() == "production"

app = FastAPI(
    title="Natal Missionário API",
    description="API para cadastro de cestas básicas (uso exclusivo da equipe de voluntários).",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)


@app.middleware("http")
async def security_middleware(request: Request, call_next) -> Response:
    """Enforce payload limits, security headers, CSP, and no-store on API responses."""
    content_length = request.headers.get("content-length")
    max_bytes = (
        MAX_SCAN_BODY_BYTES
        if request.url.path == "/api/beneficiaries/scan-document"
        else MAX_REQUEST_BODY_BYTES
    )
    if content_length:
        try:
            if int(content_length) > max_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    content={"detail": "Requisição excede o tamanho máximo permitido."},
                )
        except ValueError:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "Cabeçalho Content-Length inválido."},
            )

    response = await call_next(request)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    if settings.env.strip().lower() == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"

    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
)

app.include_router(auth.router)
app.include_router(beneficiaries.router)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}


def mount_spa_routes(application: FastAPI, static_path: Path) -> None:
    """Serve built frontend assets and SPA fallback for client-side routes."""
    assets_dir = static_path / "assets"
    if assets_dir.is_dir():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @application.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

        if full_path:
            candidate = (static_path / full_path).resolve()
            if candidate.is_relative_to(static_path) and candidate.is_file():
                return FileResponse(candidate)

        return FileResponse(
            static_path / "index.html",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )


_static_path = _resolve_static_dir()
if _static_path is not None:
    mount_spa_routes(app, _static_path)
