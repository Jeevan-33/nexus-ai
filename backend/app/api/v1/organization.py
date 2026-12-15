"""Organization settings, members, suppliers and audit log.

Every endpoint needs a signed-in user. The services check the role.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import DatabaseDep, PrincipalDep
from app.api.v1.prefix import PREFIX
from app.schemas.errors import error_docs
from app.schemas.organization import (
    AuditEntry,
    MemberCreate,
    MemberOut,
    OrganizationOut,
    OrganizationUpdate,
    RoleUpdate,
    SupplierCreate,
    SupplierOut,
    SupplierUpdate,
)
from app.security.principal import Role
from app.services import members, organizations, suppliers

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]

router = APIRouter(prefix=PREFIX, responses=error_docs(401, 403, 413, 422))


@router.get("/organization", tags=["organization"])
def get_organization(who: PrincipalDep, database: DatabaseDep) -> OrganizationOut:
    return organizations.get(database, who)


@router.patch("/organization", tags=["organization"])
def update_organization(
    body: OrganizationUpdate, who: PrincipalDep, database: DatabaseDep
) -> OrganizationOut:
    return organizations.rename(database, who, body.name)


@router.get("/audit-logs", tags=["organization"])
def audit_logs(
    who: PrincipalDep, database: DatabaseDep, limit: Limit = 50, offset: Offset = 0
) -> list[AuditEntry]:
    return organizations.audit_log(database, who, limit, offset)


@router.get("/members", tags=["members"])
def list_members(who: PrincipalDep, database: DatabaseDep) -> list[MemberOut]:
    return [
        MemberOut(user_id=user_id, email=email, role=role)
        for user_id, email, role in members.list_members(database, who)
    ]


@router.post("/members", status_code=201, tags=["members"], responses=error_docs(409))
def add_member(body: MemberCreate, who: PrincipalDep, database: DatabaseDep) -> MemberOut:
    role = Role.from_stored(body.role)
    user_id = members.add_member(database, who, body.email, body.password, role)
    return MemberOut(user_id=user_id, email=body.email, role=body.role)


@router.patch(
    "/members/{user_id}", status_code=204, tags=["members"], responses=error_docs(404, 409)
)
def change_role(user_id: UUID, body: RoleUpdate, who: PrincipalDep, database: DatabaseDep) -> None:
    members.change_role(database, who, user_id, Role.from_stored(body.role))


@router.delete(
    "/members/{user_id}", status_code=204, tags=["members"], responses=error_docs(404, 409)
)
def remove_member(user_id: UUID, who: PrincipalDep, database: DatabaseDep) -> None:
    members.remove_member(database, who, user_id)


@router.get("/suppliers", tags=["suppliers"])
def list_suppliers(
    who: PrincipalDep, database: DatabaseDep, limit: Limit = 50, offset: Offset = 0
) -> list[SupplierOut]:
    return suppliers.list_suppliers(database, who, limit, offset)


@router.post("/suppliers", status_code=201, tags=["suppliers"], responses=error_docs(409))
def create_supplier(body: SupplierCreate, who: PrincipalDep, database: DatabaseDep) -> SupplierOut:
    return suppliers.create(database, who, body.name, body.default_lead_time_days)


@router.patch("/suppliers/{supplier_id}", tags=["suppliers"], responses=error_docs(404, 409))
def update_supplier(
    supplier_id: UUID, body: SupplierUpdate, who: PrincipalDep, database: DatabaseDep
) -> SupplierOut:
    return suppliers.update(database, who, supplier_id, body.model_dump(exclude_unset=True))
