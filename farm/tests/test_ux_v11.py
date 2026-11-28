from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from uuid import uuid4
from django.core.management import call_command
from django.test import TestCase, Client
from django.utils import timezone
from django.contrib.auth import get_user_model
from openpyxl import load_workbook
from farm.management.commands.seed_demo import DEMO_NAME, DEMO_PASSWORD, ACCOUNTS
from farm.models import Batch, Operation, InventoryItem, CareLog, CareTask, Membership, Payroll, Farm, Area, FinanceCategory
from farm.batch_history import active, history
from farm.permissions import can
from .test_ux_v10 import Inputs

class DemoV11Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo',password=DEMO_PASSWORD,stdout=StringIO())
        cls.farm=Farm.objects.get(name=DEMO_NAME)
        cls.today=timezone.localdate()

    def login(self,username='demo_owner'):
        c=Client(enforce_csrf_checks=True)
        r=c.get('/accounts/login/')
        token=Inputs(r.content.decode()).value('csrfmiddlewaretoken')
        r=c.post('/accounts/login/',{'username':username,'password':DEMO_PASSWORD,'csrfmiddlewaretoken':token,'login_method':'account'})
        self.assertEqual(r.status_code,302)
        return c

    def form_post(self,c,path,data,expected=302):
        r=c.get(path);self.assertEqual(r.status_code,200,path)
        values={i['name']:i.get('value','') for i in Inputs(r.content.decode()).inputs if i.get('type')=='hidden' and i.get('name')}
        values.update(data)
        r=c.post(path,values);self.assertEqual(r.status_code,expected, (path, getattr(r.context and r.context.get('form'),'errors',None)))
        return r

    def batch(self,code):return Batch.objects.get(farm=self.farm,code=code)
    def item(self,code):return InventoryItem.objects.get(farm=self.farm,code=code)

    def test_seed_balances_and_idempotent(self):
        self.assertEqual(active(Batch.objects.filter(farm=self.farm)).count(),5)
        self.assertEqual(history(Batch.objects.filter(farm=self.farm)).count(),2)
        self.assertEqual(self.batch('GA-01').current_quantity,22375)
        self.assertEqual(self.item('CAM').quantity,49750)
        self.assertEqual(self.item('BAO').quantity,1177)
        fixed=Operation.objects.get(farm=self.farm,kind='animal_out',sale_method='fixed')
        self.assertEqual(fixed.amount,358000000)
        self.assertEqual(fixed.financial_entries.get().amount,fixed.amount)
        self.assertEqual(fixed.financial_entries.get().unit,'lô')
        self.assertEqual(Payroll.objects.filter(farm=self.farm,paid_at__isnull=False).count(),5)
        n=Operation.objects.count();call_command('seed_demo',password='Different!Demo1234',stdout=StringIO());self.assertEqual(Operation.objects.count(),n)
        for username,_,_,_ in ACCOUNTS:self.assertTrue(get_user_model().objects.get(username=username).check_password(DEMO_PASSWORD))

    def test_history_filters_export_and_lifecycle(self):
        c=self.login();b=self.batch('GA-OLD');r=c.get('/batches/')
        self.assertNotContains(r,b.name);self.assertContains(r,self.batch('GA-01').name)
        r=c.get('/batches/?tab=history');self.assertContains(r,b.name);self.assertNotContains(r,self.batch('GA-01').name)
        self.assertContains(c.get('/batches/?tab=history&area='+str(b.area_id)),b.name)
        date=self.today-timedelta(days=10);r=c.get(f'/batches/?tab=history&from={date}&to={date}');self.assertEqual([x['cells'][0]['text'] for x in r.context['rows']],[b.name])
        r=c.get(f'/batches/{b.pk}/?return_to=/batches/%3Ftab%3Dhistory');self.assertContains(r,'Thu chi theo đàn / lứa');self.assertContains(r,'Lịch sử báo ốm');self.assertContains(r,'Nhật ký chăm sóc');self.assertContains(r,'755.250.000');self.assertEqual(r.context['cancel_url'],'/batches/?tab=history')
        for path,exists in [('/export/batches/',False),('/export/batches/?tab=history',True)]:
            r=c.get(path);self.assertEqual(r.status_code,200);wb=load_workbook(BytesIO(r.content));names=[x[0] for x in wb.active.values];self.assertEqual(b.name in names,exists)
        employee=self.login('demo_employee');self.assertNotContains(employee.get(f'/batches/{b.pk}/'),'755.250.000');self.assertEqual(employee.get('/finance/').status_code,403)
        self.assertEqual(employee.get(f'/batches/{self.batch("CA-OLD").pk}/').status_code,404)

    def test_fixed_whole_sale_from_html_and_reverse(self):
        c=self.login();b=self.batch('GA-02');initial=b.current_quantity
        r=self.form_post(c,f'/operations/new/animal_out/?batch={b.pk}&modal=1',{'date':str(self.today),'batch':b.pk,'whole_batch':'on','sale_method':'fixed','amount':'123456789','action':'approve_now'})
        op=Operation.objects.filter(batch=b,kind='animal_out',sale_method='fixed').get();b.refresh_from_db()
        self.assertEqual(op.quantity,initial);self.assertEqual(b.current_quantity,0);self.assertEqual(op.amount,123456789);self.assertEqual(op.unit_price,0)
        self.assertEqual(op.financial_entries.get().amount,op.amount)
        self.assertNotContains(c.get('/batches/'),b.name);self.assertContains(c.get('/batches/?tab=history'),b.name)
        token=c.cookies['csrftoken'].value;r=c.post(f'/operations/{op.pk}/delete/',{'csrfmiddlewaretoken':token,'_farm_context':self.farm.pk});self.assertEqual(r.status_code,302)
        b.refresh_from_db();self.assertEqual(b.current_quantity,initial);self.assertContains(c.get('/batches/'),b.name)
        linked=op.financial_entries.get(correction_of__isnull=True);self.assertTrue(linked.corrections.filter(status='approved').exists())

    def test_weight_sale_and_validation_permissions(self):
        c=self.login('demo_manager');b=self.batch('GA-01');initial=b.current_quantity
        data={'batch':b.pk,'date':str(self.today),'quantity':'100','unit':'kg','billing_quantity':'225.5','unit_price':'57000','sale_method':'unit_price','action':'approve_now'}
        self.form_post(c,'/operations/new/animal_out/',data)
        op=Operation.objects.filter(batch=b,kind='animal_out').latest('pk');self.assertEqual(op.amount,Decimal('12853500'));b.refresh_from_db();self.assertEqual(b.current_quantity,initial-100)
        self.form_post(c,'/operations/new/animal_out/',{**data,'sale_method':'fixed','amount':'0'},200)
        self.form_post(c,'/operations/new/animal_out/',{**data,'quantity':str(initial+1)},200)
        c=self.login('demo_manager_basic');self.form_post(c,'/operations/new/animal_out/',{**data,'action':'approve_now'},403)
        self.form_post(c,'/operations/new/animal_out/',{**data,'sale_method':'fixed','amount':'2000000','action':'submit'})
        op=Operation.objects.filter(batch=b,kind='animal_out',status='pending').get();b.refresh_from_db();self.assertEqual(b.current_quantity,initial-100)
        c=self.login();self.form_post(c,f'/operations/{op.pk}/',{'action':'approve'});b.refresh_from_db();self.assertEqual(b.current_quantity,initial-200);self.assertEqual(op.financial_entries.get().amount,2000000)

    def test_demo_stock_task_payroll_report(self):
        c=self.login('demo_employee');b=self.batch('GA-01');item=self.item('CAM');start=item.quantity
        task=CareTask.objects.filter(batch=b,completed_at__isnull=True).get()
        self.form_post(c,f'/operations/new/stock_out/?care=1&batch={b.pk}&task={task.pk}',{'date':str(self.today),'batch':b.pk,'item':item.pk,'task':task.pk,'quantity':'25','care_kind':'feeding','action':'submit'})
        op=Operation.objects.get(task=task);item.refresh_from_db();self.assertEqual(item.quantity,start)
        c=self.login('demo_manager');self.form_post(c,f'/operations/{op.pk}/',{'action':'approve'});item.refresh_from_db();self.assertEqual(item.quantity,start-25);self.assertEqual(CareLog.objects.get(stock_issue=op).task,task)
        self.form_post(c,f'/operations/{op.pk}/',{'action':'approve'});item.refresh_from_db();self.assertEqual(item.quantity,start-25)
        p=Payroll.objects.filter(farm=self.farm,paid_at__isnull=True).first();net=p.net
        c=self.login();token=c.get('/people/payroll/').cookies.get('csrftoken') or c.cookies['csrftoken'];data={'csrfmiddlewaretoken':token.value,'_farm_context':self.farm.pk}
        for _ in range(2):self.assertEqual(c.post(f'/people/payroll/{p.pk}/pay/',data).status_code,302)
        p.refresh_from_db();self.assertEqual(p.payment.amount,net);self.assertIsNotNone(p.paid_at)
        r=c.get('/reports/?tab=finance');self.assertEqual(r.status_code,200)
        for path in ['/export/finance/','/export/inventory/','/export/payroll/','/export/reports/?tab=finance']:
            r=c.get(path);self.assertEqual(r.status_code,200);self.assertTrue(load_workbook(BytesIO(r.content)).sheetnames)
