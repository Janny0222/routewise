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
