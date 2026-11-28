from datetime import date
from io import BytesIO
from urllib.parse import urlsplit,parse_qs
from uuid import uuid4
from django.test import Client
from django.urls import resolve,Resolver404
from django.utils import timezone
from django.contrib.auth import get_user_model
from openpyxl import load_workbook
from farm.models import Membership,Attendance,Payroll,Operation,Animal,Batch,InventoryItem
from farm.presentation import with_return
from farm.services import submit_operation,review_operation
from .factories import FarmTestCase

class V8RegressionTests(FarmTestCase):
    def sign(self,user=None):
        self.client.force_login(user or self.owner)
        s=self.client.session;s['farm_id']=self.farm.pk;s.save()

    def test_three_livestock_tabs_and_retired_routes(self):
        self.sign()
        r=self.client.get('/livestock/')
        self.assertContains(r,'Chuồng và khu nuôi');self.assertContains(r,'Danh sách đàn / lứa')
        self.assertNotContains(r,'Cá thể đang nuôi');self.assertNotContains(r,'/animals/');self.assertNotContains(r,'/batches/new/')
        for path in ['/animals/','/animals/new/','/animals/1/','/animals/1/edit/','/export/animals/']:
            self.assertEqual(self.client.get(path).status_code,404)
        self.assertContains(self.client.get('/batches/'),'Thêm đàn / lứa')
        r=self.client.get(f'/livestock/areas/{self.area.pk}/')
        self.assertContains(r,f'/batches/new/?area={self.area.pk}')
        self.assertEqual(self.client.get(f'/batches/new/?area={self.area.pk}').context['form']['area'].value(),self.area.pk)

    def test_singleton_batch_has_no_mode_or_animal_input(self):
        self.sign();r=self.client.get('/batches/new/')
        self.assertNotContains(r,'name="mode"')
        r=self.client.post('/batches/new/',{'name':'Dê số 1','area':self.area.pk,'species':self.other_species.pk,'initial_quantity':1,'mode':'individual'})
        self.assertEqual(r.status_code,302)
        b=Batch.objects.get(name='Dê số 1');self.assertEqual(b.mode,'herd');self.assertEqual(b.current_quantity,1)
        self.assertNotContains(self.client.get('/operations/new/loss/'),'name="animal"')

    def test_stock_and_livestock_lists_are_separate(self):
        self.sign();submit_operation(self.operation('stock_in',user=self.owner,description='STOCK-ONLY'),self.owner)
        submit_operation(self.operation('loss',user=self.owner,description='ANIMAL-ONLY'),self.owner)
        r=self.client.get('/operations/');self.assertEqual(len(r.context['rows']),1);self.assertEqual(r.context['tabs'],[])
        r=self.client.get('/inventory/transactions/');self.assertEqual(len(r.context['rows']),1)
        self.assertRedirects(self.client.get('/operations/?group=stock&status=pending'),'/inventory/transactions/?status=pending')
        self.assertNotContains(self.client.get('/operations/new/'),'/operations/new/stock_in/')
        self.assertContains(self.client.get('/inventory/transactions/new/'),'/operations/new/stock_in/')

    def test_back_hierarchy_and_filtered_save(self):
        self.sign();self.assertEqual(self.client.get('/batches/').context['cancel_url'],'/livestock/')
        root='/inventory/?q=C%C3%A1m&page=1'
        r=self.client.get(f'/inventory/{self.item.pk}/',{'return_to':root})
        edit=next(a['url'] for a in r.context['actions'] if 'edit/' in a['url'])
        self.assertEqual(parse_qs(urlsplit(edit).query)['return_to'],[root])
        r=self.client.post(edit,{'name':'Cám đổi tên','area':self.area.pk,'category':'feed','unit':'kg','min_quantity':0,'active':'on'})
        self.assertEqual(r.status_code,302)
        self.assertEqual(self.client.get(r['Location']).context['cancel_url'],root)
        self.assertEqual(self.client.get(f'/inventory/{self.item.pk}/',{'return_to':f'/inventory/{self.item.pk}/edit/'}).context['cancel_url'],'/inventory/')

    def test_return_normalization_and_quick_modal(self):
        path=with_return('/operations/new/loss/?modal=1&return_to=%2Fbad%2F','/batches/?q=g&return_to=%2Ffoo%2F')
        params=parse_qs(urlsplit(path).query)
        self.assertEqual(params['modal'],['1']);self.assertEqual(params['return_to'],['/batches/?q=g'])
        self.sign();r=self.client.get(f'/livestock/areas/{self.area.pk}/')
        quick=r.context['quick_actions'][0]['url'];self.assertEqual(parse_qs(urlsplit(quick).query)['modal'],['1'])
        self.assertEqual(self.client.get(quick)['X-Frame-Options'],'SAMEORIGIN')

    def test_manager_profile_without_account_attendance_payroll_and_link(self):
        self.sign();before=get_user_model().objects.count()
        data={'full_name':'Quản lý tại trại','role':'manager','areas':[self.area.pk],'active':'on','job_title':'Quản lý kho'}
        r=self.client.post('/people/new/',data);self.assertEqual(r.status_code,302)
        m=Membership.objects.get(display_name=data['full_name']);self.assertIsNone(m.user_id)
        self.assertEqual(get_user_model().objects.count(),before)
        self.assertNotContains(self.client.get(f'/people/{m.pk}/'),'Định danh &amp; khôi phục')
        self.assertEqual(self.client.get(f'/people/{m.pk}/access/').status_code,403)
        d=timezone.localdate();r=self.client.post(f'/people/attendance/{m.pk}/{d}/',{'status':'full','overtime':'0'});self.assertEqual(r.status_code,302)
        self.assertTrue(Attendance.objects.filter(member=m).exists())
        data_pay={'member':m.pk,'month':d.replace(day=1),'area':self.area.pk,'method':'daily','rate':'200000','standard_days':'26','overtime_rate':'0','bonus':'0','allowance':'0','advance':'0','deduction':'0'}
        self.assertEqual(self.client.post('/people/payroll/new/',data_pay).status_code,302)
        pay=Payroll.objects.get(member=m);self.assertEqual(pay.net,200000)
        self.assertEqual(self.client.post(f'/people/payroll/{pay.pk}/pay/').status_code,302)
        self.assertEqual(self.client.post(f'/people/{m.pk}/edit/',{**data,'full_name':'Quản lý mới'}).status_code,302)
        m.refresh_from_db();self.assertIsNone(m.user_id);self.assertEqual(str(m),'Quản lý mới')
        self.assertEqual(self.client.post(f'/people/{m.pk}/edit/',{**data,'username':'new_login_v8','password':'Safe-New-Password-2026!'}).status_code,302)
        m.refresh_from_db();self.assertIsNotNone(m.user_id);self.assertTrue(Payroll.objects.filter(member=m).exists())

    def test_multiple_unlinked_profiles_and_owner_requires_account(self):
        self.sign()
        for name in ['A','B']:
            self.assertEqual(self.client.post('/people/new/',{'full_name':name,'role':'employee','active':'on'}).status_code,302)
        self.assertEqual(Membership.objects.filter(farm=self.farm,user__isnull=True).count(),2)
        r=self.client.post('/people/new/',{'full_name':'Owner without login','role':'owner','active':'on'});self.assertEqual(r.status_code,200)
        self.assertIn('username',r.context['form'].errors)

    def test_stale_farm_post_and_csrf(self):
        self.sign();data={'name':'Không được ghi','area':self.area.pk,'category':'feed','unit':'kg','min_quantity':'0','active':'on','_farm_context':str(self.other_farm.pk)}
        self.assertEqual(self.client.post('/inventory/new/',data).status_code,403)
        self.assertFalse(InventoryItem.objects.filter(name='Không được ghi').exists())
        client=Client(enforce_csrf_checks=True);client.force_login(self.owner)
        self.assertEqual(client.post('/inventory/new/',data).status_code,403)
        r=client.get('/inventory/new/');self.assertContains(r,'name="_farm_context"')
        csrf=client.cookies['csrftoken'].value;data['_farm_context']=str(self.farm.pk);data['csrfmiddlewaretoken']=csrf
        self.assertEqual(client.post('/inventory/new/',data).status_code,302)

    def test_stock_write_grant_and_out_without_batch(self):
        self.sign(self.manager);self.assertEqual(self.client.get('/inventory/new/').status_code,200)
        self.assertContains(self.client.get('/inventory/'),'Thêm mới')
        self.sign();r=self.client.post('/operations/new/stock_out/',{'item':self.item.pk,'quantity':'2','date':timezone.localdate(),'description':'Xuất vật tư dùng chung','token':str(uuid4()),'action':'approve_now'})
        self.assertEqual(r.status_code,302);self.item.refresh_from_db();self.assertEqual(self.item.quantity,198)
        self.assertIsNone(Operation.objects.get(kind='stock_out').batch_id)

    def test_legacy_animal_history_does_not_block_quantity(self):
        self.sign();a=Animal.objects.create(farm=self.farm,batch=self.batch,code='legacy')
        Batch.objects.filter(pk=self.batch.pk).update(mode='herd')
        self.batch.refresh_from_db();op=self.operation('loss',user=self.owner,quantity=100)
        submit_operation(op,self.owner);review_operation(op,self.owner,'approve')
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,0)
        self.assertTrue(Animal.objects.filter(pk=a.pk).exists())

    def test_all_visible_export_links_excel(self):
        self.sign()
        for path in ['/batches/','/inventory/','/inventory/transactions/','/finance/','/reports/','/people/payroll/']:
            r=self.client.get(path);self.assertNotContains(r,'format=pdf');self.assertNotContains(r,'format=csv');self.assertContains(r,'Excel')
        for resource in ['batches','inventory','stock','finance','reports','payroll','people','care','operations','incidents','audit','areas','species','breeds','categories','fields']:
            r=self.client.get('/export/'+resource+'/');self.assertEqual(r.status_code,200,resource)
            self.assertEqual(load_workbook(BytesIO(r.content)).active['A1'].value,self.farm.name)

    def test_new_owner_requires_and_can_create_account(self):
        self.sign();data={'full_name':'Chủ đồng sở hữu','role':'owner','username':'owner_v8_new','password':'Safe-Owner-2026!','active':'on'}
        r=self.client.post('/people/new/',data);self.assertEqual(r.status_code,302)
        self.assertTrue(Membership.objects.filter(role='owner',user__username='owner_v8_new',farm=self.farm).exists())

    def test_stale_layout_request_rejected(self):
        import json
        self.sign();r=self.client.post('/livestock/layout/update/',data=json.dumps({'action':'delete','area':self.area.pk}),content_type='application/json',HTTP_X_FARM_CONTEXT=str(self.other_farm.pk))
        self.assertEqual(r.status_code,403)

    def test_back_from_create_batch_in_area(self):
        self.sign();target=f'/livestock/areas/{self.area.pk}/'
        r=self.client.get('/batches/new/',{'area':self.area.pk,'return_to':target})
        self.assertEqual(r.context['back_url'],target)
