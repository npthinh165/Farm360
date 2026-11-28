"""Farm/area-scoped attendance and monthly payroll, atomic payment into existing ledger."""
from datetime import date, timedelta
from calendar import monthrange
from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING
from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import Attendance, Payroll, Membership, Area, Operation, FinanceCategory, Farm
from .permissions import require, can, area_ids, scope
from .views import active_farm, record_audit, show_form, form_error, number
from .services import submit_operation, review_operation


def staff(request, active=False):
    m=request.membership
    qs=Membership.objects.filter(farm=m.farm).exclude(role='owner').select_related('user')
    if m.role!='owner': qs=qs.filter(areas__in=area_ids(m)).distinct()
    return qs.filter(active=True).filter(Q(user__isnull=True)|Q(user__is_active=True)) if active else qs


def day_param(value, fallback):
    try:
        d=date.fromisoformat(value)
        return d if 1900<=d.year<=2100 else fallback
    except (TypeError,ValueError): return fallback


def month_param(value):
    return day_param((value or '')+'-01',timezone.localdate().replace(day=1))


def pay_qs(request):
    return scope(Payroll.objects.filter(member__in=staff(request)).select_related('member__user','area','payment'),request.membership)


def totals(obj):
    logs=Attendance.objects.filter(farm=obj.farm,member=obj.member,date__year=obj.month.year,date__month=obj.month.month)
    days=sum(({'full':Decimal(1),'half':Decimal('.5'),'leave':Decimal(0),'absent':Decimal(0)}[a.status] for a in logs),Decimal(0))
    overtime=sum((a.overtime for a in logs),Decimal(0))
    base=days*obj.rate if obj.method=='daily' else days*obj.rate/obj.standard_days
    net=base+overtime*obj.overtime_rate+obj.bonus+obj.allowance-obj.advance-obj.deduction
    if net<0: raise ValidationError('Tạm ứng và khấu trừ vượt tổng lương. Hãy kiểm tra lại.')
    obj.days,obj.overtime,obj.net=days,overtime,net.quantize(Decimal('1'),rounding=ROUND_CEILING)
    obj.full_clean()
    return obj


@active_farm
def attendance(request):
    require(request.membership,'attendance')
    today=timezone.localdate(); selected=day_param(request.GET.get('date'),today)
    mode=request.GET.get('period','week')
    if mode=='month': start=selected.replace(day=1); end=start.replace(day=monthrange(start.year,start.month)[1])
    elif mode=='day': start=end=selected
    else: mode='week'; start=selected-timedelta(days=selected.weekday()); end=start+timedelta(days=6)
    dates=[start+timedelta(days=i) for i in range((end-start).days+1)]
    employees=staff(request,True).order_by('user__first_name','pk')
    logs={(a.member_id,a.date):a for a in Attendance.objects.filter(farm=request.membership.farm,member__in=employees,date__range=(start,end))}
    rows=[{'member':m,'cells':[{'date':d,'record':logs.get((m.pk,d)), 'future':d>today} for d in dates]} for m in employees]
    return render(request,'farm/attendance.html',{'page_title':'Chấm công','rows':rows,'dates':dates,'selected':selected,'mode':mode,'today':today,'can_payroll':can(request.membership,'payroll')})


class AttendanceForm(forms.ModelForm):
    class Meta:
        model=Attendance
        fields=['status','overtime','note']
        widgets={'status':forms.RadioSelect}


@active_farm
def attendance_edit(request,pk,day):
    require(request.membership,'attendance')
    m=get_object_or_404(staff(request,True),pk=pk)
    d=day_param(day,None)
    if not d or d>timezone.localdate(): raise PermissionDenied('Ngày chấm công không hợp lệ.')
    obj=Attendance.objects.filter(farm=m.farm,member=m,date=d).first() or Attendance(farm=m.farm,member=m,date=d,updated_by=request.user)
    form=AttendanceForm(request.POST or None,instance=obj)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                Farm.objects.select_for_update().get(pk=m.farm_id)
                if Payroll.objects.filter(member=m,month=d.replace(day=1),paid_at__isnull=False).exists(): raise ValidationError('Tháng này đã trả lương, không sửa chấm công.')
                saved=form.save(commit=False); saved.updated_by=request.user; saved.full_clean(); saved.save()
                record_audit(request.membership,'Chấm công',saved)
            messages.success(request,'Đã lưu chấm công.')
            return redirect('/people/attendance/?date='+d.isoformat())
        except (ValidationError,IntegrityError) as e: form_error(form,e if isinstance(e,ValidationError) else ValidationError('Dữ liệu vừa thay đổi; tải lại trang.'))
    form.delete_url=f'/people/attendance/{pk}/{d}/delete/' if obj.pk and can(request.membership,'delete_records') and not Payroll.objects.filter(member=m,month=d.replace(day=1),paid_at__isnull=False).exists() else ''
    return show_form(request,form,f'Chấm công · {m} · {d:%d/%m/%Y}', '/people/attendance/?date='+d.isoformat())


class PayrollForm(forms.ModelForm):
    class Meta:
        model=Payroll
        fields=['member','month','area','method','rate','standard_days','overtime_rate','bonus','allowance','advance','deduction']
        widgets={'month':forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'})}
    def __init__(self,*args,request,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['member'].queryset=staff(request,True)
        self.fields['area'].queryset=scope(Area.objects.filter(active=True),request.membership,'pk')
        self.fields['month'].help_text='Chọn ngày đầu tháng (ví dụ 01/11/2026).'
        self.fields['standard_days'].help_text='Dùng cho lương tháng; lương ngày không cần quy đổi.'
        if self.instance.pk:
            self.fields['member'].disabled=True; self.fields['month'].disabled=True


@active_farm
def listing(request):
    require(request.membership,'payroll')
    month=month_param(request.GET.get('month'))
    qs=pay_qs(request).filter(month=month)
    rows=[]
    for obj in qs:
        if not obj.paid_at:
            try: totals(obj)
            except ValidationError as exc: obj.calc_error=' '.join(exc.messages)
        rows.append(obj)
    return render(request,'farm/payroll.html',{'page_title':'Bảng lương','rows':rows,'month':month,'can_pay':can(request.membership,'finance'),'can_delete':can(request.membership,'delete_records'),'can_attendance':can(request.membership,'attendance'),'export_url':'/export/payroll/?month='+month.strftime('%Y-%m') if can(request.membership,'export') else ''})


@active_farm
def edit(request,pk=None):
    require(request.membership,'payroll')
    obj=get_object_or_404(pay_qs(request),pk=pk) if pk else Payroll(farm=request.membership.farm,month=month_param(request.GET.get('month')))
    if obj.paid_at: raise PermissionDenied('Bảng lương đã thanh toán, không thể sửa.')
    form=PayrollForm(request.POST or None,instance=obj,request=request)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                Farm.objects.select_for_update().get(pk=request.membership.farm_id)
                if pk and Payroll.objects.filter(pk=pk,paid_at__isnull=False).exists(): raise ValidationError('Bảng lương đã thanh toán.')
                obj=totals(form.save(commit=False)); obj.save(); record_audit(request.membership,'Lập bảng lương',obj)
            messages.success(request,'Đã tính và lưu bảng lương.')
            return redirect('/people/payroll/?month='+obj.month.strftime('%Y-%m'))
        except (ValidationError,IntegrityError) as e: form_error(form,e if isinstance(e,ValidationError) else ValidationError('Nhân viên đã có bảng lương tháng này.'))
    return show_form(request,form,'Tính lương nhân viên','/people/payroll/',help_text='Đủ công = 1; nửa công = 0,5. Nghỉ phép và nghỉ không phép = 0 công theo mặc định. Thưởng/phụ cấp có thể bù ngày nghỉ có lương. Lương tháng chia số công chuẩn rồi nhân công thực tế.')


@active_farm
@require_POST
def pay(request,pk):
    require(request.membership,'payroll'); require(request.membership,'finance')
    try:
        with transaction.atomic():
            Farm.objects.select_for_update().get(pk=request.membership.farm_id)
            obj=get_object_or_404(pay_qs(request).select_for_update(of=('self',)),pk=pk)
            if obj.paid_at: return redirect('/people/payroll/?month='+obj.month.strftime('%Y-%m'))
            if obj.month>timezone.localdate().replace(day=1): raise ValidationError('Không trả lương cho tháng tương lai.')
            obj=totals(obj)
            if obj.net:
                category,_=FinanceCategory.objects.get_or_create(farm=obj.farm,kind='expense',name='Nhân công')
                if not category.active: category=FinanceCategory.objects.filter(farm=obj.farm,kind='expense',name='Chi lương',active=True).first()
                op=Operation(farm=obj.farm,area=obj.area,kind='expense',category=category,amount=obj.net,date=timezone.localdate(),description=f'Trả lương {obj.member} · {obj.month:%m/%Y}',counterparty=str(obj.member),created_by=request.user)
                op=submit_operation(op,request.user); obj.payment=review_operation(op,request.user,'approve')
            obj.paid_at=timezone.now(); obj.save(); record_audit(request.membership,'Trả lương',obj)
        messages.success(request,'Đã trả lương và ghi chi tương ứng vào Thu chi.')
    except ValidationError as e: messages.error(request,' '.join(e.messages))
    return redirect('/people/payroll/?month='+obj.month.strftime('%Y-%m'))


@active_farm
@require_POST
def delete_payroll(request,pk):
    require(request.membership,'delete_records');require(request.membership,'payroll')
    with transaction.atomic():
        Farm.objects.select_for_update().get(pk=request.membership.farm_id)
        obj=get_object_or_404(pay_qs(request),pk=pk);target='/people/payroll/?month='+obj.month.strftime('%Y-%m')
        if obj.paid_at: messages.error(request,'Bảng lương đã thanh toán, không thể xóa độc lập.')
        else: record_audit(request.membership,'Xóa bảng lương',obj);obj.delete();messages.success(request,'Đã xóa bảng lương.')
    return redirect(target)


@active_farm
@require_POST
def delete_attendance(request,pk,day):
    require(request.membership,'delete_records');require(request.membership,'attendance')
    member=get_object_or_404(staff(request),pk=pk);d=day_param(day,None)
    if d is None: raise PermissionDenied('Ngày chấm công không hợp lệ.')
    with transaction.atomic():
        Farm.objects.select_for_update().get(pk=request.membership.farm_id)
        obj=get_object_or_404(Attendance.objects.filter(farm=request.membership.farm,member=member,date=d))
        if Payroll.objects.filter(member=member,month=d.replace(day=1),paid_at__isnull=False).exists(): messages.error(request,'Tháng đã trả lương, không xóa chấm công.')
        else: record_audit(request.membership,'Xóa chấm công',obj);obj.delete();messages.success(request,'Đã xóa ngày công.')
    return redirect('/people/attendance/?date='+d.isoformat())
