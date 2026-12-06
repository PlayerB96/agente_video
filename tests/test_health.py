from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


async def test_health_endpoint_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "Video AI Agent"
    assert payload["components"]["database"]["status"] == "ok"
    assert "ffmpeg" in payload["components"]
    assert "openai" in payload["components"]
    assert "makemyclip_mcp" in payload["components"]


async def test_spa_fallback_serves_index_and_preserves_api_404(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>Video AI Agent SPA</body></html>")

    settings = Settings(
        app_env="test",
        storage_dir=tmp_path / "storage",
        frontend_dist_dir=dist_dir,
    )
    app = create_app(settings=settings)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        spa_response = await test_client.get("/pipelines/123")
        assert spa_response.status_code == 200
        assert "Video AI Agent SPA" in spa_response.text

        missing_api = await test_client.get("/api/does-not-exist")
        assert missing_api.status_code == 404
