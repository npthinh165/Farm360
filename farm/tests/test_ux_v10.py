from decimal import Decimal
from datetime import timedelta
from html.parser import HTMLParser
from django.test import Client
from django.utils import timezone
from django.urls import resolve
from farm.models import Area,Batch,Membership,InventoryItem,Operation,CareLog,CareTask,CustomField,Attendance,Payroll
from farm.services import submit_operation,review_operation
from .factories import FarmTestCase

class Inputs(HTMLParser):
    def __init__(self,html):
        super().__init__();self.inputs=[];self.feed(html)
    def handle_starttag(self,tag,attrs):
        if tag=='input': self.inputs.append(dict(attrs))
    def value(self,name):
        return next(i['value'] for i in self.inputs if i.get('name')==name)

class V10Tests(FarmTestCase):
    def login(self,user=None):
        self.client.force_login(user or self.owner)
        s=self.client.session;s['farm_id']=self.farm.pk;s.save()
    def post(self,path,data,client=None):
        r=(client or self.client).post(path,data)
        self.assertEqual(r.status_code,302, getattr(r,'context',None) and getattr(r.context.get('form'),'errors',None))
        return r
    def form_post(self,path,data,client=None):
        client=client or self.client
        r=client.get(path);self.assertEqual(r.status_code,200)
        inputs=Inputs(r.content.decode()); d={i['name']:i.get('value','') for i in inputs.inputs if i.get('type')=='hidden' and i.get('name') in {'token','purchase_token','usage_token','return_to','_farm_context','csrfmiddlewaretoken'}}
        d.update(data)
        return self.post(path,d,client)
    def test_back_links(self):
        self.login();self.assertEqual(self.client.get('/farms/new/').context['back_url'],'/settings/')
        self.assertEqual(self.client.get('/areas/new/?return_to=/livestock/').context['back_url'],'/livestock/')
        self.assertEqual(self.client.get('/areas/new/').context['back_url'],'/areas/')
    def test_rendered_hidden_tokens_and_csrf_real_forms(self):
        c=Client(enforce_csrf_checks=True);c.force_login(self.owner)
        today=timezone.localdate().isoformat()
        for path,d in [('/finance/new/income/',{'batch':self.batch.pk,'category':self.income_category.pk,'amount':'1234567','date':today,'action':'approve_now'}),('/operations/new/transfer/',{'batch':self.batch.pk,'target_area':self.other_area.pk,'quantity':'3','date':today,'action':'approve_now'}),('/operations/new/stock_in/',{'item':self.item.pk,'quantity':'4','unit_price':'1000','date':today,'action':'approve_now','auto_finance':'on'}),('/operations/new/stock_out/',{'item':self.item.pk,'quantity':'2','date':today,'action':'approve_now'})]:
            with self.subTest(path=path):
                r=c.get(path);self.assertContains(r,'name="token"');self.form_post(path,d,c)
        self.batch.refresh_from_db();self.item.refresh_from_db();self.assertEqual(self.batch.current_quantity,97);self.assertEqual(self.item.quantity,202)
        self.assertEqual(Operation.objects.filter(status='approved').count(),5)
    def test_rendered_draft_submit_and_review(self):
        self.login(self.employee);today=timezone.localdate().isoformat()
        self.form_post('/operations/new/stock_out/',{'item':self.item.pk,'quantity':'3','date':today,'action':'draft'})
        op=Operation.objects.get();self.assertEqual(op.status,'draft');self.post(f'/operations/{op.pk}/',{'action':'submit'})
        self.login(self.manager);self.post(f'/operations/{op.pk}/',{'action':'approve'});self.item.refresh_from_db();self.assertEqual(self.item.quantity,197)
    def test_batch_date_can_correct_but_not_after_event(self):
        self.login();path=f'/batches/{self.batch.pk}/edit/';r=self.client.get(path);self.assertFalse(r.context['form'].fields['start_date'].disabled)
        earlier=timezone.localdate()-timedelta(days=10)
        d={'name':self.batch.name,'breed':self.breed.pk,'start_date':earlier}
        self.post(path,d);self.batch.refresh_from_db();self.assertEqual(self.batch.start_date,earlier)
        op=submit_operation(self.operation(),self.employee);review_operation(op,self.owner,'approve')
        d['start_date']=timezone.localdate()+timedelta(days=1)
        r=self.client.post(path,d);self.assertEqual(r.status_code,200);self.assertIn('start_date',r.context['form'].errors)
        self.batch.refresh_from_db();self.assertEqual(self.batch.start_date,earlier)
    def test_assignment_owner_managers_new_person_and_scope(self):
        self.login();p='/care/tasks/new/';r=self.client.get(p);self.assertContains(r,'name="assignees"');self.assertIn(self.owner_membership,r.context['form'].fields['assignees'].queryset)
        extra=Membership.objects.create(farm=self.farm,role='employee',display_name='Chưa phân công')
        self.post(p,{'batch':self.batch.pk,'date':timezone.localdate(),'title':'Cho ăn','assignees':[self.owner_membership.pk,self.manager_membership.pk,extra.pk],'new_assignees':'Người mới A\nNgười mới B'})
        task=CareTask.objects.get();self.assertEqual(task.assignees.count(),5);self.assertTrue(extra.areas.filter(pk=self.area.pk).exists());self.assertTrue(Membership.objects.filter(farm=self.farm,display_name='Người mới A',user__isnull=True).exists())
        self.login(self.manager);r=self.client.post(p,{'batch':self.outside_batch.pk,'date':timezone.localdate(),'title':'Sai phạm vi','new_assignees':'Không được tạo'});self.assertEqual(r.status_code,200);self.assertFalse(Membership.objects.filter(display_name='Không được tạo').exists())
    def test_care_direct_deduction_and_timestamp(self):
        self.login();path=f'/care/new/?batch={self.batch.pk}&kind=feeding';r=self.client.get(path)
        self.assertNotContains(r,'Chọn phiếu cấp phát');self.assertContains(r,'name="usage_token"')
        date=timezone.localtime().replace(hour=7,minute=30,second=0,microsecond=0)
        d={'batch':self.batch.pk,'kind':'feeding','item':self.item.pk,'quantity':'15','date':date.strftime('%Y-%m-%dT%H:%M'),'note':'Cho ăn'}
        self.form_post(path,d);self.item.refresh_from_db();self.assertEqual(self.item.quantity,185)
        log=CareLog.objects.get();self.assertEqual(log.date,date);self.assertEqual(log.stock_issue.item,self.item)
        self.post(f'/care/{log.pk}/delete/',{});self.item.refresh_from_db();self.assertEqual(self.item.quantity,200);self.assertFalse(CareLog.objects.exists())
    def test_employee_care_pending_then_approved_once(self):
        self.login(self.employee);p=f'/care/new/?batch={self.batch.pk}&kind=feeding';dt=timezone.localtime().strftime('%Y-%m-%dT%H:%M')
        self.form_post(p,{'batch':self.batch.pk,'kind':'feeding','item':self.item.pk,'quantity':'5','date':dt})
        op=Operation.objects.get();self.assertEqual(op.status,'pending');self.assertFalse(CareLog.objects.exists());self.item.refresh_from_db();self.assertEqual(self.item.quantity,200)
        self.login(self.manager);self.post(f'/operations/{op.pk}/',{'action':'approve'});self.item.refresh_from_db();self.assertEqual(self.item.quantity,195);self.assertEqual(CareLog.objects.count(),1)
    def test_delete_approved_stock_and_linked_finance_atomic(self):
        self.login();today=timezone.localdate().isoformat();self.form_post('/operations/new/stock_in/',{'item':self.item.pk,'date':today,'quantity':'10','unit_price':'10000','auto_finance':'on','action':'approve_now'})
        op=Operation.objects.get(kind='stock_in');self.item.refresh_from_db();self.assertEqual(self.item.quantity,210)
        self.post(f'/operations/{op.pk}/delete/',{});self.item.refresh_from_db();self.assertEqual(self.item.quantity,200)
        self.assertEqual(Operation.objects.filter(correction_of__isnull=False,status='approved').count(),2)
    def test_delete_permission_and_unused_batch_field(self):
        self.login(self.manager);p=f'/batches/{self.target.pk}/delete/';self.assertEqual(self.client.post(p).status_code,403);self.assertTrue(Batch.objects.filter(pk=self.target.pk).exists())
        self.manager_membership.grants+=['delete_records'];self.manager_membership.save();self.post(p,{});self.assertFalse(Batch.objects.filter(pk=self.target.pk).exists())
        self.login();field=CustomField.objects.create(farm=self.farm,key='test_remove',label='Thử xóa',target='batch');self.post(f'/fields/{field.pk}/delete/',{});self.assertFalse(CustomField.objects.filter(pk=field.pk).exists())
    def test_delete_unpaid_payroll_attendance(self):
        self.login();today=timezone.localdate();att=Attendance.objects.create(farm=self.farm,member=self.employee_membership,date=today,updated_by=self.owner)
        p=Payroll.objects.create(farm=self.farm,member=self.employee_membership,month=today.replace(day=1),area=self.area)
        self.post(f'/people/payroll/{p.pk}/delete/',{});self.assertFalse(Payroll.objects.exists())
        self.post(f'/people/attendance/{self.employee_membership.pk}/{today}/delete/',{});self.assertFalse(Attendance.objects.exists())
