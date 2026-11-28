"""HTTP boundary: current membership, scope and permissions on every request."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.forms.models import model_to_dict
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from . import forms
from .models import (AccountSecurityState, Animal, Area, AuditLog, Batch, Breed, CareLog, CustomField, Farm, LoginAlias,
    FinanceCategory, Incident, InventoryItem, Membership, Operation, Species)
from .permissions import area_ids, assert_scope, can, membership_for, require, scope
from .services import review_operation, save_care, submit_operation, validate_custom_data
from .reporting import balance_rows, initial_in_period, inside, period, safe_date
from .presentation import GROUPS, detail_back, STATUS_TONES, operation_group, return_url, with_return, reset_url, operation_url, operation_list_url, finance_group
from . import ui
from .inline_catalog import inline_transaction, install_combos
from .defaults import seed_defaults


def record_audit(membership, action, obj, before=None):
    def snapshot(instance):
        data = model_to_dict(instance, exclude=['password', 'image'])
        return json.loads(json.dumps(data, default=str))
    AuditLog.objects.create(farm=membership.farm, actor=membership.user, action=action,
        object_type=obj._meta.model_name, object_id=str(obj.pk), before=before or {}, after=snapshot(obj))


def active_farm(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        memberships = Membership.objects.filter(user=request.user, active=True).select_related('farm', 'user')
        membership = memberships.filter(farm_id=request.session.get('farm_id')).first() or memberships.first()
        if not membership:
            return redirect('/farms/new/')
        request.membership = membership
        posted_farm=(request.POST.get('_farm_context') or request.headers.get('X-Farm-Context')) if request.method=='POST' else None
        if posted_farm and posted_farm != str(membership.farm_id):
            raise PermissionDenied('Trang trại đã thay đổi. Mở lại biểu mẫu tại đúng trang trại trước khi lưu.')
        if request.session.get('farm_id') != membership.farm_id:
            request.session['farm_id'] = membership.farm_id
        return view(request, *args, **kwargs)
    return wrapped


def number(value):
    if value is None:
        return '—'
    val = Decimal(str(value))
    return f'{val:,.3f}'.rstrip('0').rstrip('.').translate(str.maketrans({',':'.','.':','}))


def cell(value, badge=False, state=None):
    return {'text': value if value not in (None, '') else '—', 'badge': badge, 'tone': STATUS_TONES.get(state, 'neutral')}


def display_value(value):
    if value is None or value == '':
        return '—'
    if isinstance(value, bool):
        return 'Có' if value else 'Không'
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime('%d/%m/%Y %H:%M') if timezone.is_aware(value) else value.strftime('%d/%m/%Y %H:%M')
    if isinstance(value, date):
        return value.strftime('%d/%m/%Y')
    if isinstance(value, Decimal):
        return number(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    return value


def row(url, *values):
    return {'url': url, 'cells': [v if isinstance(v, dict) else cell(v) for v in values]}


def columns(*labels):
    return [{'key': str(i), 'label': label} for i, label in enumerate(labels)]


def show_form(request, form, title, cancel='/', help_text='', submit_choices=None):
    if isinstance(form, forms.ScopedForm):
        install_combos(form)
        original = getattr(request, "inline_original", request.POST)
        for name, field in form.fields.items():
            if hasattr(field.widget, "new_value"):
                field.widget.new_value = original.get("new_" + name, "")
    context = ui.form_context(request, form)
    context['known_units'] = sorted(set(['con','kg','g','tấn','tạ','lô','bao','chai','lọ','lít','ml','hộp','cái','quả','m²','ngày']) | set(Operation.objects.filter(farm=request.membership.farm).exclude(unit='').values_list('unit',flat=True)) | set(InventoryItem.objects.filter(farm=request.membership.farm).values_list('unit',flat=True))) if hasattr(request,'membership') else []
    context["inline_values"] = getattr(request,"inline_original",request.POST)
    context["modal_form"] = request.GET.get("modal") == "1"
    allowed_parents=('/livestock/',) if cancel=='/areas/' else ()
    if cancel=='/batches/':
        area_id=getattr(form.instance,'area_id',None) or form.initial.get('area')
        allowed_parents=('/livestock/',)+( (f'/livestock/areas/{area_id}/',) if area_id else () )
    context.update({'form': form, 'page_title': title, 'title': title,
        'cancel_url': return_url(request, cancel), 'back_url': return_url(request,cancel) if context['modal_form'] else detail_back(request,cancel,allowed_parents), 'submit_label': 'Lưu thông tin', 'help_text': help_text,
        'submit_choices': submit_choices or []})
    return render(request, 'farm/form.html', context)


def form_error(form, exc):
    if hasattr(exc, 'message_dict'):
        for name, errors in exc.message_dict.items():
            form.add_error(name if name in form.fields else None, errors)
    else:
        form.add_error(None, exc.messages if hasattr(exc, 'messages') else str(exc))


def register(request):
    if request.user.is_authenticated:
        return redirect('/')
    form = forms.RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            user = form.save()
            farm = Farm.objects.create(name=form.cleaned_data['farm_name'])
            member = Membership.objects.create(farm=farm, user=user, role='owner')
            LoginAlias.objects.create(user=user, kind='email', value=user.email.lower(), issued_by=user)
            seed_defaults(farm)
            record_audit(member, 'Đăng ký trang trại', farm)
        login(request, user)
        request.session['farm_id'] = farm.pk
        messages.success(request, 'Trang trại đã được tạo. Danh mục mẫu đã sẵn sàng; hãy thêm khu nuôi để bắt đầu.')
        return redirect('/settings/')
    return render(request, 'registration/form.html', {'form': form, 'title': 'Tạo tài khoản Farm360',
        'page_title': 'Tạo tài khoản', 'submit_label': 'Tạo trang trại', 'cancel_url': '/accounts/login/'})


@login_required
def new_farm(request):
    form = forms.FarmForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            farm = form.save()
            member = Membership.objects.create(farm=farm, user=request.user, role='owner')
            seed_defaults(farm)
            record_audit(member, 'Tạo trang trại', farm)
        request.session['farm_id'] = farm.pk
        return redirect('/settings/')
    return show_form(request, form, 'Tạo trang trại', '/settings/', help_text='Dữ liệu và quyền của từng trang trại được quản lý độc lập.')


@login_required
@require_POST
def switch_farm(request):
    member = get_object_or_404(Membership, user=request.user, farm_id=request.POST.get('farm_id'), active=True)
    request.session['farm_id'] = member.farm_id
    return redirect('/')


@active_farm
def profile(request):
    form = forms.ProfileForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Đã cập nhật thông tin cá nhân.')
        return redirect('/accounts/profile/')
    return show_form(request, form, 'Thông tin cá nhân')


REGISTRY = {
    'batches': (Batch, forms.BatchForm, 'Đàn & lứa nuôi', 'livestock_write', 'area'),
    'care': (CareLog, forms.CareForm, 'Nhật ký chăm sóc', 'care', 'batch__area'),
    'inventory': (InventoryItem, forms.ItemForm, 'Kho & vật tư', 'stock_write', 'area'),
    'areas': (Area, forms.AreaForm, 'Khu vực & khu nuôi', 'configure', 'pk'),
    'species': (Species, forms.SpeciesForm, 'Danh mục loài', 'configure', ''),
    'breeds': (Breed, forms.BreedForm, 'Danh mục giống', 'configure', ''),
    'fields': (CustomField, forms.CustomFieldForm, 'Biểu mẫu tùy chỉnh', 'configure', ''),
    'categories': (FinanceCategory, forms.CategoryForm, 'Danh mục thu chi', 'finance', ''),
    'incidents': (Incident, forms.IncidentForm, 'Theo dõi sự cố', 'incident', 'area'),
    'people': (Membership, forms.MemberForm, 'Nhân sự & phân quyền', 'people', ''),
    'audit': (AuditLog, None, 'Lịch sử hoạt động', 'audit', ''),
}


def records(request, resource):
    if resource not in REGISTRY:
        raise Http404
    model, _, _, _, area_field = REGISTRY[resource]
    member = request.membership
    qs = scope(model.objects.all(), member, area_field)
    if resource == 'categories':
        require(member, 'finance')
    if resource == 'fields':
        require(member, 'configure')
    if resource == 'audit':
        require(member, 'audit')
    if resource == 'people' and member.role != 'owner':
        if member.role == 'employee':
            raise PermissionDenied('Bạn chưa có quyền quản lý nhân sự.')
        else:
            qs = qs.filter(Q(areas__in=area_ids(member)) | Q(user=request.user)).distinct()
    if resource == 'audit' and member.role != 'owner':
        # Personal audit avoids leaking unrelated areas or sensitive financial snapshots.
        qs = qs.filter(actor=request.user)
    if resource in {'batches', 'inventory', 'incidents'}:
        qs = qs.select_related('area')
    if resource == 'batches':
        qs = qs.select_related('species', 'breed')
    if resource == 'care':
        qs = qs.select_related('batch', 'batch__area')
    if resource == 'people':
        qs = qs.select_related('user')
    return qs


def operation_records(request):
    qs = scope(Operation.objects.all(), request.membership).select_related('batch', 'target_batch', 'item', 'created_by', 'category')
    if not can(request.membership, 'finance'):
        qs = qs.exclude(kind__in=['income', 'expense'])
    # Drafts belong to their author; production proposals are visible within assigned area.
    if request.membership.role != 'owner':
        allowed=area_ids(request.membership)
        qs=qs.filter(Q(target_batch__isnull=True)|Q(target_batch__area_id__in=allowed), Q(target_area__isnull=True)|Q(target_area_id__in=allowed), Q(item__isnull=True)|Q(item__area_id__in=allowed), Q(stock_source__isnull=True)|Q(stock_source__area_id__in=allowed))
    review_kinds=[kind for kind in Operation.Kind.values if approval_allowed(request.membership,Operation(kind=kind))]
    return qs.exclude(Q(status='draft') & ~Q(created_by=request.user) & ~Q(kind__in=review_kinds))


def filtered(request, qs, resource):
    start, end = period(request)
    if start and end and start > end:
        messages.error(request, 'Từ ngày phải trước hoặc bằng đến ngày.')
        return qs.none()
    query = request.GET.get('q', '').strip()
    search_fields = {
        'batches': ['code', 'name', 'species__name', 'area__name'], 
        'care': ['note', 'batch__name'], 'inventory': ['code', 'name'], 'operations': ['description', 'reference', 'counterparty', 'batch__name', 'batch__code'],
        'incidents': ['title', 'description'], 'people': ['display_name', 'user__username', 'user__first_name', 'job_title'],
        'areas': ['code', 'name'], 'species': ['name'], 'breeds': ['name'], 'fields': ['label', 'key'],
        'categories': ['name'], 'audit': ['action', 'object_type', 'object_id'],
    }
    if query:
        condition = Q()
        for field in search_fields.get(resource, []):
            condition |= Q(**{field + '__icontains': query})
        qs = qs.filter(condition)
    for param in ['area', 'species', 'breed', 'batch']:
        value = request.GET.get(param, '')
        if not value.isascii() or not value.isdigit() or len(value)>18:
            continue
        key = param
        if resource in {'care'} and param != 'batch':
            key = 'batch__' + param
        elif resource == 'operations' and param in {'species', 'breed'}:
            key = 'batch__' + param
        elif resource == 'batches' and param == 'batch':
            key = 'pk'
        if resource in {'batches', 'care', 'operations'} or (resource in {'inventory', 'incidents'} and param == 'area'):
            qs = qs.filter(**{key: value})
    if resource=='people':
        staff_status=request.GET.get('status','active')
        if staff_status in {'active','inactive'}: qs=qs.filter(active=staff_status=='active')
    if request.GET.get('status'):
        if resource in {'operations', 'incidents'}:
            if resource == 'incidents' and request.GET['status'] == 'unresolved':
                qs = qs.exclude(status='resolved')
            else:
                qs = qs.filter(status=request.GET['status'])
        elif resource == 'batches':
            from .batch_history import lifecycle, history_condition
            qs = lifecycle(qs)
            qs = qs.filter(history_condition()) if request.GET['status']=='closed' else qs.exclude(history_condition())
    date_field = 'date' if resource in {'operations', 'care'} else 'start_date' if resource == 'batches' else 'created_at'
    if resource=='batches':
        from .batch_history import history_requested, lifecycle
        if history_requested(request):
            qs=lifecycle(qs); date_field='history_date'
    if resource in {'operations', 'care', 'batches', 'incidents', 'audit'}:
        for param, lookup in [('from', 'gte'), ('to', 'lte')]:
            value = safe_date(request.GET.get(param, ''))
            if request.GET.get(param) and not value:
                messages.error(request, 'Ngày lọc không hợp lệ. Hãy chọn lại ngày.')
                return qs.none()
            if value:
                key = date_field + ('__date' if resource in {'care', 'incidents', 'audit'} else '')
                qs = qs.filter(**{key + '__' + lookup: value})
    if resource == 'operations':
        if request.GET.get('mine') == '1':
            qs = qs.filter(created_by=request.user)
        if request.GET.get('review') == '1':
            allowed = [kind for kind in Operation.Kind.values if approval_allowed(request.membership, Operation(kind=kind))]
            qs = qs.filter(kind__in=allowed)
        group = 'finance' if finance_group(request) else request.GET.get('group')
        if group == 'finance':
            qs = qs.filter(kind__in=['income', 'expense'])
        elif group == 'stock':
            qs = qs.filter(kind__startswith='stock_')
        elif group == 'livestock':
            qs = qs.filter(kind__in=['animal_in', 'animal_out', 'loss', 'transfer', 'close'])
    if resource == 'inventory' and request.GET.get('low') == '1':
        from django.db.models import F
        qs = qs.filter(active=True, min_quantity__gt=0, quantity__lt=F('min_quantity'))
    return qs


def filter_options(request, resource):
    values = []
    member = request.membership
    if resource in {'batches', 'care', 'operations', 'incidents', 'inventory', 'reports'}:
        values.append({'name': 'area', 'label': 'Khu vực', 'options': [{'value': a.pk, 'label': str(a)} for a in scope(Area.objects.all(), member, 'pk')]})
    if resource in {'batches', 'operations', 'reports', 'care'}:
        for name, model, label in [('species', Species, 'Loài'), ('breed', Breed, 'Giống')]:
            values.append({'name': name, 'label': label, 'options': [{'value': a.pk, 'label': str(a), 'species': getattr(a,'species_id','')} for a in model.objects.filter(farm=member.farm)]})
        batch_options=scope(Batch.objects.all(), member)
        if resource=='batches':
            from .batch_history import listing
            batch_options=listing(request,batch_options)
        values.append({'name': 'batch', 'label': 'Đàn / lứa', 'options': [{'value': a.pk, 'label': str(a), 'area': a.area_id, 'species': a.species_id} for a in batch_options]})
    if resource=='people':
        values.append({'name':'status','label':'Trạng thái','options':[{'value':'active','label':'Đang làm việc'},{'value':'inactive','label':'Đã ngừng hoạt động'}]})
    if resource == 'operations':
        values.append({'name': 'status', 'label': 'Trạng thái', 'options': [{'value': k, 'label': v} for k, v in Operation.Status.choices]})
    if resource == 'batches':
        values.append({'name': 'status', 'label': 'Trạng thái', 'options': [{'value': 'active', 'label': 'Đang nuôi'}, {'value': 'closed', 'label': 'Đã kết thúc'}]})
    if resource == 'incidents':
        choices = Incident._meta.get_field('status').choices
        options = [{'value': k, 'label': v} for k,v in choices]
        if resource == 'incidents':
            options.insert(0, {'value':'unresolved','label':'Chưa xử lý xong'})
        values.append({'name':'status','label':'Trạng thái','options':options})
    if resource in {'operations', 'care', 'batches', 'incidents', 'audit', 'reports'}:
        values.extend([{'name': 'from', 'label': 'Từ ngày', 'type': 'date'}, {'name': 'to', 'label': 'Đến ngày', 'type': 'date'}])
    for item in values:
        item['value'] = request.GET.get(item['name'], 'active' if resource=='people' and item['name']=='status' else '')
        if 'options' in item:
            item['options'].insert(0, {'value': 'all' if resource=='people' and item['name']=='status' else '', 'label': 'Tất cả'})
        for option in item.get('options', []):
            option['value'] = str(option['value'])
    return values


def table_data(resource, objects):
    headings = {
        'batches': ('Đàn / lứa nuôi', 'Loài · giống', 'Khu nuôi', 'Số lượng', 'Trạng thái'),
        'care': ('Thời gian', 'Đàn / lứa', 'Hoạt động', 'Ghi chú', 'Người ghi', 'Vật tư', 'Thực tế dùng'),
        'inventory': ('Vật tư', 'Khu vực', 'Nhóm', 'Tồn kho', 'Tồn tối thiểu', 'Trạng thái'),
        'operations': ('Phiếu', 'Ngày', 'Đối tượng', 'Số lượng / giá trị', 'Người tạo', 'Trạng thái'),
        'incidents': ('Sự cố', 'Khu vực', 'Mức độ', 'Thời gian', 'Trạng thái'),
        'people': ('Nhân viên', 'Vai trò', 'Vị trí', 'Khu vực', 'Trạng thái'),
        'areas': ('Tên chuồng / ao / khu', 'Loại', 'Trạng thái'),
        'species': ('Tên loài', 'Nhóm', 'Đơn vị', 'Trạng thái'),
        'breeds': ('Tên giống', 'Loài', 'Trạng thái'),
        'fields': ('Trường thông tin', 'Áp dụng', 'Loài', 'Kiểu', 'Bắt buộc', 'Hiển thị'),
        'categories': ('Danh mục', 'Loại', 'Trạng thái'),
        'audit': ('Thời gian', 'Người thực hiện', 'Hành động', 'Loại bản ghi', 'Bản ghi'),
    }
    output = []
    for obj in objects:
        url = f'/{resource}/{obj.pk}/'
        active = lambda value: cell('Đang sử dụng' if value else 'Ngừng sử dụng', True, 'active' if value else 'closed')
        if resource == 'batches':
            from .batch_history import is_history
            ended=is_history(obj)
            values = [str(obj), f'{obj.species} · {obj.breed or "—"}', str(obj.area), number(obj.current_quantity) + ' ' + obj.species.unit, cell('Đã kết thúc' if ended else 'Đang nuôi', True, 'closed' if ended else 'active')]
        elif resource == 'care':
            values = [timezone.localtime(obj.date).strftime('%d/%m/%Y %H:%M'), str(obj.batch), obj.get_kind_display(), obj.note[:110], str(obj.created_by.get_full_name() or obj.created_by), str(obj.stock_issue.item) if obj.stock_issue_id else '—', number(obj.quantity) + (' '+obj.stock_issue.item.unit if obj.stock_issue_id and obj.stock_issue.item_id else '')]
        elif resource == 'inventory':
            values = [str(obj), str(obj.area), obj.get_category_display(), number(obj.quantity) + ' ' + obj.unit, number(obj.min_quantity), active(obj.active)]
        elif resource == 'operations':
            url = operation_url(obj.kind, obj.pk)
            values = [str(obj) + (' · Điều chỉnh' if obj.correction_of_id else ''), obj.date.strftime('%d/%m/%Y'), str(obj.batch or obj.item or obj.category or obj.area), number(obj.amount) + ' ₫' if obj.kind in {'income', 'expense'} else (number(obj.billing_quantity)+' '+obj.unit+' · '+number(obj.quantity)+' con'+(' (ước tính)' if obj.estimated else '')) if obj.kind=='animal_out' and obj.billing_quantity is not None and obj.unit!='con' else number(obj.quantity) + (' '+obj.item.unit if obj.item_id else ' con') + (' (ước tính)' if obj.estimated else ''), str(obj.created_by), cell(obj.get_status_display(), True, obj.status)]
        elif resource == 'incidents':
            values = [obj.title, str(obj.area), cell(obj.get_severity_display(), True, obj.severity), timezone.localtime(obj.created_at).strftime('%d/%m/%Y %H:%M'), cell(obj.get_status_display(), True, obj.status)]
        elif resource == 'people':
            values = [str(obj), obj.get_role_display(), obj.job_title, ', '.join(a.name for a in obj.areas.all()) if obj.role != 'owner' else 'Toàn trang trại', active(obj.active)]
        elif resource == 'areas':
            values = [obj.name, {'barn':'Chuồng nuôi','pond':'Ao nuôi','pasture':'Khu chăn thả','production':'Khu sản xuất','other':'Khác'}.get(obj.kind,obj.kind), active(obj.active)]
        elif resource == 'species':
            values = [obj.name, obj.get_category_display(), obj.unit, active(obj.active)]
        elif resource == 'breeds':
            values = [obj.name, str(obj.species), active(obj.active)]
        elif resource == 'fields':
            values = [obj.label, obj.get_target_display(), str(obj.species or 'Dùng chung'), obj.get_data_type_display(), 'Có' if obj.required else 'Không', 'Hiển thị' if obj.active else 'Đã ẩn']
        elif resource == 'categories':
            values = [obj.name, obj.get_kind_display(), active(obj.active)]
        else:
            actions = {'operation.submit': 'Gửi xác nhận', 'operation.draft': 'Lưu bản nháp', 'operation.approve': 'Xác nhận phiếu',
                'operation.reject': 'Từ chối phiếu', 'operation.needs_info': 'Yêu cầu bổ sung', 'operation.cancel': 'Hủy phiếu',
                'care.create': 'Ghi chăm sóc', 'care.update': 'Sửa nhật ký chăm sóc','care.auto_create':'Tự ghi nhật ký','operation.auto_finance':'Tự ghi thu chi','operation.correct':'Điều chỉnh phiếu'}
            object_names = {'operation': 'Nhập / Xuất đàn', 'batch': 'Đàn / lứa', 'animal': 'Cá thể', 'carelog': 'Nhật ký chăm sóc',
                'membership': 'Thành viên', 'area': 'Chuồng / ao', 'farm': 'Trang trại', 'customfield': 'Trường tùy chỉnh', 'inventoryitem':'Vật tư','financecategory':'Danh mục thu chi','species':'Loài','breed':'Giống','incident':'Sự cố','attendance':'Chấm công','payroll':'Bảng lương','caretask':'Công việc chăm sóc','farmlayout':'Sơ đồ','layoutpin':'Ghim sơ đồ'}
            values = [timezone.localtime(obj.created_at).strftime('%d/%m/%Y %H:%M'), str(obj.actor or 'Hệ thống'),
                actions.get(obj.action, obj.action if not obj.action.isascii() else 'Cập nhật hệ thống'), object_names.get(obj.object_type.lower(), 'Bản ghi hệ thống'), 'Xem chi tiết']
        output.append(row(url, *values))
    return columns(*headings[resource]), output


@active_farm
def listing(request, resource):
    qs = operation_records(request) if resource == 'operations' else records(request, resource)
    qs = filtered(request, qs, resource)
    page = Paginator(qs.order_by('-pk'), 20).get_page(request.GET.get('page'))
    heads, rows = table_data(resource, page.object_list)
    title = 'Nhập / Xuất đàn' if resource == 'operations' else REGISTRY[resource][2]
    action = 'submit' if resource == 'operations' else REGISTRY[resource][3]
    create_url = ('/operations/new/' if resource == 'operations' else f'/{resource}/new/') if can(request.membership, action) and resource != 'audit' else ''
    params = request.GET.copy()
    params.pop('page', None)
    export_url = f'/export/{resource}/?{params.urlencode()}' if can(request.membership, 'export') else ''
    tabs = []
    if resource == 'operations':
        tabs = [{'label': label, 'url': '/operations/' + suffix, 'active': request.GET.get('group', '') == group}
            for label, suffix, group in [('Tất cả', '', ''), ('Vật nuôi', '?group=livestock', 'livestock'), ('Kho vật tư', '?group=stock', 'stock'), ('Thu chi', '?group=finance', 'finance')]]
    return render(request, 'farm/list.html', {'title': title, 'page_title': title, 'columns': heads, 'rows': rows,
        'page_obj': page, 'search': request.GET.get('q', ''), 'filters': filter_options(request, resource),
        'create_url': create_url, 'create_label': 'Tạo phiếu' if resource == 'operations' else 'Thêm mới',
        'export_url': export_url, 'tabs': tabs, 'querystring': params.urlencode(), 'summary': f'{page.paginator.count} bản ghi trong phạm vi của bạn.'})


@active_farm
@inline_transaction
def edit_record(request, resource, pk=None):
    if resource not in REGISTRY or not REGISTRY[resource][1]:
        raise Http404
    model, form_class, title, permission, _ = REGISTRY[resource]
    require(request.membership, permission)
    if not pk and request.method == 'GET':
        missing = ui.prerequisite_response(request, resource)
        if missing is not None:
            return missing
    initial_names = {'batch', 'species', 'area'} | ({'stock_issue'} if resource=='care' else set())
    initial = ui.prefill(request, initial_names, kind=None) if request.method == 'GET' and not pk else {}
    if resource=='incidents' and initial.get('batch') and not initial.get('area'):
        initial['area']=records(request,'batches').get(pk=initial['batch']).area_id
    if resource=='care' and request.GET.get('kind') in dict(CareLog._meta.get_field('kind').choices):
        initial['kind']=request.GET['kind']
    if not pk and request.method == 'GET' and (resource == 'care' or (resource == 'batches' and request.GET.get('choose') == '1')):
        key = 'species' if resource == 'batches' else 'batch'
        if not initial.get(key):
            choices = Species.objects.filter(farm=request.membership.farm, active=True) if key == 'species' else records(request, 'batches').filter(closed=False)
            links = [{'label': str(choice), 'description': 'Mở biểu mẫu phù hợp với mô hình nuôi này.',
                'url': with_return(f'/{resource}/new/?{key}={choice.pk}', return_url(request, f'/{resource}/')), 'icon': 'livestock'} for choice in choices]
            return render(request, 'farm/chooser.html', {'title': 'Chọn loài vật nuôi' if key == 'species' else 'Chọn đàn / lứa nuôi',
                'page_title': title, 'setting_links': links, 'cancel_url': return_url(request, f'/{resource}/'),
                'empty_text': 'Chưa có đối tượng phù hợp. Hãy tạo loài hoặc đàn/lứa trước.'})
    obj = get_object_or_404(records(request, resource), pk=pk) if pk else model(farm=request.membership.farm)
    if resource in {'care', 'incidents'}:
        if pk and request.membership.role == 'employee' and obj.created_by_id != request.user.pk:
            raise PermissionDenied
        if not pk:
            obj.created_by = request.user
    if resource=='care' and request.GET.get('task','').isdigit():
        from .tasks import visible_tasks
        task=get_object_or_404(visible_tasks(request.membership).filter(completed_at__isnull=True),pk=request.GET['task'])
        initial.update(task=task.pk,batch=task.batch_id)
    form = form_class(request.POST or None, request.FILES or None, instance=obj, membership=request.membership, initial=initial)
    if request.GET.get('modal') == '1' and request.GET.get('area') and 'batch' in form.fields:
        area_key=request.GET['area']
        if not area_key.isdigit(): raise Http404
        selected_area=get_object_or_404(scope(Area.objects.all(),request.membership,'pk'),pk=area_key)
        form.fields['batch'].queryset=form.fields['batch'].queryset.filter(area=selected_area)
    if request.method == 'POST' and getattr(request,'inline_error',None):
        form.is_valid(); form_error(form, request.inline_error)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                previous = json.loads(json.dumps(model_to_dict(model.objects.get(pk=pk), exclude=['image']), default=str)) if pk else {}
                obj = form.save(commit=False)
                if resource=='inventory' and not pk and form.cleaned_data.get('purchase_quantity') and form.cleaned_data.get('purchase_token'):
                    Farm.objects.select_for_update().get(pk=request.membership.farm_id)
                    old=Operation.objects.filter(idempotency_key=form.cleaned_data['purchase_token']).first()
                    if old:
                        if old.farm_id!=request.membership.farm_id or old.created_by_id!=request.user.pk or old.kind!='stock_in' or not old.item_id: raise PermissionDenied('Phiên lưu không hợp lệ.')
                        if (old.item.name,old.area_id,old.quantity,old.unit_price,old.receipt_total,old.auto_finance)!=(obj.name,obj.area_id,form.cleaned_data['purchase_quantity'],form.cleaned_data['purchase_price'],form.cleaned_data.get('purchase_total'),form.cleaned_data.get('purchase_finance',False)): raise ValidationError('Phiên lưu đã dùng cho nội dung khác; tải lại biểu mẫu.')
                        return redirect(f'/inventory/{old.item_id}/')
                if resource == 'people':
                    # Serialize membership changes, including last-owner protection.
                    Farm.objects.select_for_update().get(pk=request.membership.farm_id)
                    if pk and Membership.objects.get(pk=pk).role == 'owner' and (obj.role != 'owner' or not obj.active):
                        if not Membership.objects.filter(farm=obj.farm, role='owner', active=True).exclude(pk=pk).exists():
                            raise ValidationError('Phải giữ ít nhất một chủ sở hữu đang hoạt động.')
                    if not obj.user_id and form.cleaned_data.get('username'):
                        user = get_user_model().objects.filter(username=form.cleaned_data['username']).first()
                        if not user:
                            user = get_user_model().objects.create_user(username=form.cleaned_data['username'], password=form.cleaned_data['password'],
                                email=form.cleaned_data['email'], first_name=form.cleaned_data['full_name'])
                            AccountSecurityState.objects.create(user=user,must_change_password=True)
                        obj.user = user
                    obj.display_name = form.cleaned_data['full_name']
                    obj.contact_email = form.cleaned_data['email']
                    obj.grants = form.cleaned_data['grants']
                    obj.assigned_at = timezone.now()
                if resource == 'care':
                    if not pk and form.cleaned_data.get('item') and not obj.stock_issue_id:
                        item=form.cleaned_data['item']
                        op=Operation(farm=obj.farm,area=obj.batch.area,batch=obj.batch,item=item,
                            date=timezone.localtime(obj.date).date(),kind='stock_out',care_kind=obj.kind,
                            quantity=obj.quantity,description=obj.note,care_data=obj.custom_data,care_at=obj.date,task=obj.task,created_by=request.user)
                        if form.cleaned_data.get('usage_token'): op.idempotency_key=form.cleaned_data['usage_token']
                        op=submit_operation(op,request.user,submit=not approval_allowed(request.membership,op))
                        if approval_allowed(request.membership,op): op=review_operation(op,request.user,'approve')
                        messages.success(request,'Đã ghi sử dụng vật tư và nhật ký.' if op.status=='approved' else 'Đã gửi duyệt sử dụng vật tư; nhật ký sẽ tự tạo khi duyệt.')
                        return redirect(return_url(request, f'/operations/{op.pk}/'))
                    save_care(obj, request.user)
                else:
                    if hasattr(obj, 'custom_data'):
                        target = {'batches': 'batch', 'areas': 'area'}.get(resource)
                        if target:
                            species = obj.species if resource == 'batches' else None
                            previous_data = model.objects.get(pk=pk).custom_data if pk else {}
                            obj.custom_data = validate_custom_data(obj.farm, target, obj.custom_data, species, previous_data)
                    obj.full_clean()
                    obj.save()
                form.save_m2m()
                if resource == 'inventory' and not pk and form.cleaned_data.get('purchase_quantity'):
                    op=Operation(farm=obj.farm,area=obj.area,item=obj,kind='stock_in',quantity=form.cleaned_data['purchase_quantity'],unit_price=form.cleaned_data['purchase_price'],receipt_total=form.cleaned_data.get('purchase_total'),auto_finance=form.cleaned_data.get('purchase_finance',False),description='Nhập ban đầu: '+obj.name,created_by=request.user)
                    if form.cleaned_data.get('purchase_token'): op.idempotency_key=form.cleaned_data['purchase_token']
                    op=submit_operation(op,request.user)
                    if approval_allowed(request.membership,op): review_operation(op,request.user,'approve')
                    else: messages.info(request,'Phiếu nhập ban đầu đã gửi duyệt; tồn kho cập nhật khi được duyệt.')
                record_audit(request.membership, 'Cập nhật' if pk else 'Tạo mới', obj, previous)
                if resource == 'species' and not pk:
                    add_default_fields(obj)
            messages.success(request, 'Đã lưu thông tin.')
            if getattr(obj, 'batch_id', None):
                request.session[f'recent_batch_{request.membership.farm_id}'] = obj.batch_id
            elif resource == 'batches':
                request.session[f'recent_batch_{request.membership.farm_id}'] = obj.pk
            if pk:
                target=detail_back(request,f'/{resource}/',('/livestock/',f'/livestock/areas/{obj.area_id}/') if resource=='batches' else ())
                return redirect(with_return(f'/{resource}/{obj.pk}/',target))
            if request.POST.get('return_to') or request.GET.get('return_to'):
                return redirect(return_url(request, f'/{resource}/{obj.pk}/'))
            return redirect(f'/{resource}/{obj.pk}/')
        except (ValidationError, IntegrityError) as exc:
            form_error(form, exc if isinstance(exc, ValidationError) else ValidationError('Mã hoặc tên đã tồn tại. Hãy kiểm tra lại.'))
    return show_form(request, form, ('Cập nhật · ' if pk else 'Thêm · ') + title, f'/{resource}/',
        'Chọn loài hoặc gõ tên mới, sau đó chọn hoặc nhập giống. Các thông tin mới được lưu cùng biểu mẫu khi hợp lệ.' if resource=='batches' else 'Nhập tên chuồng, ao hoặc bãi thả.' if resource=='areas' else 'Chọn vật tư và nhập lượng đã sử dụng; hệ thống tự lấy tồn kho. Người có quyền duyệt kho lưu ngay, người còn lại gửi duyệt.' if resource=='care' else 'Chọn đối tượng phù hợp; các trường thông tin theo mô hình nuôi được hiển thị tự động. Giá trị lịch sử được giữ khi ẩn trường.')


def add_default_fields(species):
    suggestions = {
        'poultry': [('purpose', 'Mục đích nuôi', 'choice', '', ['Lấy thịt', 'Lấy trứng', 'Sinh sản']), ('housing', 'Kiểu chuồng', 'text', '', [])],
        'livestock': [('purpose', 'Mục đích nuôi', 'choice', '', ['Lấy thịt', 'Sinh sản', 'Lấy sữa']), ('origin', 'Nguồn giống', 'text', '', [])],
        'aquatic': [('method', 'Phương pháp xác định số lượng', 'choice', '', ['Kiểm đếm', 'Ước tính']), ('water_area', 'Diện tích mặt nước', 'number', 'm²', [])],
        'other': [('purpose', 'Mục đích nuôi', 'text', '', [])],
    }
    for key, label, data_type, unit, options in suggestions[species.category]:
        CustomField.objects.get_or_create(farm=species.farm, target='batch', key=f'{species.pk}_{key}',
            defaults={'species': species, 'label': label, 'data_type': data_type, 'unit': unit, 'options': options})


def deletable(member,resource,obj):
    if resource=='people': return member.role=='owner' and obj.role!='owner' and obj.active
    if not can(member,'delete_records'): return False
    if resource=='operations': return approval_allowed(member,obj) and not obj.correction_of_id and not hasattr(obj,'payroll_payment') and not obj.stock_source_id and obj.status!='cancelled' and not obj.corrections.filter(status='approved').exists()
    if resource not in {'areas','batches','inventory','care','incidents','fields','species','breeds','categories'}: return False
    return can(member,REGISTRY[resource][3])


@active_farm
def detail(request, resource, pk):
    obj = get_object_or_404(records(request, resource), pk=pk)
    _, _, title, permission, _ = REGISTRY[resource]
    facts = []
    excluded = {'id', 'farm', 'custom_data', 'image', 'grants', 'code', 'key', 'object_id', 'mode', 'stock_issue', 'care_at','archived'}
    for field in obj._meta.fields:
        if field.name in excluded or field.name.endswith('_by') or (resource=='areas' and field.name=='parent'):
            continue
        if resource == 'inventory' and field.name == 'average_cost' and not can(request.membership, 'finance'):
            continue
        if resource == 'audit' and field.name in {'before', 'after'}:
            continue
        value = getattr(obj, 'get_' + field.name + '_display', lambda: getattr(obj, field.name))()
        if resource=='batches' and field.name=='closed':
            from .batch_history import is_history
            value=is_history(obj)
        if resource=='areas' and field.name=='kind':
            value={'barn':'Chuồng nuôi','pond':'Ao nuôi','pasture':'Bãi thả','production':'Khu sản xuất','other':'Khác'}.get(value,'Khu vực')
        labels = {'user': 'Tài khoản', 'assigned_at': 'Ngày phân công', 'created_at': 'Ngày tạo', 'updated_at': 'Cập nhật lúc',
            'actor': 'Người thực hiện', 'action': 'Thao tác', 'object_type': 'Loại bản ghi', 'object_id': 'Mã bản ghi',
            'before': 'Dữ liệu trước', 'after': 'Dữ liệu sau', 'kind':'Loại hình','batch':'Đàn / lứa','task':'Công việc','quantity':'Số lượng','severity':'Mức độ','unit':'Đơn vị','stock_issue':'Giao dịch vật tư','stock_source':'Giao dịch nguồn','closed':'Đã kết thúc','area':'Chuồng / ao / khu','species':'Loài','breed':'Giống','date':'Thời gian','custom_data':'Thông tin bổ sung','display_name':'Họ và tên','contact_email':'Email liên hệ'}
        facts.append({'label': labels.get(field.name, str(field.verbose_name)), 'value': display_value(value)})
    for key, value in getattr(obj, 'custom_data', {}).items():
        definition = CustomField.objects.filter(farm=request.membership.farm, key=key).first()
        facts.append({'label': definition.label if definition else key, 'value': value})
    if resource=='care':
        facts.append({'label':'Người ghi','value':obj.created_by.get_full_name() or obj.created_by})
        if obj.stock_issue_id: facts.append({'label':'Vật tư','value':obj.stock_issue.item})
    actions, sections = [], []
    if resource == 'people' and request.membership.role == 'owner' and obj.active and obj.user_id:
        actions.append({'label':'Định danh & khôi phục','url':f'/people/{pk}/access/'})
    if can(request.membership, permission) and REGISTRY[resource][1]:
        if resource not in {'care', 'incidents'} or request.membership.role != 'employee' or obj.created_by_id == request.user.pk:
            actions.append({'label': 'Cập nhật thông tin', 'url': f'/{resource}/{pk}/edit/'})
    ended=False
    if resource == 'batches':
        from .batch_history import is_history, lifecycle
        ended=is_history(obj)
        if ended:
            item=lifecycle(Batch.objects.filter(pk=obj.pk)).get()
            facts.append({'label':'Trạng thái vòng đời','value':'Đã kết thúc'})
            facts.append({'label':'Ngày xuất bán cuối / kết thúc','value':display_value(item.last_sale or item.last_close)})
        if not ended:
            if can(request.membership,'care'): actions.append({'label':'Ghi chăm sóc','url':f'/care/new/?batch={pk}'})
            if can(request.membership,'submit'): actions.extend([{'label':'Báo hao hụt','url':f'/operations/new/loss/?batch={pk}'},{'label':'Nhập / xuất / chuyển','url':f'/operations/new/?batch={pk}'}])
        ops=operation_records(request).filter(Q(batch=obj) | Q(target_batch=obj))
        care=records(request,'care').filter(batch=obj)
        for kind, label, qs in [('operations','Lịch sử nhập / xuất, chuyển chuồng, hao hụt và vật tư',ops.exclude(kind__in=['income','expense']).order_by('-date','-pk')), ('care','Nhật ký chăm sóc và vật tư tiêu hao',care.order_by('-date')), ('incidents','Lịch sử báo ốm / sự cố',records(request,'incidents').filter(batch=obj))]:
            heads, rows = table_data(kind, qs)
            sections.append({'title':label,'columns':heads,'rows':rows})
        from .tasks import visible_tasks
        tasks=visible_tasks(request.membership).filter(batch=obj).prefetch_related('assignees')
        sections.append({'title':'Công việc chăm sóc','columns':columns('Ngày','Công việc','Người thực hiện','Trạng thái'), 'rows':[row(f'/care/tasks/{t.pk}/',display_value(t.date),t.title,', '.join(str(m) for m in t.assignees.all()),'Đã hoàn thành' if t.completed_at else 'Chưa hoàn thành') for t in tasks]})
        if can(request.membership,'finance'):
            finance=ops.filter(batch=obj,kind__in=['income','expense'])
            approved=finance.filter(status='approved')
            income=sum((Decimal(o.effects.get('finance','0')) for o in approved if o.kind=='income'),Decimal(0))
            cash_cost=-sum((Decimal(o.effects.get('finance','0')) for o in approved if o.kind=='expense'),Decimal(0))
            direct=-sum((Decimal(o.effects.get('finance','0')) for o in approved if o.kind=='expense' and o.production_cost),Decimal(0))
            consumption=sum((log.quantity*log.stock_issue.unit_price for log in care.filter(stock_issue__status='approved').exclude(stock_issue__corrections__status='approved').select_related('stock_issue')),Decimal(0))
            facts.extend([{'label':label,'value':number(value)+' đ'} for label,value in [('Tiền thu đã duyệt',income),('Tiền chi đã duyệt',cash_cost),('Chi phí sản xuất trực tiếp đã ghi nhận',direct+consumption),('Trong đó: vật tư thực tế dùng',consumption)]])
            heads,rows=table_data('operations',finance.order_by('-date','-pk'));sections.append({'title':'Thu chi theo đàn / lứa','columns':heads,'rows':rows})
    if resource == 'inventory':
        if can(request.membership,'submit') and obj.active: actions += [{'label': 'Nhập kho', 'url': f'/operations/new/stock_in/?item={pk}'}, {'label': 'Xuất kho', 'url': f'/operations/new/stock_out/?item={pk}'}, {'label': 'Kiểm kê', 'url': f'/operations/new/stock_count/?item={pk}'}]
        heads, rows = table_data('operations', operation_records(request).filter(item=obj)[:50])
        sections.append({'title': 'Lịch sử kho', 'columns': heads, 'rows': rows})
    fallback='/batches/?tab=history' if resource=='batches' and ended else f'/{resource}/'
    parent=detail_back(request,fallback,('/livestock/',f'/livestock/areas/{obj.area_id}/') if resource=='batches' and not ended else ())
    if resource=='batches' and ended and not ('tab=history' in parent or 'status=closed' in parent): parent=fallback
    for action in actions:
        action['url'] = with_return(action['url'], parent if action['url'].endswith('/edit/') else request.get_full_path())
    from .quick_ui import quick_actions
    quick = quick_actions(request, batch=obj) if resource == 'batches' and not ended else []
    return render(request, 'farm/detail.html', {'quick_actions':quick,'title': str(obj) if resource not in {'care', 'audit'} else title,
        'page_title': title, 'subtitle': title, 'facts': facts, 'actions': actions, 'sections': sections,
        'delete_url':f'/{resource}/{pk}/delete/' if deletable(request.membership,resource,obj) else '', 'delete_label':'Xóa nhân sự' if resource=='people' else 'Xóa bản ghi',
        'cancel_url':parent,
        'image_url': f'/incidents/{pk}/image/' if resource == 'incidents' and obj.image else ''})


@active_farm
@inline_transaction
def operation_new(request, kind=None, pk=None):
    require(request.membership, 'submit')
    if request.path.startswith('/finance/'):
        require(request.membership, 'finance')
        if kind is not None and operation_group(kind) != 'finance':
            raise Http404
    if kind is None and pk is None:
        from .screens import picker
        return picker(request)
    if kind == 'animal_in' and request.GET.get('choose') == '1' and request.method == 'GET':
        links = [{'label': 'Nhập bổ sung đàn hiện có', 'description': 'Tạo phiếu nhập và chờ người có quyền xác nhận.',
            'url': with_return('/operations/new/animal_in/', return_url(request, '/operations/new/')), 'icon': 'plus'}]
        if can(request.membership, 'livestock_write'):
            links.insert(0, {'label':'Tạo lứa mới rồi nhập đàn','description':'Tạo lứa với số lượng ban đầu bằng 0, sau đó ghi phiếu nhập.',
                'url':with_return('/batches/new/','/operations/new/animal_in/'),'icon':'livestock'})
        return render(request,'farm/chooser.html',{'page_title':'Nhập lứa mới hoặc bổ sung đàn','setting_links':links,'cancel_url':return_url(request,'/operations/new/')})
    obj = get_object_or_404(operation_records(request), pk=pk) if pk else Operation(farm=request.membership.farm, created_by=request.user, kind=kind)
    if pk:
        if obj.created_by_id != request.user.pk or obj.status not in {'draft', 'needs_info'}:
            raise PermissionDenied('Chỉ tác giả được sửa bản nháp hoặc phiếu cần bổ sung.')
        kind = obj.kind
    if kind not in Operation.Kind.values or (request.path.startswith('/finance/') and operation_group(kind) != 'finance'):
        raise Http404
    request.operation_kind = kind
    if kind in {'income', 'expense'}:
        require(request.membership, 'finance')
    if not pk and request.method == 'GET':
        missing = ui.prerequisite_response(request, 'operations', kind)
        if missing is not None:
            return missing
    initial = ui.prefill(request, {'batch', 'item', 'area'}, instance=obj, kind=kind) if request.method == 'GET' and not pk else {}
    if kind=='expense' and request.GET.get('labor')=='1':
        cat=FinanceCategory.objects.filter(farm=request.membership.farm,kind='expense',name='Nhân công',active=True).first()
        if cat: initial['category']=cat.pk
    if kind == 'stock_out' and request.GET.get('care') == '1':
        initial['care_kind'] = request.GET.get('care_kind') if request.GET.get('care_kind') in ('feeding','medicine') else 'feeding'
    if request.GET.get('task','').isdigit():
        from .tasks import visible_tasks
        task=get_object_or_404(visible_tasks(request.membership).filter(completed_at__isnull=True),pk=request.GET['task'])
        initial['task']=task.pk; initial['batch']=task.batch_id
    form = forms.OperationForm(request.POST or None, instance=obj, membership=request.membership, kind=kind, initial=initial)
    if request.GET.get('modal') == '1' and request.GET.get('area') and 'batch' in form.fields:
        selected_area = get_object_or_404(scope(Area.objects.all(),request.membership,'pk'),pk=request.GET.get('area')) if request.GET['area'].isdigit() else None
        if selected_area is None: raise Http404
        form.fields['batch'].queryset = form.fields['batch'].queryset.filter(area=selected_area)
    if request.method == 'POST' and getattr(request,'inline_error',None):
        form.is_valid(); form_error(form, request.inline_error)
    if request.method == 'POST' and form.is_valid():
        try:
            obj = form.save(commit=False)
            obj.idempotency_key = form.cleaned_data['token']
            with transaction.atomic():
                action = request.POST.get('action') or ('approve_now' if approval_allowed(request.membership,obj) else 'submit')
                saved = submit_operation(obj, request.user, submit=action not in {'draft','approve_now'})
                obj = saved or obj
                if action == 'approve_now':
                    if not approval_allowed(request.membership,obj):
                        raise PermissionDenied('Bạn không có quyền duyệt phiếu này.')
                    obj = review_operation(obj,request.user,'approve')
            if obj.batch_id:
                request.session[f'recent_batch_{request.membership.farm_id}'] = obj.batch_id
            messages.success(request, 'Đã lưu và cập nhật số liệu.' if obj.status == 'approved' else 'Đã lưu phiếu. Số liệu chính thức chỉ thay đổi khi phiếu được duyệt.')
            if request.GET.get('modal') == '1':
                return redirect(return_url(request, operation_url(kind,obj.pk)))
            return redirect(with_return(operation_url(kind, obj.pk), return_url(request, operation_list_url(kind))))
        except (ValidationError, IntegrityError) as exc:
            form_error(form, exc if isinstance(exc,ValidationError) else ValidationError('Dữ liệu vừa thay đổi. Hãy kiểm tra và thử lại.'))
    return show_form(request, form, 'Ghi nhận ' + Operation.Kind(kind).label.lower(), operation_list_url(kind),
        'Kiểm tra ngày, đối tượng và lượng thực tế trước khi lưu. Số tồn kho và số lượng đàn do hệ thống tính tự động.',
        ([{'value':'approve_now','label':'Lưu và duyệt ngay'}] if approval_allowed(request.membership,obj) else [{'value': 'submit', 'label': 'Gửi duyệt'}]) + [{'value': 'draft', 'label': 'Lưu bản nháp'}])


def approval_allowed(member, obj):
    if obj.kind in {'income', 'expense'}:
        return can(member, 'finance')
    if obj.kind == 'close':
        return can(member, 'close_batch')
    if obj.kind == 'stock_count':
        return can(member, 'stock_adjust')
    return can(member, 'approve_stock' if obj.kind.startswith('stock_') else 'approve_livestock')


@active_farm
def operation_detail(request, pk):
    if request.path.startswith('/finance/'):
        require(request.membership, 'finance')
    obj = get_object_or_404(operation_records(request), pk=pk)
    request.operation_kind = obj.kind
    if obj.kind in {'income','expense'}: require(request.membership,'finance')
    if request.path.startswith('/finance/'):
        require(request.membership, 'finance')
        if operation_group(obj.kind) != 'finance':
            raise Http404
    if request.method == 'POST':
        try:
            action = request.POST.get('action', '')
            if action == 'correct':
                if hasattr(obj,'payroll_payment'): raise ValidationError('Khoản chi lương đã khóa cùng bảng lương; không đảo độc lập.')
                if obj.status != 'approved' or obj.correction_of_id:
                    raise ValidationError('Chỉ tạo điều chỉnh từ phiếu đã xác nhận.')
                note = request.POST.get('note', '').strip()
                if not note:
                    raise ValidationError('Hãy nêu lý do điều chỉnh.')
                data = {field.name: getattr(obj, field.name) for field in obj._meta.fields if field.name not in
                    {'id', 'status', 'created_by', 'approved_by', 'created_at', 'updated_at', 'approved_at', 'idempotency_key', 'effects', 'review_note', 'correction_of'}}
                data.update(description=note, correction_of=obj, created_by=request.user, date=timezone.localdate())
                correction = Operation(**data)
                submit_operation(correction, request.user)
                messages.success(request, 'Đã tạo yêu cầu đảo giao dịch. Cần xác nhận trước khi có hiệu lực.')
                return redirect(operation_url(correction.kind, correction.pk))
            review_operation(obj, request.user, action, request.POST.get('note', ''))
            messages.success(request, 'Đã cập nhật trạng thái phiếu.')
            return redirect(with_return(operation_url(obj.kind, pk), return_url(request, operation_list_url(obj.kind))))
        except (ValidationError, IntegrityError) as exc:
            messages.error(request, ' '.join(exc.messages) if isinstance(exc,ValidationError) else 'Dữ liệu vừa thay đổi. Vui lòng thử lại.')
    obj.refresh_from_db()
    actions, review = [], []
    if obj.kind=='stock_out' and obj.batch_id and obj.status=='approved' and not obj.correction_of_id and can(request.membership,'care'):
        actions.append({'label':'Ghi nhật ký từ vật tư đã xuất','url':with_return(f'/care/new/?batch={obj.batch_id}&stock_issue={obj.pk}&kind=feeding',request.get_full_path())})
    if obj.created_by_id == request.user.pk and obj.status in {'draft', 'needs_info'}:
        actions.append({'label': 'Bổ sung thông tin', 'url': with_return(operation_url(obj.kind, pk, edit=True), return_url(request, operation_list_url(obj.kind)))})
        review.extend([{'value': 'submit', 'label': 'Gửi xác nhận'}, {'value': 'cancel', 'label': 'Hủy phiếu', 'tone': 'danger'}])
    if obj.status in {'draft','pending','needs_info'} and approval_allowed(request.membership, obj):
        review.insert(0,{'value':'approve','label':'Duyệt ngay'})
        review = [a for a in review if a['value']!='submit']
        if obj.status=='pending': review.extend([{'value': 'needs_info', 'label': 'Yêu cầu bổ sung'}, {'value': 'reject', 'label': 'Từ chối', 'tone': 'danger'}])
    if can(request.membership,'submit') and obj.status == 'approved' and not hasattr(obj,'payroll_payment') and not obj.correction_of_id and not obj.corrections.filter(status__in=['pending', 'approved']).exists():
        review.append({'value': 'correct', 'label': 'Yêu cầu điều chỉnh / đảo', 'tone': 'danger'})
    facts = [{'label': 'Trạng thái', 'value': obj.get_status_display()}, {'label': 'Ngày phát sinh', 'value': display_value(obj.date)},
        {'label': 'Khu vực', 'value': obj.area}, {'label': 'Đối tượng', 'value': obj.batch or obj.item or obj.category or '—'},
        {'label': 'Số lượng', 'value': number(obj.quantity) + (' con' if obj.kind in {'animal_out','animal_in','loss','transfer'} else ' '+(obj.unit or (obj.item.unit if obj.item_id else ''))) + (' (ước tính)' if obj.estimated else '')}, {'label': 'Ghi chú', 'value': obj.description},
        {'label': 'Đối tác / nguồn', 'value': obj.counterparty or '—'}, {'label': 'Người tạo', 'value': obj.created_by},
        {'label': 'Người xác nhận', 'value': obj.approved_by or 'Chưa xác nhận'}, {'label': 'Ý kiến kiểm tra', 'value': obj.review_note or '—'}]
    if can(request.membership, 'finance'):
        facts += [{'label': 'Số tiền', 'value': number(obj.amount) + ' ₫'}, {'label': 'Đơn giá', 'value': number(obj.unit_price) + ' ₫'}]
    if obj.kind=='animal_out':
        facts.append({'label':'Phương thức tính tiền','value':obj.get_sale_method_display()})
    if obj.billing_quantity is not None:
        facts.append({'label':'Lượng tính tiền','value':number(obj.billing_quantity)+' '+obj.unit})
    if obj.target_area_id: facts.append({'label':'Nơi đến','value':obj.target_area})
    if obj.target_batch_id:
        facts.append({'label': 'Đàn đích', 'value': obj.target_batch})
    if obj.correction_of_id:
        facts.append({'label': 'Điều chỉnh phiếu', 'value': str(obj.correction_of)})
    sections = []
    history = AuditLog.objects.filter(farm=obj.farm, object_type__in=['operation', 'Operation'], object_id=str(obj.pk))
    heads, rows = table_data('audit', history[:30])
    sections.append({'title': 'Dấu vết xử lý', 'columns': heads, 'rows': rows})
    return render(request, 'farm/detail.html', {'title': str(obj), 'page_title': str(obj), 'facts': facts,
        'actions': actions, 'operation': obj, 'review_actions': review, 'sections': sections,
        'delete_url':f'/operations/{pk}/delete/' if deletable(request.membership,'operations',obj) else '', 'delete_label':'Xóa / đảo giao dịch',
        'cancel_url': detail_back(request,operation_list_url(obj.kind),('/inventory/',) if operation_group(obj.kind)=='stock' else ()), 'hide_bottom_nav': True})


@active_farm
def loss_history_json(request):
    return JsonResponse({'history': ui.loss_history(request, request.GET.get('batch', ''))})


@active_farm
def local_dates_json(request):
    today = timezone.localdate()
    return JsonResponse({'today': today.isoformat(), 'yesterday': (today - timedelta(days=1)).isoformat()})


@active_farm
def settings_view(request):
    member = request.membership
    choices = [('Khu vực & khu nuôi', 'Tổ chức khu sản xuất và các khu nuôi trực thuộc.', '/areas/', 'area'),
        ('Loài vật nuôi', 'Nhóm, đơn vị và biểu mẫu gợi ý theo loài.', '/species/', 'livestock'),
        ('Giống vật nuôi', 'Danh mục giống liên kết với từng loài.', '/breeds/', 'animal'),
        ('Biểu mẫu tùy chỉnh', 'Thêm trường, đơn vị, lựa chọn và yêu cầu bắt buộc.', '/fields/', 'settings')]
    if member.role == 'owner':
        choices.extend([('Thông tin trang trại', 'Tên, địa chỉ và thông tin liên hệ.', '/farms/edit/', 'farm'),
            ('Nhân sự & phân quyền', 'Tài khoản, vai trò và phạm vi phụ trách.', '/people/', 'people'),
            ('Thêm trang trại', 'Quản lý một cơ sở độc lập.', '/farms/new/', 'farm')])
    if can(member, 'finance'):
        choices.append(('Danh mục thu chi', 'Phân nhóm doanh thu và chi phí.', '/categories/', 'finance'))
    return render(request, 'farm/settings.html', {'title': 'Thiết lập trang trại', 'page_title': 'Thiết lập',
        'setting_links': [{'label': a, 'description': b, 'url': c, 'icon': d} for a, b, c, d in choices]})


@active_farm
def farm_edit(request):
    require(request.membership, 'people')
    form = forms.FarmForm(request.POST or None, instance=request.membership.farm)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            obj = form.save()
            record_audit(request.membership, 'Cập nhật trang trại', obj)
        messages.success(request, 'Đã cập nhật trang trại.')
        return redirect('/settings/')
    return show_form(request, form, 'Thông tin trang trại', '/settings/')


@active_farm
def incident_image(request, pk):
    incident = get_object_or_404(records(request, 'incidents'), pk=pk)
    if not incident.image:
        raise Http404
    return FileResponse(incident.image.open('rb'), content_type='image/jpeg')


@active_farm
def dashboard(request):
    member = request.membership
    from .batch_history import active
    batches = active(records(request, 'batches'))
    operations = operation_records(request)
    pending = operations.filter(status='pending')
    if member.role == 'employee':
        pending = pending.filter(created_by=request.user)
    quantity = batches.aggregate(total=Sum('current_quantity'))['total'] or 0
    incidents = records(request, 'incidents').exclude(status='resolved')
    metrics = [
        {'label': 'Đàn / lứa đang nuôi', 'value': batches.count(), 'unit': 'lứa', 'url': '/batches/?status=active', 'detail': 'Trong phạm vi được phân công'},
        {'label': 'Vật nuôi hiện tại', 'value': number(quantity), 'unit': 'con', 'url': '/reports/', 'detail': 'Cá thể trong đàn không cộng lần hai'},
        {'label': 'Cần duyệt', 'value': pending.count(), 'unit': 'phiếu', 'url': '/operations/?status=pending', 'detail': 'Chưa tác động số liệu chính thức', 'tone': 'warning'},
        {'label': 'Sự cố đang mở', 'value': incidents.count(), 'unit': 'sự cố', 'url': '/incidents/', 'detail': 'Cần theo dõi và xử lý'},
    ]
    quick = [{'label': 'Ghi nhật ký', 'url': '/care/new/', 'icon': 'care'},
        {'label': 'Báo hao hụt', 'url': '/operations/new/loss/', 'icon': 'livestock'},
        {'label': 'Báo sự cố', 'url': '/incidents/new/', 'icon': 'alert'}]
    if member.role != 'employee':
        quick.append({'label': 'Tạo phiếu kho', 'url': '/operations/new/stock_in/', 'icon': 'inventory'})
    if member.role == 'employee':
        today_logs = records(request, 'care').filter(created_by=request.user, date__date=timezone.localdate()).count()
        metrics[0] = {'label': 'Khu vực được giao', 'value': len(area_ids(member)), 'unit': 'khu', 'url': '/areas/', 'detail': 'Bao gồm các khu nuôi trực thuộc'}
        metrics[1] = {'label': 'Nhật ký hôm nay', 'value': today_logs, 'unit': 'bản ghi', 'url': '/care/', 'detail': 'Các hoạt động bạn đã ghi nhận'}
        operations = operations.filter(created_by=request.user)
    elif can(member, 'finance'):
        first_day = timezone.localdate().replace(day=1)
        cash = sum((Decimal(op.effects.get('finance', '0')) for op in operations.filter(status='approved', date__gte=first_day,
            date__lte=timezone.localdate(), kind__in=['income', 'expense'])), Decimal(0))
        metrics[3] = {'label': 'Dòng tiền trong tháng', 'value': number(cash / 1000000) if abs(cash) >= 1000000 else number(cash), 'unit': 'triệu ₫' if abs(cash) >= 1000000 else '₫',
            'url': '/reports/?from=' + first_day.isoformat(), 'detail': 'Tiền thu trừ tiền chi đã xác nhận'}
    title = 'Tổng quan trang trại' if member.role == 'owner' else 'Điều hành khu vực' if member.role == 'manager' else 'Ngày làm việc của bạn'
    chart_data = list(batches.values('area__name').annotate(total=Sum('current_quantity')).order_by('-total')[:8])
    maximum = max((point['total'] for point in chart_data), default=1) or 1
    return render(request, 'farm/dashboard.html', {'page_title': title,
        'page_subtitle': 'Số liệu đã xác nhận · ' + member.farm.name, 'today': timezone.localdate(),
        'metrics': metrics, 'quick_actions': quick,
        'batches': [{'name': b.name, 'code': b.code, 'species': b.species.name, 'area': b.area.name,
            'quantity': number(b.current_quantity), 'mode': b.get_mode_display(), 'status': 'Đang nuôi',
            'url': f'/batches/{b.pk}/', 'percent': min(100, int(b.current_quantity / (b.initial_quantity or 1) * 100))} for b in batches[:7]],
        'recent_operations': [{'title': o.get_kind_display(), 'subtitle': str(o.batch or o.item or o.category or o.area),
            'date': o.created_at, 'status': o.status, 'status_label': o.get_status_display(), 'url': f'/operations/{o.pk}/'} for o in operations[:5]],
        'incidents': [{'title': i.title, 'area': i.area.name, 'severity': i.get_severity_display(), 'url': f'/incidents/{i.pk}/'} for i in incidents[:4]],
        'chart': [{'label': p['area__name'], 'value': number(p['total']), 'height': int(p['total'] / maximum * 85) + 1} for p in chart_data]})


def build_reports(request):
    start, end = period(request)
    all_ops = operation_records(request).filter(status='approved')
    ledger_ops = Operation.objects.filter(farm=request.membership.farm, status='approved')
    if request.membership.role != 'owner':
        allowed_areas = area_ids(request.membership)
        ledger_ops = ledger_ops.filter(Q(area_id__in=allowed_areas) | Q(target_batch__area_id__in=allowed_areas))
    batches = filtered(request, records(request, 'batches'), 'batches')
    # The date range refers to transactions, not the start date of a production cycle.
    params = request.GET.copy()
    for name in ('from', 'to'):
        params.pop(name, None)
    original_params = request.GET
    request.GET = params
    try:
        batches = filtered(request, records(request, 'batches'), 'batches')
        items = filtered(request, records(request, 'inventory'), 'inventory')
    finally:
        request.GET = original_params
    entries = list(ledger_ops)
    livestock_rows = []
    for obj, opening, _, _, closing in balance_rows(batches, ledger_ops, 'batches', start, end):
        changes = {key: Decimal(0) for key in ['animal_in', 'animal_out', 'loss', 'transfer_in', 'transfer_out']}
        changes['animal_in'] = initial_in_period(obj, start, end)
        for op in entries:
            if not inside(op.date, start, end):
                continue
            delta = Decimal(op.effects.get('batches', {}).get(str(obj.pk), '0'))
            if op.kind == 'transfer':
                key = 'transfer_out' if op.batch_id == obj.pk else 'transfer_in'
                changes[key] += -delta if key == 'transfer_out' else delta
            elif op.kind in changes:
                changes[op.kind] += delta if op.kind == 'animal_in' else -delta
        livestock_rows.append(row(f'/batches/{obj.pk}/', str(obj), number(opening), number(changes['animal_in']),
            number(changes['animal_out']), number(changes['loss']), number(changes['transfer_in']), number(changes['transfer_out']), number(closing)))
    stock_rows = []
    for obj, opening, _, _, closing in balance_rows(items, ledger_ops, 'inventory', start, end):
        amounts = {kind: Decimal(0) for kind in ['stock_in', 'stock_out', 'stock_count']}
        for op in entries:
            if op.kind in amounts and inside(op.date, start, end):
                delta = Decimal(op.effects.get('inventory', {}).get(str(obj.pk), {}).get('quantity', '0'))
                amounts[op.kind] += -delta if op.kind == 'stock_out' else delta
        stock_rows.append(row(f'/inventory/{obj.pk}/', str(obj), obj.unit, number(opening), number(amounts['stock_in']),
            number(amounts['stock_out']), number(amounts['stock_count']), number(closing)))
    care = filtered(request, records(request, 'care'), 'care').filter(stock_issue__status='approved').exclude(stock_issue__corrections__status='approved').select_related('stock_issue', 'stock_issue__item')
    feed_rows = [row(f'/care/{log.pk}/', log.date.strftime('%d/%m/%Y'), str(log.batch), str(log.stock_issue.item), number(log.quantity), log.stock_issue.item.unit, 'Đã cấp phát') for log in care]
    consumption = {}
    for log in care:
        key = (log.batch_id, log.stock_issue.item_id)
        group = consumption.setdefault(key, {'batch': log.batch, 'item': log.stock_issue.item, 'quantity': Decimal(0)})
        group['quantity'] += log.quantity
    consumption_rows = []
    for group in consumption.values():
        query = request.GET.copy()
        query['batch'] = group['batch'].pk
        consumption_rows.append(row('/care/?' + query.urlencode(), str(group['batch']), str(group['item']),
            number(group['quantity']), group['item'].unit))
    reports = [
        {'title': 'Biến động vật nuôi', 'description': 'Đầu kỳ + tăng − giảm = cuối kỳ. Số ban đầu tính từ ngày bắt đầu lứa; phiếu đảo tính tại ngày điều chỉnh.',
            'columns': columns('Đàn / lứa', 'Đầu kỳ', 'Nhập / ban đầu', 'Xuất đàn', 'Hao hụt', 'Chuyển đến', 'Chuyển đi', 'Cuối kỳ'), 'rows': livestock_rows},
        {'title': 'Nhập — xuất — tồn kho', 'description': 'Tồn theo giao dịch đã xác nhận, kể cả điều chỉnh kiểm kê. Đơn vị được tách riêng từng vật tư.',
            'columns': columns('Vật tư', 'Đơn vị', 'Đầu kỳ', 'Nhập kho', 'Xuất kho', 'Điều chỉnh', 'Cuối kỳ'), 'rows': stock_rows},
        {'title': 'Tổng vật tư đã sử dụng', 'description': 'Cộng lượng thực dùng theo đàn và vật tư trong kỳ lọc, tách riêng đơn vị đo.',
            'columns': columns('Đàn / lứa', 'Vật tư', 'Tổng đã dùng', 'Đơn vị'), 'rows': consumption_rows},
        {'title': 'Vật tư thực tế sử dụng', 'description': 'Nhật ký liên kết phiếu xuất kho; lượng đã cấp phát có thể chưa sử dụng hết.',
            'columns': columns('Ngày', 'Đàn / lứa', 'Vật tư', 'Thực tế dùng', 'Đơn vị', 'Phiếu cấp phát'), 'rows': feed_rows},
    ]
    if can(request.membership, 'finance'):
        selected_ops = filtered(request, all_ops, 'operations').filter(kind__in=['income', 'expense'])
        cash_in = sum((Decimal(o.effects.get('finance', '0')) for o in selected_ops if o.kind == 'income'), Decimal(0))
        cash_out = -sum((Decimal(o.effects.get('finance', '0')) for o in selected_ops if o.kind == 'expense'), Decimal(0))
        direct_cost = -sum((Decimal(o.effects.get('finance', '0')) for o in selected_ops if o.kind == 'expense' and o.production_cost), Decimal(0))
        consumption_cost = sum((log.quantity * log.stock_issue.unit_price for log in care), Decimal(0))
        reports.append({'title': 'Thu chi & chi phí sử dụng',
            'description': 'Giá vật tư theo bình quân tại thời điểm cấp phát. Khoản chi mua dự trữ không được cộng lại vào chi phí sản xuất; chưa phân bổ chi phí chung.',
            'columns': columns('Chỉ tiêu', 'Giá trị (VNĐ)'), 'rows': [
                row('/finance/', 'Tiền thu', number(cash_in)), row('/finance/', 'Tiền chi', number(cash_out)),
                row('/finance/', 'Chênh lệch dòng tiền', number(cash_in - cash_out)),
                row('/finance/', 'Chi phí trực tiếp đã ghi nhận', number(direct_cost)),
                row('/care/', 'Giá trị vật tư thực tế sử dụng', number(consumption_cost)),
                row('/reports/', 'Tổng chi phí sản xuất trực tiếp', number(direct_cost + consumption_cost)),
            ]})
    return reports


@active_farm
def reports_view(request):
    from .report_ui import bundle
    try:
        context = bundle(request)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        context = {'page_title':'Báo cáo trang trại','reports':[],'reset_url':'/reports/','has_filters':True,'cancel_url':'/'}
    return render(request, 'farm/reports.html', context)


def legacy_reports_view(request):
    start, end = period(request)
    if any(request.GET.get(name) and not safe_date(request.GET[name]) for name in ['from', 'to']):
        messages.error(request, 'Ngày lọc không hợp lệ. Hãy chọn lại ngày.')
        reports = []
    elif start and end and start > end:
        messages.error(request, 'Từ ngày phải trước hoặc bằng đến ngày.')
        reports = []
    else:
        reports = build_reports(request)
    return render(request, 'farm/reports.html', {'page_title': 'Báo cáo trang trại', 'reports': reports,
        'filters': filter_options(request, 'reports'), 'search': request.GET.get('q', ''),
        'export_url': '/export/reports/?' + request.GET.urlencode() if can(request.membership, 'export') else '',
        'summary': 'Số liệu chính thức từ database, chỉ trong phạm vi được cấp quyền. Mở từng dòng để đối chiếu hồ sơ gốc.'})


@active_farm
def export_excel(request, resource):
    require(request.membership, 'export')
    from .exports import response as formatted_response
    fmt=request.GET.get('format','xlsx')
    finance = resource == 'finance' or (resource == 'operations' and finance_group(request))
    if finance: require(request.membership,'finance')
    if fmt != 'xlsx': return HttpResponse('Chỉ hỗ trợ Excel (.xlsx).',status=400)
    export_resource = 'finance' if finance else resource
    try:
        if resource=='payroll':
            return formatted_response(request,resource,[])
        if finance:
            require(request.membership, 'finance')
            resource='operations'
        if resource=='reports':
            from .report_ui import bundle
            reports = bundle(request)['reports'] if request.GET.get('tab') else build_reports(request)
        else:
            stock = resource == 'stock' or (resource=='operations' and request.GET.get('group')=='stock')
            if stock: resource='operations'
            qs=operation_records(request) if resource=='operations' else records(request,resource)
            if resource=='operations':
                qs=qs.filter(kind__in=GROUPS['finance' if finance else 'stock' if stock else 'livestock'])
            heads,rows=table_data(resource,filtered(request,qs,resource))
            reports=[{'title': 'Lịch sử kho' if stock else REGISTRY[resource][2] if resource in REGISTRY else 'Nhập / Xuất đàn','columns':heads,'rows':rows}]
        return formatted_response(request,export_resource,reports)
    except ValidationError as exc:
        return HttpResponse(' '.join(exc.messages),status=400)


@active_farm
@require_POST
def delete_catalog(request, resource, pk):
    if resource == 'people':
        if request.membership.role != 'owner': raise PermissionDenied
        obj = get_object_or_404(Membership.objects.filter(farm=request.membership.farm).exclude(role='owner'),pk=pk)
        with transaction.atomic():
            if not obj.user_id and not obj.attendance_set.exists() and not obj.payroll_set.exists() and not obj.care_tasks.exists():
                record_audit(request.membership,'Xóa nhân sự',obj); obj.delete()
            else:
                obj.active=False; obj.save(update_fields=['active'])
                record_audit(request.membership,'Ngừng hoạt động nhân sự',obj)
        messages.success(request,'Đã xóa hoặc ngừng hoạt động nhân sự. Hồ sơ có lịch sử được giữ lại và thu hồi quyền truy cập.')
        return redirect('/people/')
    if resource == 'operations':
        from .services import remove_operation
        obj=get_object_or_404(operation_records(request),pk=pk)
        if not deletable(request.membership,resource,obj): raise PermissionDenied
        try:
            remove_operation(obj,request.user)
            messages.success(request,'Đã xóa giao dịch khỏi nghiệp vụ; số liệu liên quan đã được hoàn nguyên nếu có.')
            return redirect(operation_list_url(obj.kind))
        except (ValidationError,IntegrityError) as exc:
            messages.error(request,' '.join(exc.messages) if isinstance(exc,ValidationError) else 'Không thể xóa vì còn dữ liệu liên kết.')
            return redirect(operation_url(obj.kind,pk))
    if resource not in {'species','breeds','categories','fields','batches','areas','inventory','care','incidents'}: raise Http404
    _, _, _, permission, _ = REGISTRY[resource]
    require(request.membership,permission); require(request.membership,'delete_records')
    from django.db.models.deletion import ProtectedError
    try:
        with transaction.atomic():
            obj=get_object_or_404(records(request,resource).select_for_update(of=('self',)),pk=pk)
            if not deletable(request.membership,resource,obj): raise PermissionDenied
            if resource=='care' and obj.stock_issue_id and obj.stock_issue.care_kind:
                from .services import remove_operation
                # Direct care log is the result of its source transaction; deleting it must restore inventory.
                remove_operation(obj.stock_issue,request.user)
            elif resource=='fields':
                # Keep label definitions used by historical JSON values, remove unused ones.
                model={'batch':Batch,'area':Area,'care':CareLog,'animal':Animal}[obj.target]
                used=any(obj.key in (values or {}) for values in model.objects.filter(farm=obj.farm).values_list('custom_data',flat=True))
                record_audit(request.membership,'Xóa biểu mẫu',obj)
                if used: obj.active=False;obj.save(update_fields=['active'])
                else: obj.delete()
            else:
                record_audit(request.membership,'Xóa bản ghi',obj)
                if resource=='species':
                    if obj.batches.exists() or obj.breeds.filter(batch__isnull=False).exists():
                        raise ValidationError('Loài đã có đàn nuôi, cần giữ lịch sử.')
                    # Only remove unused suggestions and breeds after checking dependencies.
                    CustomField.objects.filter(farm=obj.farm,species=obj).delete()
                    obj.breeds.all().delete()
                if resource=='batches' and (obj.operations.exists() or obj.incoming_operations.exists() or obj.care_logs.exists() or obj.animals.exists() or obj.caretask_set.exists() or obj.incidents.exists()):
                    if obj.current_quantity!=0 or Operation.objects.filter(Q(batch=obj)|Q(target_batch=obj),status__in=['draft','pending','needs_info']).exists():
                        raise ValidationError('Đàn còn vật nuôi hoặc giao dịch chưa xử lý. Hãy xử lý số lượng và phiếu trước khi xóa.')
                    if not obj.closed:
                        require(request.membership,'close_batch')
                        closing=Operation(farm=obj.farm,area=obj.area,batch=obj,kind='close',description='Kết thúc để lưu trữ đàn',created_by=request.user)
                        closing=submit_operation(closing,request.user,submit=False);review_operation(closing,request.user,'approve')
                        obj.refresh_from_db()
                    obj.archived=True;obj.save(update_fields=['archived'])
                else: obj.delete()
        messages.success(request,'Đã xóa bản ghi hoặc lưu trữ bản ghi đã có lịch sử.')
        return redirect(detail_back(request,f'/{resource}/',('/livestock/',) if resource=='areas' else ()))
    except (ProtectedError, ValidationError, IntegrityError) as exc:
        # Archive safely rather than dropping referenced master data.
        if isinstance(exc,ProtectedError) and resource in {'areas','inventory','species','breeds','categories'}:
            with transaction.atomic():
                obj=get_object_or_404(records(request,resource).select_for_update(of=('self',)),pk=pk)
                if resource=='inventory' and obj.quantity!=0:
                    messages.error(request,'Vật tư còn tồn kho. Hãy ghi nhận xuất hoặc kiểm kê đúng thực tế trước khi xóa.')
                elif resource=='areas' and (obj.batches.filter(closed=False).exists() or obj.inventory_items.filter(active=True).exists() or obj.children.filter(active=True).exists()):
                    messages.error(request,'Chuồng / ao còn đàn, vật tư hoặc khu đang hoạt động. Hãy xử lý các dữ liệu đó trước khi xóa.')
                else:
                    obj.active=False;obj.save(update_fields=['active']);record_audit(request.membership,'Ngừng sử dụng bản ghi',obj)
                    messages.success(request,'Đã ngừng sử dụng bản ghi có dữ liệu lịch sử.')
                    return redirect(f'/{resource}/')
        else:
            messages.error(request,' '.join(exc.messages) if isinstance(exc,ValidationError) else 'Bản ghi có lịch sử liên kết. Hãy xóa hoặc đảo các giao dịch phụ thuộc trước; dữ liệu lịch sử không bị mất.')
        return redirect(f'/{resource}/{pk}/')
