import subprocess
from functools import lru_cache
from pathlib import Path
from typing import cast
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import BrandSettings, KeywordRule
from app.repositories.settings_repository import SettingsRepository
from app.schemas.settings import (
    BrandSettingsRead,
    BrandSettingsUpdate,
    KeywordRuleCreate,
    KeywordRuleRead,
    KeywordRuleUpdate,
    LogoPosition,
    RuleActionType,
    RuleAnimation,
    RulePosition,
    SettingsBundleRead,
)

ALLOWED_IMAGE_EXTS = {".png", ".webp", ".jpg", ".jpeg"}
FALLBACK_FONTS = ["DejaVu Sans", "Liberation Sans", "Cantarell", "Comfortaa", "Adwaita Sans", "Droid Sans"]
PREFERRED_FONT_ORDER = [
    "DejaVu Sans",
    "Cantarell",
    "Comfortaa",
    "Adwaita Sans",
    "Droid Sans",
    "Liberation Sans",
    "Ubuntu",
    "Noto Sans",
    "Montserrat",
    "Roboto",
]


@lru_cache
def discover_system_fonts() -> list[str]:
    """Devuelve familias tipográficas con soporte latino/español disponibles en el sistema."""
    try:
        output = subprocess.check_output(
            ["fc-list", ":lang=es", "family"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        return list(FALLBACK_FONTS)

    raw_families: set[str] = set()
    for line in output.splitlines():
        primary = line.split(",")[0].strip()
        if not primary or len(primary) > 40:
            continue
        if any(skip in primary.lower() for skip in ("emoji", "symbol", "math", "dingbat", "arabic", "hebrew", "cjk")):
            continue
        raw_families.add(primary)

    if not raw_families:
        return list(FALLBACK_FONTS)

    ordered: list[str] = [f for f in PREFERRED_FONT_ORDER if f in raw_families]
    remaining = sorted(f for f in raw_families if f not in ordered)
    return (ordered + remaining)[:30]


class SettingsService:
    """Gestiona la configuración de marca, logo y reglas de palabras clave."""

    def __init__(self, *, brand_dir: Path) -> None:
        self._repo = SettingsRepository()
        self._brand_dir = brand_dir

    @property
    def brand_dir(self) -> Path:
        self._brand_dir.mkdir(parents=True, exist_ok=True)
        return self._brand_dir

    def _asset_url(self, stored_path: str | None) -> str | None:
        if not stored_path:
            return None
        path = Path(stored_path)
        if not path.is_file():
            return None
        return f"/api/settings/assets/{path.name}"

    def _to_brand_read(self, brand: BrandSettings) -> BrandSettingsRead:
        return BrandSettingsRead(
            channel_name=brand.channel_name,
            channel_handle=brand.channel_handle,
            logo_url=self._asset_url(brand.logo_path),
            logo_position=cast(LogoPosition, brand.logo_position),
            logo_scale_pct=brand.logo_scale_pct,
            logo_opacity=brand.logo_opacity,
            logo_always_visible=brand.logo_always_visible,
            font_family=brand.font_family,
            font_size_vertical=brand.font_size_vertical,
            font_size_horizontal=brand.font_size_horizontal,
            text_color=brand.text_color,
            outline_color=brand.outline_color,
            primary_color=brand.primary_color,
            accent_color=brand.accent_color,
            banner_bg_color=brand.banner_bg_color,
            updated_at=brand.updated_at,
        )

    def _to_rule_read(self, rule: KeywordRule) -> KeywordRuleRead:
        return KeywordRuleRead(
            id=rule.id,
            enabled=rule.enabled,
            keywords=rule.keywords,
            action_type=cast(RuleActionType, rule.action_type),
            display_text=rule.display_text,
            asset_url=self._asset_url(rule.asset_path),
            position=cast(RulePosition, rule.position),
            duration_sec=rule.duration_sec,
            animation=cast(RuleAnimation, rule.animation),
            created_at=rule.created_at,
        )

    async def get_bundle(self, session: AsyncSession) -> SettingsBundleRead:
        brand = await self._repo.get_or_create_brand(session)
        rules = await self._repo.list_rules(session)
        return SettingsBundleRead(
            brand=self._to_brand_read(brand),
            rules=[self._to_rule_read(r) for r in rules],
            available_fonts=discover_system_fonts(),
        )

    async def update_brand(self, session: AsyncSession, payload: BrandSettingsUpdate) -> BrandSettingsRead:
        brand = await self._repo.get_or_create_brand(session)
        for field, value in payload.model_dump().items():
            setattr(brand, field, value)
        saved = await self._repo.save_brand(session, brand)
        return self._to_brand_read(saved)

    async def save_logo(self, session: AsyncSession, file: UploadFile) -> BrandSettingsRead:
        ext = Path(file.filename or "").suffix.lower()
        if ext not in ALLOWED_IMAGE_EXTS:
            raise ValueError("Formato no soportado. Usa PNG, WebP o JPG.")
        brand = await self._repo.get_or_create_brand(session)
        if brand.logo_path:
            Path(brand.logo_path).unlink(missing_ok=True)
        target = self.brand_dir / f"logo-{uuid4().hex[:8]}{ext}"
        target.write_bytes(await file.read())
        brand.logo_path = str(target)
        saved = await self._repo.save_brand(session, brand)
        return self._to_brand_read(saved)

    async def delete_logo(self, session: AsyncSession) -> BrandSettingsRead:
        brand = await self._repo.get_or_create_brand(session)
        if brand.logo_path:
            Path(brand.logo_path).unlink(missing_ok=True)
            brand.logo_path = None
        saved = await self._repo.save_brand(session, brand)
        return self._to_brand_read(saved)

    async def create_rule(self, session: AsyncSession, payload: KeywordRuleCreate) -> KeywordRuleRead:
        rule = KeywordRule(**payload.model_dump())
        saved = await self._repo.create_rule(session, rule)
        return self._to_rule_read(saved)

    async def update_rule(
        self,
        session: AsyncSession,
        rule_id: int,
        payload: KeywordRuleUpdate,
    ) -> KeywordRuleRead | None:
        rule = await self._repo.get_rule(session, rule_id)
        if rule is None:
            return None
        for field, value in payload.model_dump().items():
            setattr(rule, field, value)
        saved = await self._repo.save_rule(session, rule)
        return self._to_rule_read(saved)

    async def delete_rule(self, session: AsyncSession, rule_id: int) -> bool:
        rule = await self._repo.get_rule(session, rule_id)
        if rule is None:
            return False
        if rule.asset_path:
            Path(rule.asset_path).unlink(missing_ok=True)
        await self._repo.delete_rule(session, rule)
        return True

    async def save_rule_asset(self, session: AsyncSession, rule_id: int, file: UploadFile) -> KeywordRuleRead | None:
        ext = Path(file.filename or "").suffix.lower()
        if ext not in ALLOWED_IMAGE_EXTS:
            raise ValueError("Formato no soportado. Usa PNG, WebP o JPG.")
        rule = await self._repo.get_rule(session, rule_id)
        if rule is None:
            return None
        if rule.asset_path:
            Path(rule.asset_path).unlink(missing_ok=True)
        target = self.brand_dir / f"rule-{rule_id}-{uuid4().hex[:8]}{ext}"
        target.write_bytes(await file.read())
        rule.asset_path = str(target)
        saved = await self._repo.save_rule(session, rule)
        return self._to_rule_read(saved)

    def resolve_asset(self, filename: str) -> Path | None:
        safe_name = Path(filename).name
        if safe_name != filename:
            return None
        candidate = (self.brand_dir / safe_name).resolve()
        if not candidate.is_relative_to(self.brand_dir.resolve()) or not candidate.is_file():
            return None
        return candidate
