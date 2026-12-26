from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Issue(StrictModel):
    request_id: UUID
    machine_id: UUID
    kind: Literal["install", "remove", "repair", "upgrade", "feature"]
    package_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    device_id: UUID | None = None


class SignedMessage(StrictModel):
    action: Literal["start", "bind", "outcome", "status"]
    operation_id: UUID
    claim_id: UUID
    machine_id: UUID
    package_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    kind: Literal["install", "remove", "repair", "upgrade", "feature"]
    issued_at: int = Field(strict=True)
    expires_at: int = Field(strict=True)
    device_id: UUID | None = None
    device_uid: str | None = Field(default=None, min_length=1, max_length=120)
    receipt_id: UUID | None = None
    outcome: Literal["completion_pending", "failed", "recovery_required"] | None = None


class BrokerCall(StrictModel):
    message: SignedMessage
    signature: str = Field(min_length=80, max_length=160, repr=False)
    device_credential: SecretStr | None = Field(default=None, max_length=256)
