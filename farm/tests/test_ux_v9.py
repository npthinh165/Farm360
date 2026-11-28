from decimal import Decimal
from uuid import uuid4
from django.utils import timezone
from django.test import Client
from farm.models import Operation, CareTask, CareLog, Batch, Membership, Attendance
from farm.services import submit_operation
from .factories import FarmTestCase

class V9Tests(FarmTestCase):
    def login(self,user=None):
        self.client.force_login(user or self.owner)
        s=self.client.session;s['farm_id']=self.farm.pk;s.save()
    def data(self,**kwargs):
        return dict(token=str(uuid4()),date=timezone.localdate().isoformat(),batch=self.batch.pk,**kwargs)
    def post_ok(self,path,data):
        r=self.client.post(path,data);self.assertEqual(r.status_code,302, getattr(r,'context',None) and r.context['form'].errors);return r
    def test_weight_sale_and_idempotency(self):
        self.login();data=self.data(quantity='30',estimated='on',unit='kg',billing_quantity='72.5',unit_price='85000',action='approve_now')
        for i in range(2): self.post_ok('/operations/new/animal_out/',data)
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,70)
        op=Operation.objects.get(kind='animal_out');self.assertEqual(op.amount,Decimal('6162500'))
        income=Operation.objects.get(stock_source=op);self.assertEqual(income.quantity,Decimal('72.5'));self.assertEqual(income.unit,'kg')
        self.assertContains(self.client.get('/finance/'),'6.162.500')
    def test_whole_transfer_to_new_destination(self):
        self.login();self.post_ok('/operations/new/transfer/',self.data(whole_batch='on',target_area=self.other_area.pk,action='approve_now'))
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,0)
        op=Operation.objects.get(kind='transfer');self.assertEqual(op.target_batch.area,self.other_area);self.assertEqual(op.target_batch.current_quantity,100)
    def test_direct_approval_of_another_draft_and_permission(self):
        op=submit_operation(self.operation('loss'),self.employee,submit=False)
        self.login(self.manager);self.assertContains(self.client.get(f'/operations/{op.pk}/'),'Duyệt ngay')
        self.post_ok(f'/operations/{op.pk}/',{'action':'approve'});self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,95)
        self.manager_membership.grants=[];self.manager_membership.save();self.assertNotContains(self.client.get('/operations/new/loss/'),'Lưu và duyệt ngay')
        self.assertEqual(self.client.post('/operations/new/loss/',self.data(quantity='1',action='approve_now')).status_code,403)
    def test_finance_unit_note_and_auto_area(self):
        self.login();r=self.client.get('/finance/new/income/');self.assertNotContains(r,'name="kind"')
        self.post_ok('/finance/new/income/',self.data(category=self.income_category.pk,quantity='3',unit='thùng đặc biệt',unit_price='10000',action='approve_now'))
        op=Operation.objects.get(kind='income');self.assertEqual(op.amount,30000);self.assertEqual(op.area,self.area)
        self.assertContains(self.client.get('/finance/new/income/'),'thùng đặc biệt')
    def test_remove_staff_with_and_without_history(self):
        self.login();m=Membership.objects.create(farm=self.farm,role='manager',display_name='Hồ sơ thử')
        self.post_ok(f'/people/{m.pk}/delete/',{});self.assertFalse(Membership.objects.filter(pk=m.pk).exists())
        Attendance.objects.create(farm=self.farm,member=self.employee_membership,date=timezone.localdate(),updated_by=self.owner)
        self.post_ok(f'/people/{self.employee_membership.pk}/delete/',{});self.employee_membership.refresh_from_db();self.assertFalse(self.employee_membership.active);self.assertEqual(Attendance.objects.count(),1)
        self.assertEqual(self.client.post(f'/people/{self.owner_membership.pk}/delete/',{}).status_code,404)
    def test_task_stock_log_employee_and_completion(self):
        self.login();self.post_ok('/care/tasks/new/',{'batch':self.batch.pk,'title':'Cho ăn hôm nay','date':timezone.localdate().isoformat(),'assignees':[self.employee_membership.pk,self.manager_membership.pk]})
        task=CareTask.objects.get();self.assertEqual(task.assignees.count(),2)
        self.login(self.employee);self.assertContains(self.client.get(f'/care/tasks/{task.pk}/'),'Cho ăn hôm nay')
        self.post_ok(f'/operations/new/stock_out/?care=1&task={task.pk}',self.data(item=self.item.pk,task=task.pk,quantity='10',care_kind='feeding',action='submit'))
        op=Operation.objects.get(kind='stock_out');self.item.refresh_from_db();self.assertEqual(self.item.quantity,200)
        self.login(self.manager);self.post_ok(f'/operations/{op.pk}/',{'action':'approve'});self.item.refresh_from_db();self.assertEqual(self.item.quantity,190)
        log=CareLog.objects.get(task=task);self.assertEqual(log.created_by,self.employee);self.assertEqual(log.stock_issue.item,self.item)
        self.post_ok(f'/care/tasks/{task.pk}/complete/',{});task.refresh_from_db();self.assertIsNotNone(task.completed_at)
    def test_area_no_parent_and_incident_auto_area(self):
        self.login();self.assertNotContains(self.client.get('/areas/new/'),'name="parent"')
        self.post_ok('/incidents/new/',{'batch':self.batch.pk,'title':'Gà có dấu hiệu ốm','severity':'medium','status':'open','affected_quantity':'20'})
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,100)
