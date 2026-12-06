from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse

from app.agent.tools.base import ToolError
from app.core.dependencies import CurrentUser, DbSession
from app.schemas.social import SocialAccountRead, YouTubeConnectResponse, YouTubeOAuthStatus
from app.services.container import get_social_service
from app.services.social_service import SocialService

router = APIRouter(prefix="/social", tags=["social"])

SocialServiceDep = Annotated[SocialService, Depends(get_social_service)]


@router.get("/accounts", response_model=list[SocialAccountRead], summary="Cuentas de redes vinculadas")
async def list_social_accounts(
    session: DbSession,
    service: SocialServiceDep,
    user: CurrentUser,
) -> list[SocialAccountRead]:
    accounts = await service.list_accounts(session, user_id=user.id)
    return [SocialAccountRead.model_validate(item) for item in accounts]


@router.get("/youtube/status", response_model=YouTubeOAuthStatus, summary="Estado de configuración OAuth YouTube")
async def youtube_oauth_status(service: SocialServiceDep, user: CurrentUser) -> YouTubeOAuthStatus:
    configured, redirect_uri, message = service.youtube_status()
    return YouTubeOAuthStatus(configured=configured, redirect_uri=redirect_uri, message=message)


@router.get("/youtube/connect", response_model=YouTubeConnectResponse, summary="Inicia OAuth de YouTube")
async def youtube_connect(service: SocialServiceDep, user: CurrentUser) -> YouTubeConnectResponse:
    try:
        auth_url = service.start_youtube_connect(user_id=user.id)
    except ToolError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return YouTubeConnectResponse(auth_url=auth_url)


@router.get("/youtube/callback", summary="Callback OAuth de Google/YouTube")
async def youtube_callback(
    session: DbSession,
    service: SocialServiceDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error:
        return RedirectResponse(url=service.frontend_redirect(error=f"Google: {error}"), status_code=302)
    if not code or not state:
        return RedirectResponse(
            url=service.frontend_redirect(error="Falta code o state en el callback"),
            status_code=302,
        )
    try:
        await service.complete_youtube_callback(session, code=code, state=state)
    except ToolError as exc:
        return RedirectResponse(url=service.frontend_redirect(error=str(exc)), status_code=302)
    except Exception as exc:
        return RedirectResponse(url=service.frontend_redirect(error=f"Error inesperado: {exc}"), status_code=302)
    return RedirectResponse(url=service.frontend_redirect(connected="youtube"), status_code=302)


@router.delete("/accounts/{account_id}", status_code=204, summary="Desconecta una cuenta vinculada")
async def disconnect_social_account(
    account_id: int,
    session: DbSession,
    service: SocialServiceDep,
    user: CurrentUser,
) -> None:
    deleted = await service.disconnect(session, account_id, user_id=user.id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
