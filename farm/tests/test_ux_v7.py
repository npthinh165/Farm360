from decimal import Decimal
from io import BytesIO
from datetime import timedelta
from django.utils import timezone
from django.test import Client
from openpyxl import load_workbook
from farm.models import Attendance,Payroll,Operation,InventoryItem,Batch,Area,FinanceCategory
from .factories import FarmTestCase

class UXV7Tests(FarmTestCase):
    def sign(self,user=None): self.client.force_login(user or self.owner)
    def payroll_data(self,**kwargs):
        data={'member':self.employee_membership.pk,'month':timezone.localdate().replace(day=1),'area':self.area.pk,'method':'daily','rate':'200000','standard_days':'26','overtime_rate':'50000','bonus':'100000','allowance':'20000','advance':'50000','deduction':'10000'};data.update(kwargs);return data
    def test_no_code_form_and_generated(self):
        self.sign()
        for url in ('/areas/new/','/batches/new/','/inventory/new/'):
            self.assertNotContains(self.client.get(url),'name="code"')
        result=self.client.post('/batches/new/',{'name':'Đàn mới','area':self.area.pk,'species':self.species.pk,'breed':self.breed.pk,'initial_quantity':'25'})
        self.assertEqual(result.status_code,302)
        self.assertTrue(Batch.objects.get(name='Đàn mới').code)
    def test_back_to_list_even_return_to_edit(self):
        self.sign()
        r=self.client.get(f'/inventory/{self.item.pk}/?return_to=/inventory/{self.item.pk}/edit/')
        self.assertEqual(r.context['cancel_url'],'/inventory/')
        r=self.client.get(f'/inventory/{self.item.pk}/edit/?return_to=/inventory/{self.item.pk}/')
        self.assertEqual(r.context['back_url'],'/inventory/')
        self.assertEqual(r.context['cancel_url'],f'/inventory/{self.item.pk}/')
    def test_initial_stock_purchase_total(self):
        self.sign();r=self.client.post('/inventory/new/',{'name':'Cám mới','area':self.area.pk,'category':'feed','unit':'kg','min_quantity':'0','active':'on','purchase_quantity':'10','purchase_total':'100000','purchase_finance':'on'})
        self.assertEqual(r.status_code,302,getattr(r,'context',None) and r.context['form'].errors)
        o=InventoryItem.objects.get(name='Cám mới');self.assertEqual(o.quantity,10)
        src=Operation.objects.get(item=o);self.assertEqual(Operation.objects.get(stock_source=src).amount,100000)
    def test_payroll_payment_idempotent_and_attendance_locked(self):
        self.sign();day=timezone.localdate();url=f'/people/attendance/{self.employee_membership.pk}/{day}/'
        self.assertEqual(self.client.post(url,{'status':'half','overtime':'2','note':'Test'}).status_code,302)
        self.assertEqual(self.client.post('/people/payroll/new/',self.payroll_data()).status_code,302)
        p=Payroll.objects.get(member=self.employee_membership);self.assertEqual(p.net,260000)
        for i in range(2):self.assertEqual(self.client.post(f'/people/payroll/{p.pk}/pay/').status_code,302)
        p.refresh_from_db();self.assertTrue(p.paid_at);self.assertEqual(p.payment.amount,p.net);self.assertEqual(p.payment.status,'approved');self.assertEqual(Operation.objects.filter(kind='expense').count(),1)
        self.assertEqual(self.client.post(url,{'status':'full','overtime':'0'}).status_code,200)
        self.assertEqual(Attendance.objects.get(member=self.employee_membership,date=day).status,'half')
        self.assertEqual(self.client.get(f'/people/payroll/{p.pk}/edit/').status_code,403)
        self.client.post(f'/finance/{p.payment_id}/',{'action':'correct','note':'Không được'})
        self.assertFalse(Operation.objects.filter(correction_of=p.payment).exists())
    def test_payroll_role_and_scope(self):
        self.sign(self.employee)
        for url in ('/people/attendance/','/people/payroll/','/people/','/export/payroll/?format=xlsx'):
            self.assertEqual(self.client.get(url).status_code,403)
        self.sign(self.manager);self.assertEqual(self.client.get('/people/attendance/').status_code,403)
        self.manager_membership.grants=['attendance','payroll'];self.manager_membership.save()
        self.assertEqual(self.client.get('/people/attendance/').status_code,200)
        self.assertEqual(self.client.get('/people/payroll/').status_code,200)
        self.assertEqual(self.client.post('/people/payroll/1/pay/').status_code,403)
        result=self.client.post('/people/payroll/new/',self.payroll_data(area=self.other_area.pk))
        self.assertEqual(result.status_code,200);self.assertFalse(Payroll.objects.exists())
    def test_invalid_overtime_and_payroll(self):
        self.sign();d=timezone.localdate()
        self.assertEqual(self.client.post(f'/people/attendance/{self.employee_membership.pk}/{d}/',{'status':'full','overtime':'25'}).status_code,200)
        self.assertFalse(Attendance.objects.exists())
        self.assertEqual(self.client.post('/people/payroll/new/',self.payroll_data(advance='9999999')).status_code,200)
        self.assertFalse(Payroll.objects.exists())
    def test_excel_only_exports(self):
        self.sign()
        for resource in ('inventory','batches','finance','reports','payroll','stock'):
            with self.subTest(resource=resource):
                r=self.client.get(f'/export/{resource}/?format=xlsx');self.assertEqual(r.status_code,200)
                wb=load_workbook(BytesIO(r.content));ws=wb.active;self.assertEqual(ws['A1'].value,self.farm.name);self.assertEqual(ws.cell(ws.max_row,1).value,'Tổng cộng')
                for fmt in ('pdf','csv'): self.assertEqual(self.client.get(f'/export/{resource}/?format={fmt}').status_code,400)
    def test_no_finance_leak_from_legacy_route(self):
        self.sign(self.employee)
        self.assertEqual(self.client.get('/operations/?group=finance').status_code,403)
        self.assertEqual(self.client.get('/export/finance/?format=pdf').status_code,403)
    def test_exact_total_and_duplicate_initial_receipt(self):
        import uuid
        self.sign(); token=str(uuid.uuid4())
        data={'name':'Cám giá lẻ','area':self.area.pk,'category':'feed','unit':'kg','min_quantity':'0','active':'on','purchase_quantity':'3','purchase_total':'100000','purchase_finance':'on','purchase_token':token}
        for i in range(2): self.assertEqual(self.client.post('/inventory/new/',data).status_code,302)
        item=InventoryItem.objects.get(name='Cám giá lẻ');self.assertEqual(item.quantity,3)
        op=Operation.objects.get(item=item);self.assertEqual(op.amount,100000);self.assertEqual(Operation.objects.get(stock_source=op).amount,100000)
    def test_exact_stock_receipt_total(self):
        import uuid
        self.sign();data={'token':str(uuid.uuid4()),'date':timezone.localdate().isoformat(),'description':'Nhập giá lẻ','quantity':'3','purchase_total':'100000','auto_finance':'on','item':self.item.pk,'action':'approve_now'}
        r=self.client.post('/operations/new/stock_in/',data);self.assertEqual(r.status_code,302,getattr(r,'context',None) and r.context['form'].errors)
        op=Operation.objects.get(kind='stock_in');self.assertEqual(op.amount,100000);self.assertEqual(Operation.objects.get(stock_source=op).amount,100000)
    def test_monthly_salary_and_export_value(self):
        self.sign();day=timezone.localdate()
        self.client.post(f'/people/attendance/{self.employee_membership.pk}/{day}/',{'status':'full','overtime':'2'})
        self.assertEqual(self.client.post('/people/payroll/new/',self.payroll_data(method='monthly',rate='5200000')).status_code,302)
        p=Payroll.objects.get();self.assertEqual(p.net,360000)
        r=self.client.get('/export/payroll/?format=xlsx');ws=load_workbook(BytesIO(r.content)).active;self.assertEqual(ws['I6'].value,360000)
