import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.agent.tools.presets import DEFAULT_FRAMING, DEFAULT_PLATFORM, FramingMode, PlatformKey
from app.core.dependencies import CurrentUser, DbSession
from app.schemas.flow import (
    ActiveFlowRead,
    FlowMode,
    FlowRunCreate,
    FlowRunDetail,
    FlowRunRead,
    FlowSegmentRead,
    FlowStepRead,
    LongTransition,
    TargetMinutes,
)
from app.services.container import get_event_bus, get_flow_service
from app.services.event_bus import FlowEventBus
from app.services.flow_service import FlowService

router = APIRouter(prefix="/flows", tags=["flows"])

FlowServiceDep = Annotated[FlowService, Depends(get_flow_service)]
EventBusDep = Annotated[FlowEventBus, Depends(get_event_bus)]

KEEPALIVE_SEC = 15


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.post("/run", status_code=202, response_model=FlowRunRead, summary="Lanza el flujo desde Inicio")
async def run_flow(
    payload: FlowRunCreate,
    session: DbSession,
    service: FlowServiceDep,
    user: CurrentUser,
) -> FlowRunRead:
    run = await service.create_run(session, payload, user_id=user.id)
    return FlowRunRead.model_validate(run)


@router.post(
    "/run-upload",
    status_code=202,
    response_model=FlowRunRead,
    summary="Lanza el flujo cargando un video .mp4 local",
)
async def run_flow_upload(
    session: DbSession,
    service: FlowServiceDep,
    user: CurrentUser,
    video: Annotated[UploadFile, File(description="Archivo de video en formato .mp4")],
    instructions: Annotated[str, Form(min_length=5, max_length=2000)],
    max_clips: Annotated[int, Form(ge=1, le=5)] = 3,
    platform: Annotated[PlatformKey, Form()] = DEFAULT_PLATFORM,
    framing_mode: Annotated[FramingMode, Form()] = DEFAULT_FRAMING,
    burn_subtitles: Annotated[bool, Form()] = True,
    apply_brand_config: Annotated[bool, Form()] = True,
    mode: Annotated[FlowMode, Form()] = "clips",
    target_minutes: Annotated[TargetMinutes | None, Form()] = None,
    transition: Annotated[LongTransition, Form()] = "cut",
) -> FlowRunRead:
    filename = (video.filename or "").lower()
    if not filename.endswith(".mp4"):
        raise HTTPException(status_code=422, detail="Solo se permiten videos en formato .mp4")
    if video.content_type and video.content_type not in ("video/mp4", "application/octet-stream"):
        raise HTTPException(status_code=422, detail="Solo se permiten videos en formato .mp4")

    run = await service.create_upload_run(
        session,
        user_id=user.id,
        video=video,
        instructions=instructions,
        max_clips=max_clips,
        platform=platform,
        framing_mode=framing_mode,
        burn_subtitles=burn_subtitles,
        apply_brand_config=apply_brand_config,
        mode=mode,
        target_minutes=target_minutes,
        transition=transition,
    )
    return FlowRunRead.model_validate(run)


@router.get("/active", response_model=list[ActiveFlowRead], summary="Ejecuciones en progreso")
async def list_active_flows(
    session: DbSession,
    service: FlowServiceDep,
    user: CurrentUser,
) -> list[ActiveFlowRead]:
    return await service.list_active(session, user_id=user.id)


@router.get("/{run_id}", response_model=FlowRunDetail, summary="Estado de una ejecución")
async def get_flow(
    run_id: str,
    session: DbSession,
    service: FlowServiceDep,
    user: CurrentUser,
) -> FlowRunDetail:
    detail = await service.get_detail(session, run_id, user_id=user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Ejecución no encontrada")
    run, steps = detail
    segments = await service.get_segments(session, run_id)
    return FlowRunDetail(
        run=FlowRunRead.model_validate(run),
        steps=[FlowStepRead.model_validate(step) for step in steps],
        segments=[FlowSegmentRead.model_validate(seg) for seg in segments],
    )


@router.get("/{run_id}/events", summary="Eventos en vivo de la ejecución (SSE)")
async def stream_flow_events(
    run_id: str,
    session: DbSession,
    service: FlowServiceDep,
    bus: EventBusDep,
    user: CurrentUser,
) -> StreamingResponse:
    detail = await service.get_detail(session, run_id, user_id=user.id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Ejecución no encontrada")
    run, _ = detail

    # Suscribirse antes de leer el historial evita huecos; los duplicados se descartan por seq.
    queue = bus.subscribe(run_id)
    history = bus.history(run_id)

    async def generate() -> AsyncIterator[str]:
        last_seq = 0
        try:
            if not history and run.status in ("completed", "failed"):
                yield _sse({"seq": 0, "run_id": run_id, "type": "run", "status": run.status, "error": run.error})
                return
            for event in history:
                last_seq = int(event["seq"])
                yield _sse(event)
                if bus.is_terminal(event):
                    return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_SEC)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if int(event["seq"]) <= last_seq:
                    continue
                last_seq = int(event["seq"])
                yield _sse(event)
                if bus.is_terminal(event):
                    return
        finally:
            bus.unsubscribe(run_id, queue)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
