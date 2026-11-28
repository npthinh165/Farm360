"""Formatted Excel exports."""
from decimal import Decimal,InvalidOperation
from io import BytesIO
import re
from django.http import HttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.core.exceptions import ValidationError


def numeric(value):
    if isinstance(value,(int,float,Decimal)) and not isinstance(value,bool): return Decimal(str(value))
    text=str(value).strip()
    if not re.fullmatch(r'-?\d+(?:[. \u00a0]\d{3})*(?:,\d+)?',text): return None
    try:return Decimal(text.replace('.','').replace(' ','').replace('\u00a0','').replace(',','.'))
    except InvalidOperation:return None


def table(title,heads,rows,totals=None,money=()):
    return {'title':title,'headers':heads,'data':rows,'totals':totals or {},'money':set(money)}


def datasets(request, resource, reports):
    from . import views as v
    from .models import Operation
    from .permissions import require
    if resource=='payroll':
        from .payroll import pay_qs,month_param,totals
        require(request.membership,'payroll')
        month=month_param(request.GET.get('month')); rows=[]
        for p in pay_qs(request).filter(month=month):
            if not p.paid_at: totals(p)
            rows.append([str(p.member),p.days,p.overtime,p.rate,p.bonus,p.allowance,p.advance,p.deduction,p.net,'Đã trả lương' if p.paid_at else 'Chưa thanh toán'])
        return [table('Bảng lương '+month.strftime('%m/%Y'),['Nhân viên','Ngày công','Giờ tăng ca','Đơn giá / lương tháng','Thưởng','Phụ cấp','Tạm ứng','Khấu trừ','Tổng thực nhận','Trạng thái'],rows,{i:sum((r[i] for r in rows),Decimal(0)) for i in (1,2,4,5,6,7,8)},range(3,9))]
    if resource=='finance':
        qs=v.filtered(request,v.operation_records(request).filter(kind__in=['income','expense']),'operations'); rows=[]
        for op in qs:
            amount=Decimal(op.effects.get('finance','0')) if op.status=='approved' else Decimal(0)
            rows.append([op.date.strftime('%d/%m/%Y'),op.get_kind_display(),str(op.category or '—'),op.description,str(op.area),op.amount,amount if op.kind=='income' else Decimal(0),-amount if op.kind=='expense' else Decimal(0),op.get_status_display()])
        return [table('Sổ thu chi',['Ngày','Loại','Danh mục','Ghi chú','Chuồng / ao / khu','Giá trị phiếu','Tiền thu đã duyệt','Tiền chi đã duyệt','Trạng thái'],rows,{i:sum((r[i] for r in rows),Decimal(0)) for i in (6,7)},(5,6,7))]
    if resource=='inventory':
        qs=v.filtered(request,v.records(request,'inventory'),'inventory'); rows=[[o.name,o.area.name,o.get_category_display(),o.unit,o.quantity,o.min_quantity,'Đang dùng' if o.active else 'Ngừng sử dụng',o.note] for o in qs]
        groups={}
        for r in rows:groups[r[3]]=groups.get(r[3],Decimal(0))+r[4]
        return [table('Tồn kho vật tư',['Vật tư','Chuồng / ao / khu','Nhóm','Đơn vị','Tồn kho','Tồn tối thiểu','Trạng thái','Ghi chú'],rows,{4:'; '.join(f'{n:,} {u}' for u,n in groups.items())})]
    if resource=='batches':
        from .batch_history import listing, history_requested, is_history
        qs=v.filtered(request,listing(request,v.records(request,'batches')),'batches'); ended=history_requested(request)
        qs=qs.order_by('-history_date','-pk') if ended else qs.order_by('-pk')
        rows=[[o.name,o.species.name,str(o.breed or '—'),o.area.name,o.current_quantity,o.species.unit,'Đã kết thúc' if is_history(o) else 'Đang nuôi',v.display_value(o.last_sale or o.last_close)] for o in qs]
        groups={}
        for r in rows:groups[r[5]]=groups.get(r[5],Decimal(0))+r[4]
        return [table('Đàn đã kết thúc' if ended else 'Danh sách vật nuôi',['Đàn / lứa','Loài','Giống','Chuồng / ao / khu','Số lượng','Đơn vị','Trạng thái','Ngày bán cuối / kết thúc'],rows,{4:'; '.join(f'{n:,} {u}' for u,n in groups.items())})]
    output=[]
    for report in reports:
        heads=[c['label'] for c in report['columns']]; rows=[[str(c['text']) for c in row['cells']] for row in report['rows']]
        money={i for i,h in enumerate(heads) if 'VNĐ' in h or 'Số tiền' in h}; total={}
        for row in rows:
            for i,h in enumerate(heads):
                if i and ('VNĐ' in h or h in ('Đầu kỳ','Nhập / ban đầu','Xuất đàn','Hao hụt','Chuyển đến','Chuyển đi','Cuối kỳ','Nhập kho','Xuất kho','Điều chỉnh','Tổng đã dùng','Thực tế dùng')):
                    n=numeric(row[i]);
                    if n is not None:row[i]=n
        if report['title'].startswith('Thu chi theo '):
            total={i:sum((r[i] for r in rows if isinstance(r[i],Decimal)),Decimal(0)) for i in money}
        elif report['title']=='Biến động vật nuôi':
            total={i:sum((r[i] for r in rows if isinstance(r[i],Decimal)),Decimal(0)) for i in range(1,len(heads))}
        elif report['title'] in {'Nhập — xuất — tồn kho','Tổng vật tư đã sử dụng','Vật tư thực tế sử dụng'}:
            unit_index=heads.index('Đơn vị'); qty_indexes=[i for i in range(len(heads)) if heads[i] in {'Đầu kỳ','Nhập kho','Xuất kho','Điều chỉnh','Cuối kỳ','Tổng đã dùng','Thực tế dùng'}]
            for i in qty_indexes:
                groups={}
                for r in rows:
                    if isinstance(r[i],Decimal): groups[r[unit_index]]=groups.get(r[unit_index],Decimal(0))+r[i]
                total[i]='; '.join(f'{n:,.3f}'.rstrip('0').rstrip('.')+' '+u for u,n in groups.items())
        # Overlapping finance KPIs cannot be summed blindly.
        output.append(table(report['title'],heads,rows,total,money))
    return output


def excel(farm, data):
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.page import PageMargins
    wb=Workbook();wb.remove(wb.active)
    edge=Side(style='thin',color='CCDAD0'); border=Border(left=edge,right=edge,top=edge,bottom=edge)
    for idx,t in enumerate(data,1):
        ws=wb.create_sheet(f'{idx:02d} '+re.sub(r'[\\/*?:\[\]]',' ',t['title'])[:26]);n=len(t['headers'])
        for r,text in [(1,farm),(2,t['title']),(3,'Xuất lúc: '+timezone.localtime().strftime('%d/%m/%Y %H:%M'))]:
            if n>1:ws.merge_cells(start_row=r,start_column=1,end_row=r,end_column=n)
            c=ws.cell(r,1,text);c.data_type='s';c.font=Font(name='Calibri',size=16 if r==1 else 12,bold=r<3,color='245A3C');ws.row_dimensions[r].height=24
        ws.append([]);ws.append(t['headers']);last=5
        for row in t['data']:
            ws.append([float(v) if isinstance(v,Decimal) else v for v in row]);last+=1
        total=['Tổng cộng']+['']*(n-1)
        if not t['totals'] and n>1:total[1]=f'{len(t["data"])} bản ghi (không cộng khác đơn vị)'
        for i,v in t['totals'].items():total[i]=float(v) if isinstance(v,Decimal) else v
        ws.append(total);last+=1
        for row in ws.iter_rows(min_row=5,max_row=last,max_col=n):
            for c in row:
                if isinstance(c.value,str):c.data_type='s' # prevent formula injection
                c.border=border;c.alignment=Alignment(vertical='center',wrap_text=True)
                c.font=Font(name='Calibri',size=11,bold=c.row in (5,last),color='FFFFFF' if c.row==5 else '203B2C')
                if c.row==5:c.fill=PatternFill('solid',fgColor='245A3C')
                elif c.row==last:c.fill=PatternFill('solid',fgColor='DCEDE0')
                elif c.row%2==0:c.fill=PatternFill('solid',fgColor='F4F8F4')
                if isinstance(c.value,(float,int)):c.number_format=('#,##0" đ"' if c.value==int(c.value) else '#,##0.00" đ"') if c.column-1 in t['money'] else ('#,##0' if c.value==int(c.value) else '#,##0.###')
        for col in range(1,n+1):
            w=max([len(str(ws.cell(r,col).value or '')) for r in range(5,last+1)]+[12]);ws.column_dimensions[get_column_letter(col)].width=min(60,w+4)
        for r in range(5,last+1):
            import math
            lines=max(math.ceil(len(str(ws.cell(r,c).value or ''))/max(1,ws.column_dimensions[get_column_letter(c)].width-3)) for c in range(1,n+1));ws.row_dimensions[r].height=max(23,15*lines+8)
        ws.freeze_panes='B6';ws.auto_filter.ref=f'A5:{get_column_letter(n)}{last-1}';ws.sheet_view.showGridLines=False;ws.print_title_rows='1:5';ws.sheet_properties.pageSetUpPr.fitToPage=True;ws.page_setup.orientation='landscape';ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
    out=BytesIO();wb.save(out);return out.getvalue()



EXPORT_NAMES = {
    'batches': 'Danh sách đàn vật nuôi', 'inventory': 'Tồn kho vật tư',
    'stock': 'Lịch sử nhập xuất kho', 'finance': 'Sổ thu chi',
    'reports': 'Báo cáo trang trại', 'payroll': 'Bảng lương',
    'people': 'Danh sách nhân sự', 'care': 'Nhật ký chăm sóc',
    'operations': 'Lịch sử nhập xuất đàn', 'incidents': 'Theo dõi sự cố',
    'audit': 'Lịch sử hoạt động', 'areas': 'Danh sách khu vực và khu nuôi',
    'species': 'Danh mục loài', 'breeds': 'Danh mục giống',
    'categories': 'Danh mục thu chi', 'fields': 'Biểu mẫu tùy chỉnh',
}


def export_filename(request, resource):
    label = EXPORT_NAMES.get(resource, 'Báo cáo trang trại')
    if resource == 'batches':
        from .batch_history import history_requested
        if history_requested(request):
            label = 'Danh sách đàn đã kết thúc'
    elif resource == 'operations' and request.GET.get('group') == 'stock':
        label = EXPORT_NAMES['stock']
    elif resource == 'reports':
        label = {'livestock': 'Báo cáo chăn nuôi', 'stock': 'Báo cáo kho vật tư',
                 'care': 'Báo cáo chăm sóc', 'finance': 'Báo cáo tài chính'}.get(request.GET.get('tab'), label)
    return f'{label} - {timezone.localdate():%d-%m-%Y}.xlsx'


def response(request,resource,reports,fmt='xlsx'):
    if fmt != 'xlsx': raise ValidationError('Chỉ hỗ trợ Excel (.xlsx).')
    raw=excel(request.membership.farm.name,datasets(request,resource,reports))
    result=HttpResponse(raw,content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    result['Content-Disposition']=content_disposition_header(True, export_filename(request, resource))
    result['Cache-Control']='private, no-store'
    return result
