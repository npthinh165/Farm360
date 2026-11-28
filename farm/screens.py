"""Task-oriented V3 screens, sharing existing permissions, forms and ledger reports."""
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import F, Sum
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from . import views as base
from . import batch_history
from .models import Area, Batch, FinanceCategory, Incident, InventoryItem, Membership, Operation, Species
from .permissions import area_ids, can, require, scope
from .presentation import GROUPS, reset_url, return_url, with_return, finance_group, operation_url


def filter_context(request, resource):
    options = base.filter_options(request, resource)
    valid = {item['name'] for item in options} | {'q', 'low', 'mine'}
    chosen = {key: value for key, value in request.GET.items() if key in valid and value}
    primary = next((item for item in options if item['name'] == ('species' if resource=='batches' else 'area')), None)
    return {'filters': [item for item in options if item is not primary], 'primary_filter': primary,
        'has_filters': bool(chosen), 'filter_count': len(chosen),
        'reset_url': reset_url(request), 'search': request.GET.get('q', '')}


@base.active_farm
def listing(request, resource, stock=False):
    member = request.membership
    finance = resource == 'operations' and finance_group(request)
    if finance:
        require(member, 'finance')
    if resource=='operations' and not finance and not stock and request.GET.get('group')=='stock':
        params=request.GET.copy();params.pop('group',None)
        return redirect('/inventory/transactions/'+('?' + params.urlencode() if params else ''))
    unfiltered = base.operation_records(request) if resource == 'operations' else base.records(request, resource)
    if resource == 'operations':
        unfiltered = unfiltered.filter(kind__in=GROUPS['finance' if finance else 'stock' if stock else 'livestock'])
    history_tab = resource=='batches' and batch_history.history_requested(request)
    if resource=='batches': unfiltered=batch_history.listing(request,unfiltered)
    queryset = base.filtered(request, unfiltered, resource)
    page = base.Paginator(queryset.order_by('-history_date','-pk') if history_tab else queryset.order_by('-pk'), 20).get_page(request.GET.get('page'))
    heads, rows = base.table_data(resource, page.object_list)
    if history_tab:
        heads.append({'key':str(len(heads)),'label':'Ngày xuất bán cuối / kết thúc'})
        for item,batch in zip(rows,page.object_list): item['cells'].append(base.cell(base.display_value(batch.last_sale or batch.last_close)))
    for item in rows:
        item['url'] = with_return(item['url'], request.get_full_path())
    group = 'finance' if finance else 'stock' if stock else 'livestock' if resource=='operations' else ''
    title = ('Thu chi' if group == 'finance' else 'Lịch sử nhập / xuất kho' if stock else 'Nhập / Xuất đàn') if resource == 'operations' else base.REGISTRY[resource][2]
    permission = 'submit' if resource == 'operations' else base.REGISTRY[resource][3]
    create_url = ''
    if history_tab: title = 'Lịch sử đàn đã kết thúc'
    if can(member, permission) and resource != 'audit' and not history_tab:
        url = ('/finance/new/' if finance else '/inventory/transactions/new/' if stock else '/operations/new/?group=livestock') if resource == 'operations' else f'/{resource}/new/'
        create_url = with_return(url, request.get_full_path())
    tabs = []
    if resource=='batches':
        tabs=[{'label':'Chuồng và khu nuôi','url':'/livestock/','active':False},{'label':'Danh sách đàn / lứa','url':'/batches/','active':not history_tab},{'label':'Đàn đã kết thúc','url':'/batches/?tab=history','active':history_tab},{'label':'Sơ đồ trang trại','url':'/livestock/layout/','active':False}]
    if resource=='inventory' or stock:
        tabs=[{'label':'Danh sách vật tư','url':'/inventory/','active':not stock},{'label':'Lịch sử nhập / xuất kho','url':'/inventory/transactions/','active':stock}]
    context = filter_context(request, resource)
    if resource=='batches':
        context['filters']=[f for f in context['filters'] if f['name']!='status']
        if history_tab:
            context['list_tab']='history'
            context['reset_url']='/batches/?tab=history'
            for f in context['filters']:
                if f['name']=='from': f['label']='Từ ngày bán / kết thúc'
                if f['name']=='to': f['label']='Đến ngày bán / kết thúc'
    no_area = member.role != 'owner' and not area_ids(member)
    if no_area:
        empty_title, empty_text = 'Bạn chưa được phân công khu vực', 'Liên hệ chủ trang trại để được giao khu nuôi. Các số liệu chỉ hiện trong phạm vi được cấp.'
        create_url = ''
    elif context['has_filters']:
        empty_title, empty_text = 'Không có kết quả phù hợp', 'Thử đổi điều kiện hoặc xóa bộ lọc để xem các bản ghi khác.'
    else:
        empty_title, empty_text = 'Chưa có dữ liệu', 'Bắt đầu bằng thao tác thêm mới phù hợp với quyền của bạn.' if create_url else 'Dữ liệu sẽ xuất hiện sau khi người có quyền tạo bản ghi trong phạm vi này.'
    params = request.GET.copy()
    params.pop('page', None)
    if history_tab: params['tab']='history'; params.pop('status',None)
    params.pop('return_to',None);params.pop('next',None)
    context.update({'page_title': title, 'columns': heads, 'rows': rows, 'page_obj': page,
        'create_url': create_url, 'create_label': 'Ghi thu/chi' if group == 'finance' else 'Ghi nhận' if resource == 'operations' else 'Thêm đàn / lứa' if resource=='batches' else 'Thêm mới',
        'export_url': f'/export/{"finance" if finance else "stock" if stock else resource}/?{params.urlencode()}' if can(member, 'export') else '',
        'tabs': tabs, 'querystring': params.urlencode(), 'table_actions': True,
        'empty_title': empty_title, 'empty_text': empty_text, 'empty_create_url': create_url,
        'people_attendance': resource=='people' and can(member,'attendance'), 'people_payroll': resource=='people' and can(member,'payroll'),
        'summary': f'{page.paginator.count} kết quả trong phạm vi của bạn.', 'cancel_url': '/livestock/' if resource=='batches' else '/inventory/' if stock else '/settings/' if resource in {'areas','species','breeds','fields','categories','audit'} else '/'})
    return render(request, 'farm/list.html', context)


def onboarding_state(member):
    farm = member.farm
    return [
        {'label': 'Thông tin trang trại', 'detail': 'Tên, địa chỉ và loại hình sản xuất.', 'done': bool(farm.name), 'url': '/farms/edit/'},
        {'label': 'Tạo khu vực nuôi', 'detail': 'Chuồng, ao hoặc khu sản xuất.', 'done': Area.objects.filter(farm=farm, active=True).exists(), 'url': '/areas/new/'},
        {'label': 'Thiết lập loài và giống', 'detail': 'Thêm loài; giống có thể bổ sung theo mô hình nuôi.', 'done': Species.objects.filter(farm=farm, active=True).exists(), 'url': '/species/new/'},
        {'label': 'Tạo đàn / lứa đầu tiên', 'detail': 'Theo dõi theo đàn/lứa; một con có thể là một lứa số lượng 1.', 'done': Batch.objects.filter(farm=farm).exists(), 'url': '/batches/new/'},
    ]


@base.active_farm
def onboarding(request):
    require(request.membership, 'people')
    if request.method == 'POST' and request.POST.get('action') == 'later':
        request.session[f'onboarding_later_{request.membership.farm_id}'] = True
        return redirect('/')
    steps = onboarding_state(request.membership)
    for step in steps:
        step['url'] = with_return(step['url'], '/onboarding/')
    next_step = next((step for step in steps if not step['done']), None)
    return render(request, 'farm/onboarding.html', {'page_title': 'Bắt đầu với Farm360', 'steps': steps,
        'completed': sum(step['done'] for step in steps), 'next_step': next_step, 'cancel_url': '/'})


def picker(request):
    member = request.membership
    require(member, 'submit')
    group = 'finance' if finance_group(request) else 'stock' if request.path.startswith('/inventory/transactions/') else request.GET.get('group', '') or ('' if request.path=='/record/' else 'livestock')
    if group and group not in GROUPS:
        raise Http404
    if group == 'finance':
        require(member, 'finance')
    context = {key: request.GET[key] for key in ('batch', 'item', 'area') if request.GET.get(key)}
    back = return_url(request, '/finance/' if group == 'finance' else '/inventory/transactions/' if group=='stock' else '/operations/' if group else '/')
    groups = []
    def link(path):
        query = urlencode(context)
        return with_return(path + ('?' + query if query else ''), request.get_full_path())
    if not group:
        groups.append({'title': 'Chăm sóc & sự cố', 'links': [
            {'label': 'Ghi nhật ký chăm sóc', 'description': 'Cho ăn, vệ sinh và chăm sóc hằng ngày.', 'url': link('/care/new/')},
            {'label': 'Báo sự cố', 'description': 'Bất thường về vật nuôi, thiết bị hoặc môi trường.', 'url': link('/incidents/new/')},
            {'label': 'Ghi sử dụng vật tư', 'description': 'Liên kết phiếu cấp phát đã xác nhận; không trừ kho lần nữa.', 'url': link('/care/new/') + '&kind=feeding'} ]})
    descriptions = {'animal_in': 'Nhập lứa mới hoặc bổ sung đàn', 'animal_out': 'Ghi nhận xuất bán vật nuôi',
        'loss': 'Chết, loại thải và nguyên nhân thực tế', 'transfer': 'Điều chuyển giữa các đàn cùng loài, giống',
        'close': 'Kết thúc lứa sau khi đối chiếu', 'stock_in': 'Nhận vật tư, ghi đơn giá và lô',
        'stock_out': 'Cấp phát vật tư cho đàn', 'stock_count': 'Đối chiếu số kiểm đếm và tồn hệ thống',
        'income': 'Tiền thu và giao dịch nguồn', 'expense': 'Tiền chi, đối tượng và danh mục'}
    for key, title in [('livestock','Vật nuôi'),('stock','Kho vật tư'),('finance','Tài chính')]:
        if (group and group != key) or (key == 'finance' and group != 'finance'):
            continue
        links = []
        for kind in GROUPS[key]:
            url = link(operation_url(kind))
            if kind == 'animal_in':
                url += '&choose=1'
            links.append({'label': Operation.Kind(kind).label, 'description': descriptions[kind], 'url': url})
        groups.append({'title': title, 'links': links})
    return render(request, 'farm/chooser.html', {'page_title': 'Ghi thu / chi' if group == 'finance' else 'Bạn muốn ghi nhận điều gì?',
        'summary': 'Một nơi ghi nhận công việc; chỉ hiển thị nghiệp vụ được cấp quyền.',
        'picker_groups': groups, 'cancel_url': back, 'history_url': '/finance/?mine=1' if group == 'finance' else '/inventory/transactions/?mine=1' if group=='stock' else '/operations/?mine=1'})


@base.active_farm
def dashboard(request):
    member = request.membership
    steps = onboarding_state(member) if member.role == 'owner' else []
    if steps and not all(step['done'] for step in steps) and not request.session.get(f'onboarding_later_{member.farm_id}'):
        return redirect('/onboarding/')
    batches = batch_history.active(base.records(request, 'batches'))
    operations = base.operation_records(request)
    pending = operations.filter(status='pending')
    if member.role == 'employee':
        pending = pending.filter(created_by=request.user)
        operations = operations.filter(created_by=request.user)
    else:
        kinds = [kind for kind in Operation.Kind.values if base.approval_allowed(member, Operation(kind=kind))]
        pending = pending.filter(kind__in=kinds)
    finance_pending = pending.filter(kind__in=GROUPS['finance']).count() if can(member,'finance') else 0
    stock_pending=pending.filter(kind__in=GROUPS['stock'])
    pending = pending.filter(kind__in=GROUPS['livestock'])
    incidents = base.records(request, 'incidents').exclude(status='resolved')
    severe = incidents.filter(severity__in=['high','critical']).count()
    items = base.records(request, 'inventory').filter(active=True)
    defined_thresholds = items.filter(min_quantity__gt=0)
    low = defined_thresholds.filter(quantity__lt=F('min_quantity'))
    alerts = [{'title': 'Sự cố đang mở', 'count': incidents.count(), 'description': f'{severe} mức cao/khẩn cấp · Cần kiểm tra' if severe else 'Theo dõi và xử lý các sự cố trong phạm vi',
        'tone': 'critical' if severe else '' if incidents.exists() else 'neutral', 'url': '/incidents/?status=unresolved'}]
    if member.role == 'owner':
        alerts.append({'title': 'Vật tư dưới ngưỡng', 'count': low.count() if defined_thresholds.exists() else '—',
            'description': 'Kiểm tra kho theo ngưỡng đã thiết lập' if defined_thresholds.exists() else 'Chưa thiết lập ngưỡng tồn tối thiểu',
            'tone': '' if low.exists() else 'neutral', 'url': '/inventory/?low=1'})
    else:
        alerts.append({'title': 'Phiếu của bạn cần duyệt' if member.role == 'employee' else 'Phiếu chờ xử lý', 'count': pending.count(),
            'description': 'Chỉ trong phạm vi và quyền được cấp', 'tone': '' if pending.exists() else 'neutral', 'url': '/operations/?status=pending' + ('&mine=1' if member.role=='employee' else '')})
    if stock_pending.exists():
        alerts.append({'title':'Kho cần duyệt','count':stock_pending.count(),'description':'Phiếu nhập / xuất / kiểm kê','tone':'','url':'/inventory/transactions/?status=pending'+('&mine=1' if member.role=='employee' else '&review=1')})
    if finance_pending:
        alerts.append({'title':'Thu chi cần duyệt','count':finance_pending,'description':'Xem phiếu tài chính cần duyệt','tone':'','url':'/finance/?status=pending&review=1'})
    today = timezone.localdate()
    finance = []
    if can(member, 'finance'):
        official = operations.filter(status='approved', date__gte=today.replace(day=1), date__lte=today, kind__in=['income','expense'])
        cash_in = sum((Decimal(op.effects.get('finance','0')) for op in official if op.kind=='income'), Decimal(0))
        cash_out = -sum((Decimal(op.effects.get('finance','0')) for op in official if op.kind=='expense'), Decimal(0))
        for label, value in [('Tiền thu',cash_in),('Tiền chi',cash_out),('Dòng tiền ròng',cash_in-cash_out)]:
            finance.append({'label':label,'value':base.number(value/1000000) if abs(value)>=1000000 else base.number(value),
                'unit':'triệu ₫' if abs(value)>=1000000 else '₫','detail':'Không phải lợi nhuận' if label=='Dòng tiền ròng' else 'Đã xác nhận'})
    quantities = [{'label': dict(Species.Category.choices).get(item['species__category'],item['species__category']),
        'quantity':base.number(item['total']),'unit':item['species__unit']} for item in batches.values('species__category','species__unit').annotate(total=Sum('current_quantity'))]
    heads, batch_rows = base.table_data('batches', batches.order_by('-current_quantity','code')[:6])
    shown = [0,2,3,4]
    heads = [heads[index] for index in shown]
    for entry in batch_rows:
        entry['cells'] = [entry['cells'][index] for index in shown]
        entry['cells'][2]['numeric'] = True
    title = {'owner':'Tổng quan trang trại','manager':'Điều hành khu vực','employee':'Ngày làm việc của bạn'}[member.role]
    return render(request,'farm/dashboard.html',{'page_title':title,'today':today,'alerts':alerts,'finance_metrics':finance,
        'period_label':f'{today.replace(day=1):%d/%m/%Y} – {today:%d/%m/%Y}', 'finance_url':'/reports/?tab=finance&preset=month',
        'batch_count':batches.count(),'quantities':quantities,'area_count':len(area_ids(member)),
        'no_area':member.role!='owner' and not area_ids(member),'onboarding_incomplete':bool(steps and not all(s['done'] for s in steps)),
        'today_logs':base.records(request,'care').filter(created_by=request.user,date__date=today).count(),
        'batch_columns':heads,'batch_rows':batch_rows,'pending':pending[:5],'incidents':incidents[:4],
        'recent_operations':operations.order_by('-created_at')[:5]})


@base.active_farm
def settings_view(request):
    member = request.membership
    groups = []
    def group(title, entries):
        groups.append({'title':title,'links':[{'label':label,'description':description,'url':url,'icon':'chevron'} for label,description,url in entries]})
    if member.role=='owner':
        group('Thông tin chung',[('Thông tin trang trại','Tên, địa chỉ và thông tin liên hệ','/farms/edit/'),
            ('Thêm trang trại','Tạo một cơ sở độc lập','/farms/new/')])
    group('Cấu hình sản xuất',[('Chuồng & khu nuôi','Chuồng, ao và khu sản xuất','/areas/'),('Loài vật nuôi','Phân loại và đơn vị quản lý','/species/'),('Giống vật nuôi','Giống liên kết với từng loài','/breeds/')])

    if can(member,'finance'):
        group('Tài chính',[('Danh mục thu chi','Phân loại tiền thu và tiền chi','/categories/')])
    entries=[('Hồ sơ cá nhân','Thông tin tài khoản của bạn','/accounts/profile/'),('Đổi mật khẩu','Bảo vệ tài khoản đăng nhập','/accounts/password/')]
    if member.role!='employee':
        entries.insert(0,('Nhân sự & phân quyền','Mở danh sách nhân sự','/people/'))
    group('Nhân sự & tài khoản',entries)
    advanced=[]
    if can(member,'configure'): advanced.append(('Biểu mẫu tùy chỉnh','Trường, đơn vị và lịch sử dữ liệu','/fields/'))
    if can(member,'audit'): advanced.append(('Lịch sử hoạt động','Các hoạt động trong phạm vi được xem','/audit/'))
    if member.role=='owner': advanced.insert(1,('Hướng dẫn khởi tạo','Xem lại các bước thiết lập từ dữ liệu thật','/onboarding/'))
    advanced_links=[{'label':label,'description':description,'url':url} for label,description,url in advanced]
    return render(request,'farm/settings.html',{'page_title':'Thiết lập','setting_groups':groups,'advanced_links':advanced_links,'cancel_url':'/'})
