from pydantic import BaseModel

from app.agent.tools.thumbnail import IllustrationPosition, ThumbnailTemplate

__all__ = [
    "IllustrationPosition",
    "ThumbnailSuggestResponse",
    "ThumbnailTemplate",
]


class ThumbnailSuggestResponse(BaseModel):
    suggestions: list[str]
