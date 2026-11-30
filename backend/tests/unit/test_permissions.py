from app.permissions import Permission, Role, assignable_roles, has_permission


def test_owner_has_every_permission() -> None:
    assert all(has_permission(Role.OWNER, p) for p in Permission)


def test_admin_cannot_delete_workspace_but_manages_members() -> None:
    assert not has_permission(Role.ADMIN, Permission.WORKSPACE_MANAGE)
    assert has_permission(Role.ADMIN, Permission.MEMBERS_MANAGE)
    assert has_permission(Role.ADMIN, Permission.WORKSPACE_SETTINGS)


def test_dispatcher_writes_resources_but_not_members() -> None:
    assert has_permission(Role.DISPATCHER, Permission.RESOURCES_WRITE)
    assert has_permission(Role.DISPATCHER, Permission.PLANS_WRITE)
    assert not has_permission(Role.DISPATCHER, Permission.MEMBERS_MANAGE)


def test_driver_only_sees_own_routes() -> None:
    granted = {p for p in Permission if has_permission(Role.DRIVER, p)}

    assert granted == {Permission.ROUTES_OWN}


def test_viewer_is_read_only() -> None:
    assert has_permission(Role.VIEWER, Permission.RESOURCES_READ)
    assert has_permission(Role.VIEWER, Permission.REPORTS_READ)
    assert not has_permission(Role.VIEWER, Permission.RESOURCES_WRITE)
    assert not has_permission(Role.VIEWER, Permission.USAGE_READ)


def test_assignable_roles() -> None:
    assert assignable_roles(Role.OWNER) == {Role.ADMIN, Role.DISPATCHER, Role.DRIVER, Role.VIEWER}
    assert assignable_roles(Role.ADMIN) == {Role.DISPATCHER, Role.DRIVER, Role.VIEWER}
    assert assignable_roles(Role.DISPATCHER) == set()
    assert Role.OWNER not in assignable_roles(Role.OWNER)
