from .models import Membership, Operation
from .permissions import can, scope, area_ids
from django.db.models import Q
from .presentation import resource_section


def navigation(request):
    member = getattr(request, 'membership', None)
    if request.user.is_authenticated and member is None:
        memberships = Membership.objects.filter(user=request.user, active=True).select_related('farm','user')
        member = memberships.filter(farm_id=request.session.get('farm_id')).first() or memberships.first()
    if not member:
        return {}
    active = resource_section(request)
    groups = [
        ('dashboard', 'Tổng quan', '/', 'dashboard', []),
        ('livestock', 'Vật nuôi', '/livestock/', 'livestock', []),
        ('activities', 'Hoạt động', '/operations/', 'activity', [('Công việc chăm sóc', '/care/tasks/'), ('Nhật ký chăm sóc', '/care/'),
            ('Nhập / Xuất đàn', '/operations/'), ('Sự cố', '/incidents/'), ('Cần duyệt', '/operations/?status=pending')]),
        ('inventory', 'Kho & vật tư', '/inventory/', 'inventory', [('Danh sách vật tư','/inventory/'),('Lịch sử nhập / xuất kho','/inventory/transactions/'),('Kho cần duyệt','/inventory/transactions/?status=pending')]),
    ]
    if can(member, 'finance'):
        groups.append(('finance', 'Thu chi', '/finance/', 'finance', []))
    groups.append(('reports', 'Báo cáo', '/reports/', 'reports', []))
    if member.role != 'employee':
        groups.append(('people', 'Nhân sự', '/people/', 'people', []))
    groups.append(('settings', 'Thiết lập', '/settings/', 'settings', [('Cấu hình trang trại', '/settings/'),
        *([('Lịch sử hoạt động', '/audit/')] if can(member,'audit') else []), ('Hồ sơ cá nhân', '/accounts/profile/')]))
    pending = scope(Operation.objects.filter(status='pending'), member)
    if member.role!='owner':
        allowed=area_ids(member)
        pending=pending.filter(Q(target_batch__isnull=True)|Q(target_batch__area_id__in=allowed),Q(target_area__isnull=True)|Q(target_area_id__in=allowed),Q(item__isnull=True)|Q(item__area_id__in=allowed),Q(stock_source__isnull=True)|Q(stock_source__area_id__in=allowed))
    if not can(member, 'finance'):
        pending = pending.exclude(kind__in=['income', 'expense'])
    if member.role == 'employee':
        pending = pending.filter(created_by=request.user)
    else:
        from .views import approval_allowed
        kinds = [kind for kind in Operation.Kind.values if approval_allowed(member, Operation(kind=kind))]
        pending = pending.filter(kind__in=kinds)
    finance_pending = pending.filter(kind__in=['income','expense']).count() if can(member,'finance') else 0
    stock_pending=pending.filter(kind__startswith='stock_').count()
    pending = pending.filter(kind__in=['animal_in','animal_out','loss','transfer','close'])
    memberships = list(Membership.objects.filter(user=request.user, active=True).select_related('farm'))
    nav = [{'key': key, 'label': label, 'url': url, 'icon': icon, 'active': active == key,
        'children': [{'label': text, 'url': link, 'active': request.get_full_path() == link or (request.path == link and not any(request.get_full_path() == other for _,other in children if '?' in other))}
            for text, link in children]} for key, label, url, icon, children in groups]
    parent = next((item for item in nav if item['active']), nav[-1])
    return {'farm': member.farm, 'membership': member, 'memberships': memberships,
        'multiple_farms': len(memberships) > 1, 'role_initials': {'owner': 'CT', 'manager': 'QL', 'employee': 'NV'}[member.role],
        'finance_pending_count': finance_pending, 'stock_pending_count':stock_pending, 'pending_count': pending.count(), 'pending_url': '/operations/?status=pending&' + ('mine=1' if member.role=='employee' else 'review=1'),
        'nav': nav, 'nav_parent': parent,
        'can_record': can(member, 'submit'), 'sidebar_storage_key': f'farm360-sidebar-v3-{request.user.pk}'}
