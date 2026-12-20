import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse

from app.agent.tools.base import ToolError
from app.core.dependencies import CurrentUser, DbSession, get_current_user
from app.models.flow import Render
from app.repositories.flow_repository import FlowRepository
from app.schemas.flow import RenderRead
from app.schemas.thumbnail import IllustrationPosition, ThumbnailSuggestResponse, ThumbnailTemplate
from app.schemas.youtube_share import (
    YouTubeMarkPublishedRequest,
    YouTubeShareRequest,
    YouTubeShareResponse,
    YouTubeShareSuggestRequest,
    YouTubeShareSuggestResponse,
)
from app.services.container import (
    get_event_bus,
    get_render_service,
    get_thumbnail_service,
    get_youtube_share_service,
)
from app.services.event_bus import GLOBAL_CHANNEL, FlowEventBus
from app.services.render_service import RenderService
from app.services.thumbnail_service import ALLOWED_IMAGE_CONTENT_TYPES, ThumbnailService
from app.services.youtube_share_service import YouTubeShareService

router = APIRouter(
    prefix="/renders",
    tags=["renders"],
    dependencies=[Depends(get_current_user)],
)

RenderServiceDep = Annotated[RenderService, Depends(get_render_service)]
ThumbnailServiceDep = Annotated[ThumbnailService, Depends(get_thumbnail_service)]
YouTubeShareServiceDep = Annotated[YouTubeShareService, Depends(get_youtube_share_service)]
EventBusDep = Annotated[FlowEventBus, Depends(get_event_bus)]
KEEPALIVE_SEC = 15
MAX_UPLOAD_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _parse_thumbnail_config(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _thumbnail_url_for(render: Render) -> str | None:
    if render.thumbnail_url:
        return render.thumbnail_url
    if render.thumbnail_path and Path(render.thumbnail_path).is_file():
        stamp = int(render.updated_at.timestamp()) if render.updated_at else 0
        return f"/api/renders/{render.id}/thumbnail?v={stamp}"
    return None


def _to_read(
    render: Render,
    *,
    platform: str | None = None,
    mode: str | None = None,
) -> RenderRead:
    return RenderRead(
        id=render.id,
        run_id=render.run_id,
        title=render.title,
        start_sec=render.start_sec,
        end_sec=render.end_sec,
        size_bytes=render.size_bytes,
        created_at=render.created_at,
        url=render.public_url or f"/api/renders/{render.id}/file?v={render.run_id}",
        kind=render.kind,
        platform=platform,
        mode=mode,
        thumbnail_url=_thumbnail_url_for(render),
        thumbnail_config=_parse_thumbnail_config(render.thumbnail_config),
        youtube_video_id=render.youtube_video_id,
        youtube_url=render.youtube_url,
        youtube_published_at=render.youtube_published_at,
    )


@router.get("", response_model=list[RenderRead], summary="Biblioteca de clips renderizados")
async def list_renders(
    session: DbSession,
    service: RenderServiceDep,
    user: CurrentUser,
) -> list[RenderRead]:
    items = await service.list_renders_with_meta(session, user_id=user.id)
    return [_to_read(item.render, platform=item.platform, mode=item.mode) for item in items]


@router.get("/events", summary="Cambios en vivo: clips nuevos, progreso y estado de ejecuciones (SSE)")
async def stream_render_events(bus: EventBusDep) -> StreamingResponse:
    # El canal global no guarda historial: la vista carga el estado inicial con GET /renders.
    queue = bus.subscribe(GLOBAL_CHANNEL)

    async def generate() -> AsyncIterator[str]:
        try:
            yield ": connected\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_SEC)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield _sse(event)
        finally:
            bus.unsubscribe(GLOBAL_CHANNEL, queue)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.api_route("/{render_id}/file", methods=["GET", "HEAD"], summary="Descarga o reproducción del clip")
async def get_render_file(
    render_id: int,
    session: DbSession,
    service: RenderServiceDep,
    user: CurrentUser,
    download: bool = False,
) -> Response:
    render = await service.get_render(session, render_id, user_id=user.id)
    if render is None:
        raise HTTPException(status_code=404, detail="Render no encontrado")
    local_path = Path(render.file_path)
    if not local_path.is_file():
        if render.public_url:
            return RedirectResponse(url=render.public_url, status_code=307)
        raise HTTPException(status_code=404, detail="Render no encontrado")
    disposition = "attachment" if download else "inline"
    return FileResponse(
        local_path,
        media_type="video/mp4",
        filename=local_path.name,
        content_disposition_type=disposition,
        headers={"Cache-Control": "no-store"},
    )


@router.delete("/{render_id}", status_code=204, summary="Elimina un clip de la base de datos y del disco")
async def delete_render(
    render_id: int,
    session: DbSession,
    service: RenderServiceDep,
    user: CurrentUser,
) -> None:
    deleted = await service.delete_render(session, render_id, user_id=user.id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Render no encontrado")


async def _read_optional_image(upload: UploadFile | None, label: str) -> bytes | None:
    if upload is None or not upload.filename:
        return None
    if upload.content_type and upload.content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise HTTPException(status_code=422, detail=f"La imagen ({label}) debe ser PNG, JPG o WebP")
    raw = await upload.read(MAX_UPLOAD_IMAGE_BYTES + 1)
    if len(raw) > MAX_UPLOAD_IMAGE_BYTES:
        raise HTTPException(status_code=422, detail=f"La imagen ({label}) supera el límite de 15 MB")
    return raw or None


@router.post(
    "/{render_id}/thumbnail",
    response_model=RenderRead,
    summary="Genera o reemplaza la miniatura Nivel 2 asociada al render",
)
async def generate_render_thumbnail(
    render_id: int,
    session: DbSession,
    service: ThumbnailServiceDep,
    headline: Annotated[str, Form(min_length=1, max_length=90)],
    template: Annotated[ThumbnailTemplate, Form()] = "split_highlight",
    timestamp_sec: Annotated[float, Form(ge=0.0)] = 1.0,
    remove_bg: Annotated[bool, Form()] = True,
    show_logo: Annotated[bool, Form()] = True,
    use_frame_bg: Annotated[bool, Form()] = False,
    illustration_position: Annotated[IllustrationPosition, Form()] = "bottom_left",
    illustration_scale_pct: Annotated[int, Form(ge=10, le=48)] = 24,
    accent_color: Annotated[str | None, Form()] = None,
    subject_image: Annotated[UploadFile | None, File()] = None,
    illustration_image: Annotated[UploadFile | None, File()] = None,
) -> RenderRead:
    subject_bytes = await _read_optional_image(subject_image, "sujeto")
    illustration_bytes = await _read_optional_image(illustration_image, "ilustración")
    try:
        render = await service.generate(
            session,
            render_id=render_id,
            template=template,
            headline=headline,
            timestamp_sec=timestamp_sec,
            remove_bg=remove_bg,
            show_logo=show_logo,
            use_frame_bg=use_frame_bg,
            illustration_position=illustration_position,
            illustration_scale_pct=illustration_scale_pct,
            accent_color=accent_color,
            subject_bytes=subject_bytes,
            illustration_bytes=illustration_bytes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    run = await FlowRepository().get_run(session, render.run_id)
    return _to_read(
        render,
        platform=run.platform if run else None,
        mode=run.mode if run else None,
    )


@router.api_route(
    "/{render_id}/thumbnail",
    methods=["GET", "HEAD"],
    summary="Descarga o visualización de la miniatura del render",
)
async def get_render_thumbnail(
    render_id: int,
    session: DbSession,
    service: RenderServiceDep,
    user: CurrentUser,
    download: bool = False,
) -> Response:
    render = await service.get_render(session, render_id, user_id=user.id)
    if render is None:
        raise HTTPException(status_code=404, detail="Render no encontrado")
    if render.thumbnail_path:
        local_path = Path(render.thumbnail_path)
        if local_path.is_file():
            disposition = "attachment" if download else "inline"
            return FileResponse(
                local_path,
                media_type="image/png",
                filename=f"miniatura-{render.id}.png",
                content_disposition_type=disposition,
                headers={"Cache-Control": "no-store"},
            )
    if render.thumbnail_url:
        return RedirectResponse(url=render.thumbnail_url, status_code=307)
    raise HTTPException(status_code=404, detail="Este render todavía no tiene miniatura")


@router.delete(
    "/{render_id}/thumbnail",
    status_code=204,
    summary="Elimina la miniatura asociada al render sin borrar el video",
)
async def delete_render_thumbnail(
    render_id: int,
    session: DbSession,
    service: ThumbnailServiceDep,
) -> None:
    deleted = await service.delete_thumbnail(session, render_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Render no encontrado")


@router.post(
    "/{render_id}/thumbnail/suggest",
    response_model=ThumbnailSuggestResponse,
    summary="Sugiere 3 titulares cortos de miniatura usando OpenAI",
)
async def suggest_render_thumbnail_texts(
    render_id: int,
    session: DbSession,
    service: ThumbnailServiceDep,
) -> ThumbnailSuggestResponse:
    try:
        suggestions = await service.suggest_texts(session, render_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ThumbnailSuggestResponse(suggestions=suggestions)


@router.post(
    "/{render_id}/share/youtube/suggest",
    response_model=YouTubeShareSuggestResponse,
    summary="Sugiere título, descripción y tags SEO para YouTube",
)
async def suggest_youtube_share(
    render_id: int,
    session: DbSession,
    service: YouTubeShareServiceDep,
    user: CurrentUser,
    payload: YouTubeShareSuggestRequest | None = None,
) -> YouTubeShareSuggestResponse:
    body = payload or YouTubeShareSuggestRequest()
    try:
        draft, fmt, duration, platform, mode = await service.suggest(
            session,
            render_id,
            user_id=user.id,
            share_format=body.format,
        )
    except ToolError as exc:
        detail = str(exc)
        lowered = detail.lower()
        status = 404 if "no encontrad" in lowered else 422
        raise HTTPException(status_code=status, detail=detail) from exc
    return YouTubeShareSuggestResponse(
        title=draft.title,
        description=draft.description,
        tags=draft.tags,
        suggested_format=fmt,
        duration_sec=duration,
        platform=platform,
        mode=mode,
    )


@router.post(
    "/{render_id}/share/youtube",
    response_model=YouTubeShareResponse,
    summary="Publica el render en YouTube (Shorts o video)",
)
async def share_render_to_youtube(
    render_id: int,
    payload: YouTubeShareRequest,
    session: DbSession,
    service: YouTubeShareServiceDep,
    user: CurrentUser,
) -> YouTubeShareResponse:
    try:
        result, thumb_ok, thumb_error = await service.share(
            session,
            render_id,
            user_id=user.id,
            account_id=payload.account_id,
            share_format=payload.format,
            title=payload.title,
            description=payload.description,
            tags=payload.tags,
            privacy_status=payload.privacy_status,
        )
    except ToolError as exc:
        detail = str(exc)
        lowered = detail.lower()
        if "no encontrad" in lowered:
            status = 404
        elif "expir" in lowered or "revocad" in lowered or "conect" in lowered:
            status = 409
        else:
            status = 422
        raise HTTPException(status_code=status, detail=detail) from exc
    return YouTubeShareResponse(
        video_id=result.video_id,
        watch_url=result.watch_url,
        privacy_status=result.privacy_status,
        thumbnail_uploaded=thumb_ok,
        thumbnail_error=thumb_error,
    )


@router.post(
    "/{render_id}/share/youtube/mark",
    response_model=RenderRead,
    summary="Marca el render como publicado en YouTube sin volver a subirlo",
)
async def mark_render_youtube_published(
    render_id: int,
    payload: YouTubeMarkPublishedRequest,
    session: DbSession,
    service: YouTubeShareServiceDep,
    user: CurrentUser,
) -> RenderRead:
    try:
        render = await service.mark_published(
            session,
            render_id,
            user_id=user.id,
            watch_url=payload.watch_url,
            video_id=payload.video_id,
        )
    except ToolError as exc:
        detail = str(exc)
        status = 404 if "no encontrad" in detail.lower() else 422
        raise HTTPException(status_code=status, detail=detail) from exc
    return _to_read(render)
