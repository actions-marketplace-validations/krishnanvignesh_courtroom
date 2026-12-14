# Spec: Multi-Tenant RBAC Access Control

- `Actor(user_id, tenant_id, role)` where role is one of `"owner"`, `"admin"`, `"member"`, `"viewer"`.
- `Resource(resource_id, tenant_id, owner_id)`.
- `can_modify_resource(actor, resource)` returns `True` ONLY when `actor.tenant_id == resource.tenant_id` AND (`actor.role in {"owner", "admin"}` OR `actor.user_id == resource.owner_id`).
- Admins and owners in one tenant must NEVER be permitted to modify resources belonging to another tenant.
