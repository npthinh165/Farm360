"""Every view and every write service checks both membership and area scope."""
from django.core.exceptions import PermissionDenied

from .models import Area, Membership


DEFAULT_PERMISSIONS = {
    "manager": {"livestock_write", "individual_write", "stock_write", "audit", "care", "incident", "submit"},
    "employee": {"care", "incident", "submit", "audit"},
}
DELEGATABLE = {"configure", "close_batch", "stock_adjust", "finance", "export", "individual_write", "stock_write", "approve_stock", "approve_livestock", "attendance", "payroll", "delete_records"}


def membership_for(user, farm):
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        raise PermissionDenied("Hãy đăng nhập để tiếp tục.")
    membership = Membership.objects.filter(user=user, farm=farm, active=True).first()
    if not membership:
        raise PermissionDenied("Bạn không có quyền truy cập trang trại này.")
    return membership


def can(membership, action):
    if not membership or not membership.active or not membership.user_id or not membership.user.is_active:
        return False
    if membership.role == "owner":
        return True
    if action in DEFAULT_PERMISSIONS.get(membership.role, set()):
        return True
    # Employee access to finance reports is never implicit in proposal rights.
    if action in {"finance","attendance","payroll","approve_livestock","approve_stock","stock_adjust","close_batch","delete_records"} and membership.role == "employee":
        return False
    return action in DELEGATABLE and action in membership.grants


def require(membership, action):
    if not can(membership, action):
        raise PermissionDenied("Bạn chưa được cấp quyền thực hiện thao tác này.")


def area_ids(membership):
    """Assignment to a parent includes its descendants, never sibling areas."""
    if not membership.active:
        return set()
    if membership.role == "owner":
        return set(Area.objects.filter(farm_id=membership.farm_id).values_list("pk", flat=True))
    selected = set(membership.areas.filter(farm_id=membership.farm_id).values_list("pk", flat=True))
    children = list(Area.objects.filter(farm_id=membership.farm_id).values_list("pk", "parent_id"))
    while True:
        expanded = selected | {pk for pk, parent in children if parent in selected}
        if expanded == selected:
            return selected
        selected = expanded


def scope(queryset, membership, area_field="area"):
    if not membership or not membership.active or not membership.user_id or not membership.user.is_active:
        return queryset.none()
    queryset = queryset.filter(farm_id=membership.farm_id)
    if membership.role == "owner":
        return queryset
    if not area_field:
        return queryset
    return queryset.filter(**{f"{area_field}__in": area_ids(membership)})


def assert_scope(membership, area):
    if not membership.active or not membership.user_id or not membership.user.is_active or not area or area.farm_id != membership.farm_id:
        raise PermissionDenied("Dữ liệu nằm ngoài trang trại được cấp quyền.")
    if membership.role != "owner" and area.pk not in area_ids(membership):
        raise PermissionDenied("Khu vực này nằm ngoài phạm vi được phân công.")
