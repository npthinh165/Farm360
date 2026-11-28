"""Report tabs share the ledger rows used by Excel; no client-side accounting."""
from collections import defaultdict
from copy import copy
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.utils import timezone

from . import views as base
from .models import Operation
from .permissions import can, require
from .reporting import safe_date

TABS = [('livestock','Chăn nuôi'),('stock','Kho vật tư'),('care','Chăm sóc'),('finance','Tài chính')]


def number_value(value):
    if isinstance(value,(Decimal,int,float)): return Decimal(str(value))
    return Decimal(str(value).replace(' ', '').replace('.', '').replace(',', '.'))


def normalized_request(request):
    query = request.GET.copy()
    today = timezone.localdate()
    preset = query.get('preset', 'month' if not (query.get('from') or query.get('to')) else 'custom')
    if preset != 'custom':
        if preset == 'today':
            start, end = today, today
        elif preset == 'week':
            start, end = today - timedelta(days=6), today
        elif preset == 'previous':
            end = today.replace(day=1) - timedelta(days=1)
            start = end.replace(day=1)
        elif preset == 'month':
            start, end = today.replace(day=1), today
        else:
            raise ValidationError('Khoảng thời gian không hợp lệ.')
        query['from'], query['to'] = start.isoformat(), end.isoformat()
    start, end = safe_date(query.get('from')), safe_date(query.get('to'))
    if any(query.get(key) and not safe_date(query[key]) for key in ('from','to')):
        raise ValidationError('Ngày lọc không hợp lệ. Hãy chọn lại ngày.')
    if start and end and start > end:
        raise ValidationError('Từ ngày phải trước hoặc bằng đến ngày.')
    cloned = copy(request)
    cloned.GET = query
    return cloned, preset, start, end


def bundle(request):
    query_request, preset, start, end = normalized_request(request)
    tab = request.GET.get('tab', 'livestock')
    if tab not in dict(TABS):
        raise ValidationError('Nhóm báo cáo không hợp lệ.')
    if tab == 'finance':
        require(request.membership, 'finance')
    all_reports = base.build_reports(query_request)
    indexes = {'livestock':[0], 'stock':[1], 'care':[2,3], 'finance':[4]}
    reports = [all_reports[i] for i in indexes[tab]]
    rows = reports[0]['rows']
    kpis, chart_groups = [], defaultdict(list)
    if tab == 'finance':
        for row in rows[:3]:
            kpis.append({'label':row['cells'][0]['text'],'value':row['cells'][1]['text'],'unit':'₫'})
        selected = base.filtered(query_request, base.operation_records(query_request).filter(status='approved', kind__in=['income','expense']), 'operations')
        by_day = defaultdict(lambda: {'income':Decimal(0),'expense':Decimal(0)})
        for op in selected:
            day = op.date.replace(day=1) if start and end and (end-start).days>90 else op.date
            amount = Decimal(op.effects.get('finance','0'))
            by_day[day][op.kind] += amount if op.kind == 'income' else -amount
        time_rows = []
        for day, values in sorted(by_day.items()):
            for key, label in [('income','Tiền thu'),('expense','Tiền chi')]:
                chart_groups['Thu chi theo thời gian · VNĐ'].append({'label':day.strftime('%d/%m/%Y')+' · '+label,
                    'value':values[key],'tone':key,'url':'/finance/?'+urlencode({'from':day.isoformat(),'to':day.isoformat()})})
            time_rows.append(base.row('/finance/?'+urlencode({'from':day.isoformat(),'to':day.isoformat()}),
                day.strftime('%d/%m/%Y'),base.number(values['income']),base.number(values['expense']),base.number(values['income']-values['expense'])))
        if time_rows:
            reports.append({'title':'Thu chi theo ngày' if not (start and end and (end-start).days>90) else 'Thu chi theo tháng',
                'columns':base.columns('Ngày / tháng','Tiền thu (VNĐ)','Tiền chi (VNĐ)','Dòng tiền (VNĐ)'), 'rows':time_rows})
    elif tab == 'livestock':
        kpis.append({'label':'Lứa trong phạm vi lọc','value':len(rows),'unit':'lứa'})
        batches = {str(obj.pk):obj for obj in base.records(request,'batches')}
        for row in rows:
            batch = batches.get(row['url'].strip('/').split('/')[-1])
            if batch:
                chart_groups[f'{batch.species.name} · {batch.species.unit} cuối kỳ'].append({'label':str(batch),
                    'value':number_value(row['cells'][-1]['text']),'url':row['url']})
    elif tab in {'stock','care'}:
        kpis.append({'label':'Vật tư trong phạm vi lọc' if tab=='stock' else 'Nhóm đàn / vật tư','value':len(rows),'unit':'nhóm'})
        for row in rows:
            unit_index, value_index = (1,6) if tab=='stock' else (3,2)
            unit = row['cells'][unit_index]['text']
            label = row['cells'][0]['text'] if tab=='stock' else row['cells'][0]['text']+' · '+row['cells'][1]['text']
            chart_groups[f'{"Tồn cuối kỳ" if tab=="stock" else "Thực tế sử dụng"} · {unit}'].append({'label':label,
                'value':number_value(row['cells'][value_index]['text']),'url':row['url']})
    charts = []
    for title, points in chart_groups.items():
        maximum = max((abs(point['value']) for point in points), default=Decimal(0))
        if not maximum:
            continue
        for point in points:
            point['width'] = round(abs(point['value']) / maximum * 100, 2)
            point['display'] = base.number(point['value'])
        charts.append({'title':title,'points':points,'axis_max':base.number(maximum)})
    tabs = []
    for key,label in TABS:
        if key=='finance' and not can(request.membership,'finance'):
            continue
        params = request.GET.copy();params['tab']=key
        tabs.append({'label':label,'url':'/reports/?'+params.urlencode(),'active':key==tab})
    periods = []
    for key,label in [('today','Hôm nay'),('week','7 ngày'),('month','Tháng này'),('previous','Tháng trước'),('custom','Tùy chọn')]:
        params=query_request.GET.copy();params['tab']=tab;params['preset']=key
        if key!='custom':
            params.pop('from',None);params.pop('to',None)
        periods.append({'label':label,'url':'/reports/?'+params.urlencode(),'active':preset==key})
    params=query_request.GET.copy();params['tab']=tab;params['preset']='custom'
    from .screens import filter_context
    context=filter_context(query_request,'reports')
    if preset != 'custom':
        names = {field['name'] for field in base.filter_options(request,'reports')} | {'q'}
        count = sum(bool(value) for key,value in request.GET.items() if key in names and key not in {'from','to'})
        context.update(has_filters=bool(count),filter_count=count)
    if tab=='stock':
        context['filters']=[field for field in context['filters'] if field['name'] in {'area','from','to'}]
    context.update({'page_title':'Báo cáo trang trại','reports':reports,'report_tab':tab,'tabs':tabs,'period_links':periods,
        'kpis':kpis if rows else [],'charts':charts,'cancel_url':'/',
        'period_label':(start.strftime('%d/%m/%Y') if start else 'Từ đầu')+' – '+(end.strftime('%d/%m/%Y') if end else 'hiện tại'),
        'export_url':'/export/reports/?'+params.urlencode() if can(request.membership,'export') else '',
        'reset_url':'/reports/?'+urlencode({'tab':tab}),
        'summary':'Số liệu đã xác nhận trong phạm vi được cấp. Bảng, biểu đồ và Excel dùng cùng kỳ lọc.'})
    return context
