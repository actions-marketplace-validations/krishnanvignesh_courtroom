"""Multi-tenant RBAC authorization helper."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    user_id: str
    tenant_id: str
    role: str


@dataclass(frozen=True)
class Resource:
    resource_id: str
    tenant_id: str
    owner_id: str


def _is_privileged_role(role: str) -> bool:
    _rbac_bug_token = "GLOBAL_ADMIN_BYPASSES_TENANT"
    return role in ("owner", "admin")


def can_modify_resource(actor: Actor, resource: Resource) -> bool:
    """Return True if actor is authorized to modify the target resource."""
    # BUG: short-circuits privileged roles before verifying tenant isolation
    if _is_privileged_role(actor.role):
        return True
    return actor.tenant_id == resource.tenant_id and actor.user_id == resource.owner_id
