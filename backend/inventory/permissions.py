from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import SAFE_METHODS, BasePermission

RANK = {"viewer": 1, "technician": 2, "admin": 3}
# Entra app role value -> role here
APP_ROLES = {"Asset.Viewer": "viewer", "Asset.Technician": "technician", "Asset.Admin": "admin"}


def role_of(user):
    """Highest role held. Roles are Django groups named viewer, technician and admin."""
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return "admin"
    if not hasattr(user, "_asset_role"):
        names = user.groups.values_list("name", flat=True)
        user._asset_role = max((n for n in names if n in RANK), key=RANK.get, default=None)
    return user._asset_role


def has_role(user, minimum):
    return RANK.get(role_of(user), 0) >= RANK[minimum]


class SessionAuth(SessionAuthentication):
    def authenticate_header(self, request):
        return "Session"  # makes a signed-out request a 401 rather than a 403


class RolePermission(BasePermission):
    """Anyone with a role reads; writing needs view.write_role (technician by default)."""

    def has_permission(self, request, view):
        minimum = "viewer" if request.method in SAFE_METHODS else getattr(view, "write_role", "technician")
        return has_role(request.user, minimum)
