from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_csrf_for_cookie_auth,
    verify_password,
)
from app.config import settings
from app.repository import ConflictError, DataRepository, UserRecord, get_repository
from app.schemas import ChangePasswordRequest, LoginRequest, TokenResponse, UserCreate, UserOut
from app.security import get_client_ip, rate_limiter

router = APIRouter(prefix="/api/auth", tags=["Autenticação"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    repo: DataRepository = Depends(get_repository),
) -> TokenResponse:
    """Authenticate a volunteer/coordinator, set HttpOnly session cookie and return token."""
    client_ip = get_client_ip(request)
    email_key = str(payload.email).strip().lower()

    ip_retry = rate_limiter.check_limit(f"login:ip:{client_ip}", max_requests=10, window_seconds=300)
    email_retry = rate_limiter.check_limit(
        f"login:email:{email_key}", max_requests=5, window_seconds=300
    )
    retry_after = ip_retry or email_retry
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas de login. Aguarde alguns minutos antes de tentar novamente.",
            headers={"Retry-After": str(retry_after)},
        )

    user = repo.get_user_by_email(email_key)
    if user is None or not user.active or not verify_password(payload.password, user.password_hash):
        repo.record_audit_log(
            action="login_failed",
            actor_email=email_key,
            ip_address=client_ip,
            details="Credenciais inválidas",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha inválidos.",
        )

    token = create_access_token(user.id, user.email, user.role)
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.access_token_expire_minutes * 60,
        path="/api",
    )
    repo.record_audit_log(
        action="login_success",
        actor_id=user.id,
        actor_email=user.email,
        ip_address=client_ip,
    )
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> Response:
    """Clear the HttpOnly authentication session cookie."""
    response.delete_cookie(
        key=settings.cookie_name,
        path="/api",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def get_me(current_user: UserRecord = Depends(get_current_user)) -> UserOut:
    """Return the authenticated volunteer profile."""
    return UserOut.model_validate(current_user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(get_current_user),
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> Response:
    """Allow an authenticated volunteer/admin to change their password."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A senha atual informada está incorreta.",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A nova senha deve ser diferente da senha atual.",
        )

    repo.update_user_password(current_user.id, hash_password(payload.new_password))
    repo.record_audit_log(
        action="password_change",
        actor_id=current_user.id,
        actor_email=current_user.email,
        ip_address=get_client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/volunteers", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_volunteer(
    payload: UserCreate,
    request: Request,
    repo: DataRepository = Depends(get_repository),
    current_user: UserRecord = Depends(require_admin),
    _: None = Depends(verify_csrf_for_cookie_auth),
) -> UserOut:
    """Create a new volunteer account (restricted to admins)."""
    try:
        volunteer = repo.create_user(
            nome=payload.nome,
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=payload.role,
        )
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.message) from exc

    repo.record_audit_log(
        action="create_volunteer",
        actor_id=current_user.id,
        actor_email=current_user.email,
        target_id=str(volunteer.id),
        ip_address=get_client_ip(request),
    )
    return UserOut.model_validate(volunteer)
