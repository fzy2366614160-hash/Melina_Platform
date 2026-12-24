from typing import Any, Dict

from pydantic import BaseModel, Field


class DataPayload(BaseModel):
    data: Dict[str, Any] = Field(default_factory=dict)
