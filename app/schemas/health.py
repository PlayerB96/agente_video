from typing import Literal

from pydantic import BaseModel

StatusKind = Literal["ok", "degraded", "missing", "unconfigured"]


class ComponentCheck(BaseModel):
    """Estado individual de un componente o dependencia local."""

    status: StatusKind
    detail: str


class HealthResponse(BaseModel):
    """Respuesta del endpoint de salud del sistema."""

    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    environment: str
    components: dict[str, ComponentCheck]
