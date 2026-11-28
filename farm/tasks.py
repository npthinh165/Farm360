"""Daily care assignments with farm/area scope and linked stock ledger."""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import CareTask, Membership, Batch, Operation
from .permissions import can, require, scope, area_ids
from .views import active_farm, show_form, record_audit
from .presentation import with_return


def visible_tasks(member):
    qs=scope(CareTask.objects.filter(archived=False),member,'batch__area')
    if member.role=='employee': qs=qs.filter(assignees=member)
    return qs.distinct()


class TaskForm(forms.ModelForm):
    new_assignees=forms.CharField(label='Thêm người thực hiện mới',required=False,widget=forms.Textarea(attrs={'rows':2}),help_text='Mỗi dòng một tên. Người mới được lưu vào Nhân sự dưới dạng hồ sơ nhân viên chưa có tài khoản.')
    class Meta:
        model=CareTask
        fields=['date','batch','title','assignees','note']
        widgets={'date':forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}),'assignees':forms.CheckboxSelectMultiple}
    def __init__(self,*args,member,**kwargs):
        super().__init__(*args,**kwargs)
        self.member=member
        from .batch_history import active
        self.fields['batch'].queryset=active(scope(Batch.objects.filter(closed=False),member))
        if self.instance.pk:
            self.fields['batch'].queryset=scope(Batch.objects.filter(Q(pk=self.instance.batch_id)|Q(pk__in=self.fields['batch'].queryset.values('pk'))),member)
        staff=Membership.objects.filter(farm=member.farm,active=True).filter(Q(user__isnull=True)|Q(user__is_active=True))
        if member.role!='owner': staff=staff.filter(Q(role='owner')|Q(areas__in=area_ids(member))).distinct()
        self.fields['assignees'].queryset=staff
        self.fields['assignees'].required=False
        self.fields['date'].initial=timezone.localdate()
        self.fields['assignees'].label='Người thực hiện'
        if member.role=='owner': self.fields['assignees'].help_text='Nếu giao cho người chưa phụ trách chuồng đã chọn, hệ thống bổ sung chuồng này vào phạm vi của người đó.'
        self.fields['assignees'].label_from_instance=lambda m: f'{m} · {m.get_role_display()}'
    def clean(self):
        data=super().clean(); batch=data.get('batch')
        names=list(dict.fromkeys(n.strip() for n in data.get('new_assignees','').splitlines() if n.strip()))
        if len(names)>30 or any(len(n)>150 for n in names): self.add_error('new_assignees','Tối đa 30 người mới, mỗi tên tối đa 150 ký tự.')
        if not data.get('assignees') and not names: self.add_error('assignees','Chọn ít nhất một người hoặc nhập tên mới.')
        # Farm owner can allocate staff even before assigning areas. Managers remain scoped.
        if batch and data.get('assignees') is not None and self.member.role!='owner':
            if any(batch.area_id not in area_ids(m) for m in data['assignees']): self.add_error('assignees','Chọn người được phân công tại chuồng / ao này.')
        data['new_names']=names
        return data


@active_farm
def listing(request):
    require(request.membership,'care')
    date=timezone.localdate(); raw=request.GET.get('date',str(date))
    from django.utils.dateparse import parse_date
    try: selected=parse_date(raw) or date
    except ValueError: selected=date
    qs=visible_tasks(request.membership).filter(date=selected).select_related('batch__area').prefetch_related('assignees')
    return render(request,'farm/tasks.html',{'page_title':'Công việc chăm sóc','tasks':qs,'selected':selected,'can_assign':request.membership.role!='employee' and can(request.membership,'livestock_write')})


@active_farm
def edit(request,pk=None):
    require(request.membership,'livestock_write')
    if request.membership.role=='employee': raise PermissionDenied
    obj=get_object_or_404(visible_tasks(request.membership),pk=pk) if pk else CareTask(farm=request.membership.farm,created_by=request.user)
    if obj.pk and (obj.completed_at or obj.operations.exists() or obj.logs.exists()):
        raise PermissionDenied('Công việc đã phát sinh nhật ký hoặc giao dịch, không thể sửa phân công.')
    form=TaskForm(request.POST or None,instance=obj,member=request.membership)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            obj=form.save()
            for name in form.cleaned_data['new_names']:
                staff=Membership.objects.create(farm=obj.farm,role='employee',display_name=name)
                staff.areas.add(obj.batch.area);obj.assignees.add(staff)
                record_audit(request.membership,'Tạo hồ sơ nhân sự từ phân công',staff)
            if request.membership.role=='owner':
                for staff in obj.assignees.exclude(role='owner'):
                    if obj.batch.area_id not in area_ids(staff):
                        staff.areas.add(obj.batch.area)
                        record_audit(request.membership,'Phân công thêm chuồng / ao',staff)
            record_audit(request.membership,'Phân công chăm sóc',obj)
        messages.success(request,'Đã giao công việc.');return redirect(f'/care/tasks/?date={obj.date}')
    return show_form(request,form,'Cập nhật công việc' if pk else 'Giao công việc chăm sóc','/care/tasks/')


@active_farm
def detail(request,pk):
    require(request.membership,'care')
    obj=get_object_or_404(visible_tasks(request.membership),pk=pk)
    actions=[]
    if not obj.completed_at:
        if request.membership.role!='employee' and can(request.membership,'livestock_write') and not obj.operations.exists() and not obj.logs.exists(): actions.append({'label':'Sửa phân công','url':f'/care/tasks/{pk}/edit/'})
        if not obj.batch.closed:
            actions += [{'label':'Ghi cho ăn / dùng thuốc','url':with_return(f'/operations/new/stock_out/?care=1&batch={obj.batch_id}&task={pk}',request.path)}, {'label':'Ghi nhật ký khác','url':with_return(f'/care/new/?batch={obj.batch_id}&task={pk}&kind=other',request.path)}]
    from .views import table_data,operation_records,records
    sections=[]
    for resource, title, qs in [('care','Nhật ký thực hiện',records(request,'care').filter(task=obj)),('operations','Vật tư đã ghi',operation_records(request).filter(task=obj))]:
        cols,rows=table_data(resource,qs);sections.append({'title':title,'columns':cols,'rows':rows})
    return render(request,'farm/detail.html',{'page_title':obj.title,'facts':[{'label':'Ngày','value':obj.date.strftime('%d/%m/%Y')},{'label':'Chuồng / ao','value':obj.batch.area},{'label':'Đàn / lứa','value':obj.batch},{'label':'Người thực hiện','value':', '.join(map(str,obj.assignees.all()))},{'label':'Ghi chú','value':obj.note},{'label':'Trạng thái','value':'Hoàn thành' if obj.completed_at else 'Đang thực hiện'}], 'actions':actions,'sections':sections,'delete_url':f'/care/tasks/{pk}/delete/' if can(request.membership,'delete_records') and can(request.membership,'livestock_write') else '', 'delete_label':'Xóa công việc', 'cancel_url':f'/care/tasks/?date={obj.date}','task_complete_url':f'/care/tasks/{pk}/complete/' if not obj.completed_at else ''})


@active_farm
@require_POST
def complete(request,pk):
    require(request.membership,'care')
    with transaction.atomic():
        obj=get_object_or_404(CareTask.objects.select_for_update().filter(pk__in=visible_tasks(request.membership).values("pk")),pk=pk)
        if obj.operations.filter(status__in=['draft','pending','needs_info']).exists():
            messages.error(request,'Còn vật tư chưa được duyệt. Hãy xử lý trước khi hoàn thành.')
        elif not obj.logs.exists(): messages.error(request,'Hãy ghi nhật ký thực hiện trước.')
        elif not obj.completed_at:
            obj.completed_at=timezone.now();obj.save(update_fields=['completed_at']);record_audit(request.membership,'Hoàn thành công việc',obj)
            messages.success(request,'Đã hoàn thành công việc.')
    return redirect(f'/care/tasks/{pk}/')


@active_farm
@require_POST
def delete(request,pk):
    require(request.membership,'delete_records');require(request.membership,'livestock_write')
    with transaction.atomic():
        obj=get_object_or_404(visible_tasks(request.membership),pk=pk)
        target=f'/care/tasks/?date={obj.date}'
        if obj.operations.filter(status__in=['draft','pending','needs_info']).exists():
            messages.error(request,'Công việc còn giao dịch chưa xử lý. Hãy duyệt hoặc hủy các giao dịch trước.')
            return redirect(f'/care/tasks/{pk}/')
        record_audit(request.membership,'Xóa công việc chăm sóc',obj)
        if obj.operations.exists() or obj.logs.exists(): obj.archived=True;obj.save(update_fields=['archived'])
        else: obj.delete()
    messages.success(request,'Đã xóa công việc.')
    return redirect(target)
