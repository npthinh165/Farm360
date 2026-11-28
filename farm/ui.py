"""Scoped UI context and prerequisite guidance for the V3 presentation."""
from datetime import timedelta
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.db.models import Sum
from .models import Area, Batch, Species, InventoryItem, FinanceCategory, Animal, Breed, Operation
from .permissions import area_ids, can, scope
from .presentation import with_return, return_url, operation_group, operation_list_url


def prerequisite(request, resource, kind=None):
    member = request.membership
    if member.role != 'owner' and not area_ids(member):
        return {'title': 'Bạn chưa được phân công khu vực', 'text': 'Liên hệ chủ trang trại để được giao khu nuôi trước khi ghi nhận.', 'links': []}
    checks = []
    if resource in {'batches', 'inventory', 'incidents', 'operations'}:
        checks.append((scope(Area.objects.filter(active=True), member, 'pk').exists(), 'Tạo khu nuôi', 'Thiết lập chuồng, ao hoặc khu sản xuất.', '/areas/new/', 'configure'))
    if resource in {'batches', 'breeds'} and (not can(member,'configure') or (resource=='batches' and not scope(Area.objects.filter(active=True),member,'pk').exists())):
        checks.append((Species.objects.filter(farm=member.farm, active=True).exists(), 'Tạo loài vật nuôi', 'Thêm loài để có biểu mẫu phù hợp.', '/species/new/', 'configure'))
    if resource == 'care' or (resource == 'operations' and (kind in {'animal_in', 'animal_out', 'loss', 'transfer', 'close'} or (kind=='stock_out' and request.GET.get('care')=='1'))):
        batches = scope(Batch.objects.filter(closed=False), member)
        if kind not in {'close','animal_in'}:
            from .batch_history import active
            batches=active(batches)
        checks.append((batches.exists(), 'Tạo đàn / lứa nuôi', 'Cần một lứa đang nuôi' + '.', '/batches/new/', 'livestock_write'))
    if resource == 'operations' and kind and kind.startswith('stock_') and not (kind=='stock_in' and can(member,'stock_write')):
        checks.append((scope(InventoryItem.objects.filter(active=True), member).exists(), 'Thêm vật tư', 'Tạo vật tư và đơn vị trước khi ghi phiếu kho.', '/inventory/new/', 'stock_write'))
    if resource == 'operations' and kind in {'income', 'expense'}:
        checks.append((FinanceCategory.objects.filter(farm=member.farm, active=True, kind=kind).exists(), 'Tạo danh mục thu chi', 'Cần danh mục phù hợp loại thu hoặc chi.', '/categories/new/', 'finance'))
    missing = [entry for entry in checks if not entry[0]]
    if not missing:
        return None
    links = [{'label': label, 'description': text, 'url': with_return(url, request.get_full_path()), 'icon': 'plus'}
        for _, label, text, url, permission in missing if can(member, permission)]
    if resource=='care' and request.GET.get('kind') in {'feeding','medicine'} and can(member,'submit') and can(member,'care'):
        path='/operations/new/stock_out/?care=1&care_kind='+request.GET['kind']
        if str(request.GET.get('batch','')).isdigit(): path+='&batch='+request.GET['batch']
        links.insert(0,{'label':'Ghi sử dụng vật tư trực tiếp','description':'Trừ kho và tạo nhật ký trong cùng giao dịch sau duyệt.','url':with_return(path,'/care/'),'icon':'plus'})
    text = ' '.join(entry[2] for entry in missing)
    if not links:
        text += ' Liên hệ chủ trang trại hoặc người được ủy quyền để bổ sung dữ liệu.'
    return {'title': 'Cần thiết lập dữ liệu trước', 'text': text, 'links': links}


def prerequisite_response(request, resource, kind=None):
    missing = prerequisite(request, resource, kind)
    if missing:
        return render(request, 'farm/chooser.html', {'page_title': missing['title'], 'summary': missing['text'],
            'setting_links': missing['links'], 'cancel_url': return_url(request, operation_list_url(kind) if kind else '/'), 'empty_text': missing['text']})


def prefill(request, names, instance=None, kind=None):
    """Validate explicit context; use only one eligible batch or a scoped last-used batch."""
    member = request.membership
    models = {'batch': (Batch, 'area'), 'item': (InventoryItem, 'area'), 'area': (Area, 'pk'), 'species': (Species, ''), 'stock_issue':(Operation,'area')}
    initial = {}
    for key in names:
        raw = request.GET.get(key)
        if not raw:
            continue
        if not raw.isascii() or not raw.isdigit() or len(raw)>18:
            raise Http404
        model, area = models[key]
        qs = scope(model.objects.all(), member, area)
        if key == 'batch':
            qs = qs.filter(closed=False)
        if key in {'area', 'item', 'species'}:
            qs = qs.filter(active=True)
        if key == 'stock_issue':
            qs=qs.filter(kind='stock_out',status='approved',correction_of__isnull=True).exclude(corrections__status='approved')
        obj = qs.filter(pk=raw).first()
        if not obj:
            raise Http404
        initial[key] = obj.pk
    if initial.get('stock_issue'):
        issue=scope(Operation.objects.all(),member).get(pk=initial['stock_issue'])
        if initial.get('batch') and issue.batch_id!=initial['batch']:
            raise Http404
        initial['batch']=issue.batch_id
    if 'batch' in names and 'batch' not in initial and not (instance and instance.pk) and (kind!='stock_out' or request.GET.get('care')=='1'):
        qs = scope(Batch.objects.filter(closed=False), member)
        if kind not in {'close','animal_in','income','expense'}:
            from .batch_history import active
            qs=active(qs)
        if initial.get('area'):
            qs = qs.filter(area_id=initial['area'])
        recent = request.session.get(f'recent_batch_{member.farm_id}')
        selected = qs.filter(pk=recent).first() if str(recent).isdigit() else None
        if selected is None and qs.count() == 1:
            selected = qs.first()
        if selected:
            initial['batch'] = selected.pk
    return initial


def form_context(request, form):
    from .views import operation_records
    today = timezone.localdate()
    kind = getattr(form, 'kind', '')
    main, extra = [], []
    secondary = {'counterparty', 'reference', 'goods', 'origin', 'birth_date', 'expires_on', 'lot','description','note','stock_source','production_cost'}
    if getattr(form,'custom_target',None)=='batch':
        secondary |= {'mode','start_date'}
    if 'username' in form.fields and 'grants' in form.fields:
        secondary |= {'username','password','grants'}
    if kind == 'loss':
        secondary |= {'description'}
    for field in form.visible_fields():
        (extra if (field.name in secondary or field.name.startswith('custom_')) and not field.field.required else main).append(field)
    if kind == 'loss':
        order = ['batch', 'quantity', 'loss_reason', 'date', 'description', 'animal']
        main.sort(key=lambda field: order.index(field.name) if field.name in order else len(order))
    metadata = {'batches': [], 'items': [], 'animals': [], 'breeds': [], 'issues': []}
    if getattr(request, 'membership', None):
        for name, key in [('batch', 'batches'), ('target_batch', 'batches'), ('item', 'items'), ('animal', 'animals'), ('breed', 'breeds'), ('stock_issue', 'issues')]:
            field = form.fields.get(name)
            if field is None or not hasattr(field, 'queryset'):
                continue
            queryset = field.queryset.select_related('area','species') if field.queryset.model == Batch else field.queryset
            for obj in queryset:
                entry = {'id': obj.pk, 'label': str(obj)}
                if isinstance(obj, Batch):
                    entry.update(area=obj.area_id, area_label=str(obj.area), species=obj.species_id, species_label=obj.species.name,
                        breed=obj.breed_id, mode=obj.mode, quantity=str(obj.current_quantity), start=obj.start_date.isoformat())
                elif isinstance(obj, InventoryItem):
                    entry.update(area=obj.area_id, quantity=str(obj.quantity), unit=obj.unit)
                elif isinstance(obj, Animal):
                    entry.update(batch=obj.batch_id, status=obj.status)
                elif isinstance(obj, Breed):
                    entry.update(species=obj.species_id)
                elif isinstance(obj, Operation):
                    used=obj.care_logs.exclude(pk=form.instance.pk if getattr(form,'custom_target',None)=='care' else None).aggregate(total=Sum('quantity'))['total'] or 0
                    entry.update(batch=obj.batch_id, item=obj.item_id, quantity=str(obj.quantity), remaining=str(obj.quantity-used), unit=obj.item.unit if obj.item_id else '')
                if not any(existing['id'] == obj.pk for existing in metadata[key]):
                    metadata[key].append(entry)
    batch_value = form['batch'].value() if 'batch' in form.fields else None
    history = []
    if kind == 'loss' and str(batch_value).isdigit() and any(str(entry['id']) == str(batch_value) for entry in metadata['batches']):
        history = loss_history(request, batch_value)
    return {'inline_areas':scope(Area.objects.filter(active=True),request.membership,'pk') if getattr(request,'membership',None) else [], 'main_fields': main, 'extra_fields': extra, 'form_metadata': metadata, 'operation_kind': kind,
        'care_form':getattr(form,'custom_target',None)=='care',
        'allocation_url':with_return('/operations/new/stock_out/',request.get_full_path()),
        'today_iso': today.isoformat(), 'yesterday_iso': (today - timedelta(days=1)).isoformat(),
        'loss_history': history, 'hide_bottom_nav': True,
        'is_loss': kind == 'loss', 'is_stock': kind.startswith('stock_') or getattr(form,'custom_target',None)=='care',
        'custom_target': getattr(form,'custom_target',''),
        'show_batch_balance': kind in {'loss','animal_out','transfer'},
        'history_endpoint': '/ui/loss-history/', 'cancel_url': return_url(request, '/operations/' if kind else '/')}


def loss_history(request, batch_id):
    from .views import operation_records, number
    if not str(batch_id).isdigit() or not scope(Batch.objects.all(), request.membership).filter(pk=batch_id).exists():
        raise Http404
    return [{'id': op.pk, 'date': op.date.strftime('%d/%m/%Y'), 'quantity': number(op.quantity),
        'description': op.description, 'status': op.status, 'status_label': op.get_status_display(), 'url': f'/operations/{op.pk}/'}
        for op in operation_records(request).filter(batch_id=batch_id, kind='loss').order_by('-date', '-created_at', '-pk')[:5]]
