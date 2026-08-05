"""The A2A message envelope every handoff travels in."""

import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict

Role = Literal["request", "response", "error"]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    msg_id: str
    task_id: str
    from_agent: str
    to_agent: str
    role: Role
    payload: dict
    created_at: str


def new_message(task_id: str, from_agent: str, to_agent: str, role: Role,
                payload: dict) -> Message:
    return Message(
        msg_id=uuid.uuid4().hex,
        task_id=task_id,
        from_agent=from_agent,
        to_agent=to_agent,
        role=role,
        payload=payload,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
