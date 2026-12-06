from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.core.dependencies import DbSession, get_current_user
from app.schemas.settings import (
    BrandSettingsRead,
    BrandSettingsUpdate,
    KeywordRuleCreate,
    KeywordRuleRead,
    KeywordRuleUpdate,
    SettingsBundleRead,
)
from app.services.container import get_settings_service
from app.services.settings_service import SettingsService

router = APIRouter(
    prefix="/settings",
    tags=["settings"],
    dependencies=[Depends(get_current_user)],
)

SettingsServiceDep = Annotated[SettingsService, Depends(get_settings_service)]


@router.get("", response_model=SettingsBundleRead, summary="Obtiene configuración de marca, reglas y fuentes")
async def get_settings_bundle(session: DbSession, service: SettingsServiceDep) -> SettingsBundleRead:
    return await service.get_bundle(session)


@router.put("", response_model=BrandSettingsRead, summary="Actualiza tipografía, colores y parámetros del logo")
async def update_brand_settings(
    payload: BrandSettingsUpdate,
    session: DbSession,
    service: SettingsServiceDep,
) -> BrandSettingsRead:
    return await service.update_brand(session, payload)


@router.post("/logo", response_model=BrandSettingsRead, summary="Sube el logo del canal")
async def upload_logo(
    session: DbSession,
    service: SettingsServiceDep,
    file: Annotated[UploadFile, File(description="Logo PNG, WebP o JPG")],
) -> BrandSettingsRead:
    try:
        return await service.save_logo(session, file)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/logo", response_model=BrandSettingsRead, summary="Elimina el logo del canal")
async def delete_logo(session: DbSession, service: SettingsServiceDep) -> BrandSettingsRead:
    return await service.delete_logo(session)


@router.post("/rules", status_code=201, response_model=KeywordRuleRead, summary="Crea una regla por palabra clave")
async def create_rule(
    payload: KeywordRuleCreate,
    session: DbSession,
    service: SettingsServiceDep,
) -> KeywordRuleRead:
    return await service.create_rule(session, payload)


@router.put("/rules/{rule_id}", response_model=KeywordRuleRead, summary="Actualiza una regla por palabra clave")
async def update_rule(
    rule_id: int,
    payload: KeywordRuleUpdate,
    session: DbSession,
    service: SettingsServiceDep,
) -> KeywordRuleRead:
    updated = await service.update_rule(session, rule_id, payload)
    if updated is None:
        raise HTTPException(status_code=404, detail="Regla no encontrada")
    return updated


@router.delete("/rules/{rule_id}", status_code=204, summary="Elimina una regla por palabra clave")
async def delete_rule(rule_id: int, session: DbSession, service: SettingsServiceDep) -> None:
    deleted = await service.delete_rule(session, rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Regla no encontrada")


@router.post(
    "/rules/{rule_id}/asset",
    response_model=KeywordRuleRead,
    summary="Sube una ilustración o emoji PNG para una regla",
)
async def upload_rule_asset(
    rule_id: int,
    session: DbSession,
    service: SettingsServiceDep,
    file: Annotated[UploadFile, File(description="Ilustración o emoji PNG, WebP o JPG")],
) -> KeywordRuleRead:
    try:
        updated = await service.save_rule_asset(session, rule_id, file)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Regla no encontrada")
    return updated


@router.get("/assets/{filename}", summary="Sirve el logo o assets de marca")
async def get_brand_asset(filename: str, service: SettingsServiceDep) -> FileResponse:
    path = service.resolve_asset(filename)
    if path is None:
        raise HTTPException(status_code=404, detail="Asset no encontrado")
    return FileResponse(path)
