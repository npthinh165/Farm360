"""Farm-scoped livestock overview and interactive plan, without modifying the ledger."""
import json
import math
from collections import defaultdict
from urllib.parse import quote
from io import BytesIO
from decimal import Decimal
from PIL import Image, ImageOps, UnidentifiedImageError
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST
from .models import Area, Animal, Batch, FarmLayout, LayoutPin
from .permissions import area_ids, can, scope
from .views import active_farm, records, table_data, number
from .presentation import with_return, return_url, detail_back
from .batch_history import active


def areas_for(request):
    return Area.objects.filter(farm=request.membership.farm, pk__in=area_ids(request.membership))


def cards_for(request):
    areas = list(areas_for(request))
    batches = defaultdict(list)
    for batch in active(records(request, 'batches')).order_by('code'):
        batches[batch.area_id].append(batch)
    counts = defaultdict(dict)
    for item in scope(Animal.objects.all(),request.membership,'batch__area').filter(status='active', batch__closed=False).exclude(batch__mode='herd').values('batch__area_id', 'sex').annotate(n=Count('pk')):
        counts[item['batch__area_id']][item['sex']] = item['n']
    cards = []
    for area in areas:
        items = batches[area.pk]
        total = sum((b.current_quantity for b in items), Decimal(0))
        sex = counts[area.pk]
        poultry = bool(items) and all(b.species.category == 'poultry' for b in items)
        if not total:
            status = 'empty'
        elif not poultry:
            status = 'other'
        elif sex.get('male', 0) and sex.get('female', 0):
            status = 'mixed'
        elif sex.get('male', 0) == total:
            status = 'male'
        elif sex.get('female', 0) == total:
            status = 'female'
        else:
            status = 'unknown'
        cards.append({'id':area.pk, 'code':area.code, 'name':area.name, 'active':area.active,
            'kind':{'barn':'Chuồng nuôi','pond':'Ao nuôi','pasture':'Khu chăn thả','production':'Khu sản xuất','Chuồng':'Chuồng nuôi','Ao':'Ao nuôi','Khu sản xuất':'Khu sản xuất'}.get(area.kind,'Khu vực'),
            'quantity':number(total), 'total':int(total), 'batch_count':len(items),
            'species':', '.join(sorted({b.species.name for b in items})),
            'breeds':', '.join(sorted({b.breed.name for b in items if b.breed_id})),
            'status':status, 'url':f'/livestock/areas/{area.pk}/'})
    return cards


@active_farm
@require_GET
def overview(request):
    cards = cards_for(request)
    query = request.GET.get('q','').strip().casefold()
    if query:
        cards = [c for c in cards if query in (' '.join([c['name'],c['species'],c['breeds']])).casefold()]
    for card in cards: card['url']=with_return(card['url'],request.get_full_path())
    return render(request,'farm/livestock.html',{'page_title':'Vật nuôi','cards':cards,'mode':'areas',
        'query':request.GET.get('q',''),'can_area':can(request.membership,'configure'),
        'no_area':request.membership.role!='owner' and not area_ids(request.membership)})


@active_farm
@require_GET
def area_detail(request, pk):
    area = get_object_or_404(areas_for(request),pk=pk)
    card = next(c for c in cards_for(request) if c['id']==pk)
    sections = []
    for resource, title, qs in [('batches','Đàn / lứa nuôi',active(records(request,'batches').filter(area=area))),
        ('care','Lịch sử chăm sóc',records(request,'care').filter(batch__area=area).order_by('-date'))]:
        heads, rows = table_data(resource,qs[:50])
        for row in rows:
            row['url']=with_return(row['url'],request.get_full_path())
        sections.append({'title':title,'columns':heads,'rows':rows,'url':f'/{resource}/?area={pk}'})
    actions=[]
    if can(request.membership,'livestock_write') and area.active:
        actions.append({'label':'Thêm đàn / lứa','url':with_return(f'/batches/new/?area={pk}',request.path)})
    if can(request.membership,'care'):
        actions.append({'label':'Nhật ký chăm sóc','url':f'/care/?area={pk}'})
    from .quick_ui import quick_actions
    quick = quick_actions(request,area=area) if area.active else []
    return render(request,'farm/detail.html',{'quick_actions':quick,'title':area.name,'page_title':area.name,'subtitle':card['kind'],
        'facts':[{'label':'Số lượng hiện tại','value':card['quantity']+' con'},{'label':'Loài','value':card['species'] or '—'},
            {'label':'Giống','value':card['breeds'] or '—'},{'label':'Lứa đang nuôi','value':card['batch_count']},
            {'label':'Trạng thái','value':'Ngừng sử dụng' if not area.active else 'Đang nuôi' if card['total'] else 'Chuồng trống'}],
        'sections':sections,'actions':actions,'delete_url':f'/areas/{pk}/delete/' if can(request.membership,'configure') and can(request.membership,'delete_records') else '', 'delete_label':'Xóa chuồng / ao', 'cancel_url':detail_back(request,'/livestock/',('/livestock/layout/',))})


def can_edit(request):
    return request.membership.role == 'owner'


def pin_data(request):
    cards = cards_for(request)
    pins = {p.area_id:p for p in LayoutPin.objects.filter(area__in=areas_for(request))}
    for card in cards:
        p = pins.get(card['id'])
        if p:
            card['pin']={'x':p.x,'y':p.y,'rotation':p.rotation,'sex':p.sex}
    return cards


@active_farm
@require_GET
def layout(request):
    plan = FarmLayout.objects.filter(farm=request.membership.farm).first()
    return render(request,'farm/layout.html',{'page_title':'Sơ đồ trang trại','cards':pin_data(request),'editable':can_edit(request),
        'has_background':bool(plan and plan.background),'ratio_width':plan.width if plan else 1200,'ratio_height':plan.height if plan else 720})


@active_farm
@require_GET
def background(request):
    plan = get_object_or_404(FarmLayout,farm=request.membership.farm)
    if not plan.background:
        from django.http import Http404
        raise Http404
    response=HttpResponse(bytes(plan.background),content_type='image/jpeg')
    response['Cache-Control']='private, no-store'
    return response


@active_farm
@require_POST
def layout_update(request):
    if not can_edit(request):
        raise PermissionDenied('Chỉ chủ trang trại được chỉnh sửa sơ đồ.')
    action=request.POST.get('action')
    if action in ('background','remove_background'):
        if action=='background':
            file=request.FILES.get('image')
            if not file or file.size > 5*1024*1024:
                return JsonResponse({'error':'Chọn ảnh JPG, PNG hoặc WebP không quá 5 MB.'},status=400)
            try:
                with Image.open(file) as original:
                    if original.format not in ('JPEG','PNG','WEBP') or original.width*original.height>25_000_000:
                        raise ValueError('unsupported')
                    img=ImageOps.exif_transpose(original).convert('RGB')
                    img.thumbnail((2400,2400))
                    out=BytesIO(); img.save(out,'JPEG',quality=90)
                    values={'background':out.getvalue(),'width':img.width,'height':img.height}
            except (OSError,ValueError,Image.DecompressionBombError,UnidentifiedImageError):
                return JsonResponse({'error':'Ảnh không hợp lệ hoặc quá lớn.'},status=400)
        else:
            # Keep the aspect ratio so existing pin geometry does not jump.
            values={'background':b''}
        plan,_=FarmLayout.objects.update_or_create(farm=request.membership.farm,defaults=values)
        return JsonResponse({'ok':True,'width':plan.width,'height':plan.height,'has_background':bool(plan.background)})
    try:
        data=json.loads(request.body)
        action=data['action']
        area_id=data['area']
        if not isinstance(area_id,int) or isinstance(area_id,bool): raise ValueError
        area=get_object_or_404(areas_for(request),pk=area_id)
        if action=='delete':
            LayoutPin.objects.filter(area=area).delete()
        elif action=='save':
            x,y=float(data['x']),float(data['y']); rotation=int(data['rotation']); sex=data.get('sex','auto')
            if not (math.isfinite(x) and math.isfinite(y) and 0<=x<=1 and 0<=y<=1 and 0<=rotation<360 and sex in ('auto','male','female','mixed')):
                raise ValueError
            LayoutPin.objects.update_or_create(area=area,defaults={'x':x,'y':y,'rotation':rotation,'sex':sex})
        else: raise ValueError
    except (ValueError,TypeError,KeyError,OverflowError):
        return JsonResponse({'error':'Dữ liệu ghim không hợp lệ.'},status=400)
    return JsonResponse({'ok':True})
