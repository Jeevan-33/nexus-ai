"""Organization settings, members, suppliers and the audit log."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import Email, Name, NewPassword, RequestModel, RoleName


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    country: str
    currency: str
    timezone: str
    locale: str
    date_format: str


class OrganizationUpdate(RequestModel):
    name: Name


class MemberCreate(RequestModel):
    email: Email
    password: NewPassword
    role: RoleName


class RoleUpdate(RequestModel):
    role: RoleName


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    role: str


class SupplierCreate(RequestModel):
    name: Name
    default_lead_time_days: int = Field(strict=True, ge=0, le=365)


class SupplierUpdate(RequestModel):
    name: Name | None = None
    default_lead_time_days: int | None = Field(default=None, strict=True, ge=0, le=365)

    @model_validator(mode="after")
    def something_to_change(self) -> "SupplierUpdate":
        given = self.model_dump(exclude_unset=True)
        if not given or None in given.values():
            raise ValueError("give at least one field, and none of them empty")
        return self


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    default_lead_time_days: int


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    occurred_at: datetime
    actor_user_id: UUID | None
    action: str
    outcome: str
    target_type: str | None
    target_id: UUID | None
    details: dict[str, Any]
