from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class Event(BaseModel):
    """The envelope every message travels in.

    Unknown fields are ignored, so a consumer on an old version can read a newer message.
    """

    model_config = ConfigDict(extra="ignore")

    event_id: UUID = Field(default_factory=uuid4)
    type: str
    version: int = 1
    occurred_at: datetime
    trace_id: str
    aggregate_id: str
    sequence: int = 0
    payload: dict
