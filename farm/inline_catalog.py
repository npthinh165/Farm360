"""Create typed catalog values inside the same transaction as the parent form."""
from functools import wraps
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.utils.text import slugify
from django.forms import Select
from django.utils.html import format_html
from .models import Area, Species, Breed, InventoryItem, Farm
from .permissions import can, scope


def next_code(model, farm, name):
    base = (slugify(name.replace('đ', 'd').replace('Đ','D')).upper() or 'MOI')[:30]
    code, i = base, 1
    while model.objects.filter(farm=farm, code=code).exists():
        i += 1
        code = f'{base}-{i}'
    return code


class InlineSelect(Select):
    def __init__(self, *args, allow_create=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.allow_create = allow_create
        self.new_value = ''

    def render(self, name, value, attrs=None, renderer=None):
        if attrs and attrs.get('disabled'):
            return super().render(name,value,attrs,renderer)
        markup = super().render(name, value, attrs, renderer)
        return format_html('<div class="inline-combo" data-combo="{}" data-create="{}">{}<input type="hidden" name="new_{}" value="{}" data-new-value><div class="combo-enhancement" hidden><input type="text" class="combo-search" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" placeholder="Gõ để tìm{}" aria-label="Tìm hoặc nhập tên"><div class="combo-options" role="listbox" hidden></div><small class="field-help combo-hint"></small>{}</div></div>',name, '1' if self.allow_create else '0',markup,name,self.new_value,' hoặc tạo mới' if self.allow_create else '',format_html('<button type="button" class="button button-secondary combo-add">+ Tạo phân khu mới</button>') if name=='parent' and self.allow_create else '')


def install_combos(form):
    member = form.membership
    if not member:
        return
    for name in ('species','breed','item','parent'):
        field = form.fields.get(name)
        if field is None or field.disabled or not hasattr(field,'queryset'):
            continue
        allowed = can(member,'stock_write' if name=='item' else 'configure') and (name != 'item' or getattr(form,'kind','') == 'stock_in') and (name != 'parent' or member.role == 'owner')
        field.widget = InlineSelect(attrs=field.widget.attrs, choices=field.choices, allow_create=allowed)


def _get_or_create(request, data, name, model, queryset, defaults, max_length):
    value = data.get('new_'+name,'').strip()
    if not value:
        return
    if len(value)>max_length:
        raise ValidationError(f'Tên {name} quá dài (tối đa {max_length} ký tự).')
    match = queryset.filter(name__iexact=value).first()
    if match:
        if not match.active:
            raise ValidationError(f'“{value}” đã ngừng sử dụng. Hãy kích hoạt trong Thiết lập.')
        data[name]=str(match.pk)
        return
    obj = model(farm=request.membership.farm, name=value, **defaults)
    obj.full_clean(); obj.save()
    from .views import record_audit, add_default_fields
    record_audit(request.membership,'Tạo nhanh danh mục',obj)
    if model is Species:
        add_default_fields(obj)
    data[name]=str(obj.pk)


def prepare(request, resource, kind=None, pk=None):
    data = request.POST.copy(); member=request.membership; farm=member.farm
    names = {'batches':('species','breed') if not pk else ('breed',), 'breeds':('species',), 'areas':(), 'operations':('item',) if kind=='stock_in' else ()}.get(resource,())
    requested=[name for name in names if data.get('new_'+name,'').strip()]
    if not requested:
        return data
    if any(not can(member,'stock_write' if name=='item' else 'configure') for name in requested):
        raise ValidationError('Bạn chưa có quyền tạo danh mục. Hãy chọn dữ liệu hiện có.')
    Farm.objects.select_for_update().get(pk=farm.pk)
    for name in requested:
        if name=='species':
            category=data.get('new_species_category','other')
            if category not in Species.Category.values: raise ValidationError('Nhóm loài không hợp lệ.')
            _get_or_create(request,data,name,Species,Species.objects.filter(farm=farm),{'category':category,'unit':'con'},100)
        elif name=='breed':
            species_id=data.get('species')
            if pk:
                from .models import Batch
                species_id=scope(Batch.objects.all(),member).filter(pk=pk).values_list('species_id',flat=True).first()
            species=Species.objects.filter(farm=farm,pk=species_id,active=True).first() if str(species_id).isdigit() else None
            if not species: raise ValidationError('Chọn hoặc nhập loài trước khi tạo giống.')
            _get_or_create(request,data,name,Breed,Breed.objects.filter(farm=farm,species=species),{'species':species},100)
        elif name=='parent':
            if member.role!='owner': raise ValidationError('Chỉ chủ trang trại được tạo phân khu gốc.')
            _get_or_create(request,data,name,Area,Area.objects.filter(farm=farm),{'kind':'production','code':next_code(Area,farm,data['new_parent'])},160)
        elif name=='item':
            area_id=data.get('new_item_area'); unit=data.get('new_item_unit','').strip(); category=data.get('new_item_category','feed')
            area=scope(Area.objects.filter(active=True),member,'pk').filter(pk=area_id).first() if str(area_id).isdigit() else None
            if not area or not unit or len(unit)>30 or category not in dict(InventoryItem._meta.get_field('category').choices):
                raise ValidationError('Vật tư mới cần chọn khu lưu kho, nhóm và đơn vị hợp lệ.')
            _get_or_create(request,data,name,InventoryItem,scope(InventoryItem.objects.all(),member).filter(area=area),{'area':area,'unit':unit,'category':category,'code':next_code(InventoryItem,farm,data['new_item'])},160)
    return data


def inline_transaction(view):
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        def frame_response(response):
            if request.GET.get('modal') == '1':
                response['X-Frame-Options']='SAMEORIGIN'
            return response
        if request.method!='POST': return frame_response(view(request,*args,**kwargs))
        original=request.POST
        if not any(k.startswith('new_') and original.get(k,'').strip() for k in ('new_species','new_breed','new_parent','new_item')):
            return frame_response(view(request,*args,**kwargs))
        request.inline_original=original
        resource=kwargs.get('resource','operations'); kind=kwargs.get('kind')
        if resource=='operations' and kwargs.get('pk'):
            from .views import operation_records
            kind=operation_records(request).filter(pk=kwargs['pk']).values_list('kind',flat=True).first()
        with transaction.atomic():
            try:
                with transaction.atomic():
                    request.POST=prepare(request,resource,kind,kwargs.get('pk') if resource=='batches' else None)
            except (ValidationError, IntegrityError) as exc:
                request.inline_error=exc if isinstance(exc,ValidationError) else ValidationError("Tên hoặc mã danh mục đã tồn tại. Hãy thử lại.")
            try:
                response=view(request,*args,**kwargs)
                if response.status_code not in (301,302,303): transaction.set_rollback(True)
                return frame_response(response)
            finally:
                request.POST=original
    return wrapped
