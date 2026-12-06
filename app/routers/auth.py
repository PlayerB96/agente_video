from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.agent.tools.base import ToolError
from app.core.dependencies import CurrentUser, DbSession
from app.schemas.auth import LoginInfoResponse, LoginRequest, LoginResponse, UserRead
from app.services.auth_service import AuthService
from app.services.container import get_auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


@router.get("/info", response_model=LoginInfoResponse, summary="Info pública de login (sin registro)")
async def auth_info(service: AuthServiceDep) -> LoginInfoResponse:
    return LoginInfoResponse.model_validate(service.login_info())


@router.post("/login", response_model=LoginResponse, summary="Inicia sesión con usuario y clave")
async def login(payload: LoginRequest, session: DbSession, service: AuthServiceDep) -> LoginResponse:
    try:
        user, token = await service.login(session, username=payload.username, password=payload.password)
    except ToolError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return LoginResponse(
        access_token=token,
        user=UserRead(id=user.id, username=user.username),
    )


@router.get("/me", response_model=UserRead, summary="Usuario autenticado")
async def me(user: CurrentUser) -> UserRead:
    return UserRead(id=user.id, username=user.username)
