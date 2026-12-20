import shutil
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flow import Render
from app.repositories.render_repository import RenderRepository, RenderWithMeta
from app.services.r2_storage import ObjectStorage


class RenderService:
    """Biblioteca de clips renderizados."""

    def __init__(self, object_storage: ObjectStorage | None = None) -> None:
        self._renders = RenderRepository()
        self._object_storage = object_storage

    async def list_renders(self, session: AsyncSession, *, user_id: int | None = None) -> list[Render]:
        if user_id is None:
            return await self._renders.list_all(session)
        return await self._renders.list_for_user(session, user_id)

    async def list_renders_with_meta(self, session: AsyncSession, *, user_id: int) -> list[RenderWithMeta]:
        return await self._renders.list_with_meta_for_user(session, user_id)

    async def get_render(
        self,
        session: AsyncSession,
        render_id: int,
        *,
        user_id: int | None = None,
    ) -> Render | None:
        if user_id is None:
            return await self._renders.get(session, render_id)
        return await self._renders.get_for_user(session, render_id, user_id)

    async def get_render_with_meta(
        self,
        session: AsyncSession,
        render_id: int,
        *,
        user_id: int,
    ) -> RenderWithMeta | None:
        return await self._renders.get_with_meta_for_user(session, render_id, user_id)

    async def delete_render(
        self,
        session: AsyncSession,
        render_id: int,
        *,
        user_id: int | None = None,
    ) -> bool:
        render = await self.get_render(session, render_id, user_id=user_id)
        if render is None:
            return False

        run_id = render.run_id
        storage_key = render.storage_key
        file_path = Path(render.file_path)
        run_renders_dir = file_path.parent
        storage_root = run_renders_dir.parent.parent

        if storage_key and self._object_storage is not None:
            await self._object_storage.delete_object(storage_key)
        if render.thumbnail_storage_key and self._object_storage is not None:
            await self._object_storage.delete_object(render.thumbnail_storage_key)

        if render.thumbnail_path:
            thumb_file = Path(render.thumbnail_path)
            thumb_file.unlink(missing_ok=True)
            if thumb_file.parent.is_dir() and not any(thumb_file.parent.iterdir()):
                thumb_file.parent.rmdir()

        file_path.unlink(missing_ok=True)
        if run_renders_dir.is_dir() and not any(run_renders_dir.iterdir()):
            run_renders_dir.rmdir()

        await self._renders.delete(session, render)

        if await self._renders.count_by_run(session, run_id) == 0:
            downloads_dir = storage_root / "downloads" / run_id
            if downloads_dir.is_dir():
                shutil.rmtree(downloads_dir, ignore_errors=True)

        return True
