"""Roles and what each role may do (spec §F).

Endpoints ask for a *permission*, never a role name, so changing what a role can
do is a one-line edit here instead of a hunt through routers.
"""

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    DISPATCHER = "dispatcher"
    DRIVER = "driver"
    VIEWER = "viewer"


class Permission(StrEnum):
    WORKSPACE_MANAGE = "workspace.manage"  # delete workspace
    WORKSPACE_SETTINGS = "workspace.settings"  # edit workspace & settings
    MEMBERS_MANAGE = "members.manage"
    RESOURCES_READ = "resources.read"  # warehouses, vehicles, drivers, deliveries, plans
    RESOURCES_WRITE = "resources.write"
    PLANS_WRITE = "plans.write"  # create / optimize / publish route plans
    REPORTS_READ = "reports.read"
    USAGE_READ = "usage.read"
    ROUTES_OWN = "routes.own"  # see own published route, update own stop status


_STAFF = frozenset(
    {
        Permission.RESOURCES_READ,
        Permission.RESOURCES_WRITE,
        Permission.PLANS_WRITE,
        Permission.REPORTS_READ,
        Permission.USAGE_READ,
        Permission.ROUTES_OWN,
    }
)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: _STAFF
    | {Permission.WORKSPACE_MANAGE, Permission.WORKSPACE_SETTINGS, Permission.MEMBERS_MANAGE},
    Role.ADMIN: _STAFF | {Permission.WORKSPACE_SETTINGS, Permission.MEMBERS_MANAGE},
    Role.DISPATCHER: _STAFF,
    Role.DRIVER: frozenset({Permission.ROUTES_OWN}),
    Role.VIEWER: frozenset({Permission.RESOURCES_READ, Permission.REPORTS_READ}),
}


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[role]


def assignable_roles(actor: Role) -> frozenset[Role]:
    """Roles `actor` may grant to, or take away from, another member.
    Nobody can grant `owner`; admins can't create or touch other admins."""
    if actor is Role.OWNER:
        return frozenset({Role.ADMIN, Role.DISPATCHER, Role.DRIVER, Role.VIEWER})
    if actor is Role.ADMIN:
        return frozenset({Role.DISPATCHER, Role.DRIVER, Role.VIEWER})
    return frozenset()
