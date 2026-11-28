import uuid
from decimal import Decimal
from django.test import Client
from django.utils import timezone
from farm.models import Area, Species, Breed, Batch, InventoryItem, FinanceCategory, Operation, CareLog, Farm
from farm.services import submit_operation, review_operation
from .factories import FarmTestCase


class UXV5Tests(FarmTestCase):
    def login(self, user=None):
        self.client.force_login(user or self.owner)

    def batch_data(self, **extra):
        data={'name':'Lứa mới','code':'V5-NEW','area':self.area.pk,'species':self.species.pk,'breed':self.breed.pk,'initial_quantity':'25','mode':'herd','start_date':timezone.localdate().isoformat()}
        data.update(extra); return data

    def op_data(self, **extra):
        data={'token':str(uuid.uuid4()),'date':timezone.localdate().isoformat(),'description':'Kiểm thử V5','quantity':'10','unit_price':'1000','action':'approve_now'}
        data.update(extra);return data

    def test_batch_new_open_form_and_combo(self):
        self.login()
        response=self.client.get('/batches/new/')
        self.assertContains(response,'data-combo="species"')
        self.assertContains(response,'data-combo="breed"')
        self.assertContains(response,'Thông tin bổ sung (không bắt buộc)')

    def test_inline_new_species_and_breed(self):
        self.login()
        result=self.client.post('/batches/new/',self.batch_data(species='',breed='',new_species='Chim cút',new_species_category='poultry',new_breed='Cút Nhật'))
        self.assertEqual(result.status_code,302, getattr(result,'context',None) and result.context['form'].errors)
        batch=Batch.objects.get(farm=self.farm,code='V5-NEW')
        self.assertEqual(batch.species.name,'Chim cút');self.assertEqual(batch.breed.name,'Cút Nhật');self.assertEqual(batch.breed.species_id,batch.species_id)
        self.assertEqual(batch.current_quantity,25)
        self.assertFalse(Species.objects.filter(farm=self.other_farm,name='Chim cút').exists())

    def test_inline_rollback_when_parent_invalid(self):
        self.login()
        result=self.client.post('/batches/new/',self.batch_data(species='',breed='',new_species='Cút lỗi',new_species_category='poultry',new_breed='Cút lỗi giống',initial_quantity='-1'))
        self.assertEqual(result.status_code,200)
        self.assertFalse(Species.objects.filter(farm=self.farm,name='Cút lỗi').exists())
        self.assertContains(result,'Cút lỗi')

    def test_unprivileged_inline_creation_blocked(self):
        self.login(self.manager)
        result=self.client.post('/batches/new/',self.batch_data(new_breed='Không được phép'))
        self.assertEqual(result.status_code,200)
        self.assertFalse(Breed.objects.filter(farm=self.farm,name='Không được phép').exists())

    def test_wrong_species_breed_rejected(self):
        self.login()
        result=self.client.post('/batches/new/',self.batch_data(species=self.other_species.pk))
        self.assertEqual(result.status_code,200)
        self.assertFalse(Batch.objects.filter(farm=self.farm,code='V5-NEW').exists())

    def test_removed_inline_parent_and_suggested_code(self):
        self.login()
        result=self.client.post('/areas/new/',{'name':'Chuồng gà 10','code':'','kind':'barn','new_parent':'Phân khu V5','parent':'','active':'on'})
        self.assertEqual(result.status_code,302, getattr(result,'context',None) and result.context['form'].errors)
        area=Area.objects.get(farm=self.farm,name='Chuồng gà 10');self.assertEqual(area.code,'CHUONG-GA-10');self.assertIsNone(area.parent);self.assertFalse(Area.objects.filter(name='Phân khu V5').exists())

    def test_new_farm_seed_and_settings_all_links(self):
        self.login();r=self.client.post('/farms/new/',{'name':'Farm V5 defaults'})
        self.assertEqual(r.status_code,302)
        farm=Farm.objects.get(name='Farm V5 defaults')
        self.assertTrue(Breed.objects.filter(farm=farm,species__name='Gà',name='Gà ri').exists())
        self.assertTrue(Species.objects.filter(farm=farm,name='Vịt').exists())
        self.assertTrue(FinanceCategory.objects.filter(farm=farm,name='Mua vật tư').exists())
        self.assertFalse(Batch.objects.filter(farm=farm).exists())
        response=self.client.get('/settings/')
        self.assertContains(response,'Cấu hình nâng cao &amp; Nhật ký hệ thống')
        self.assertEqual(sum(len(group['links']) for group in response.context['setting_groups'])+len(response.context['advanced_links']),12)

    def test_auto_stock_expense_and_duplicate_protection(self):
        self.login();form=self.client.get('/operations/new/stock_in/')
        self.assertTrue(form.context['form']['auto_finance'].value())
        data=self.op_data(item=self.item.pk,auto_finance='on')
        result=self.client.post('/operations/new/stock_in/',data)
        self.assertEqual(result.status_code,302, getattr(result,'context',None) and result.context['form'].errors)
        op=Operation.objects.get(kind='stock_in'); self.item.refresh_from_db()
        self.assertEqual(self.item.quantity,210)
        linked=Operation.objects.get(stock_source=op,kind='expense');self.assertEqual(linked.amount,10000);self.assertFalse(linked.production_cost)
        review_operation(op,self.owner,'approve')
        self.assertEqual(Operation.objects.filter(stock_source=op).count(),1)
        self.item.refresh_from_db();self.assertEqual(self.item.quantity,210)

    def test_unchecked_auto_expense(self):
        self.login(); result=self.client.post('/operations/new/stock_in/',self.op_data(item=self.item.pk))
        self.assertEqual(result.status_code,302)
        self.assertFalse(Operation.objects.filter(kind='expense').exists())

    def test_new_item_on_stock_receipt(self):
        self.login();result=self.client.post('/operations/new/stock_in/',self.op_data(item='',new_item='Cám V5',new_item_area=self.area.pk,new_item_unit='kg',new_item_category='feed',auto_finance='on'))
        self.assertEqual(result.status_code,302,getattr(result,'context',None) and result.context['form'].errors)
        item=InventoryItem.objects.get(farm=self.farm,name='Cám V5');self.assertEqual(item.quantity,10)
        self.assertEqual(Operation.objects.get(kind='expense').amount,10000)

    def test_care_stock_once_and_pending_employee(self):
        self.login(self.employee)
        data=self.op_data(batch=self.batch.pk,item=self.item.pk,care_kind='feeding',action='submit',unit_price='0')
        result=self.client.post('/operations/new/stock_out/?care=1',data)
        self.assertEqual(result.status_code,302,getattr(result,'context',None) and result.context['form'].errors)
        op=Operation.objects.get(kind='stock_out');self.assertEqual(op.status,'pending')
        self.assertFalse(CareLog.objects.exists());self.item.refresh_from_db();self.assertEqual(self.item.quantity,200)
        review_operation(op,self.manager,'approve');review_operation(op,self.manager,'approve')
        self.item.refresh_from_db();self.assertEqual(self.item.quantity,190)
        log=CareLog.objects.get(stock_issue=op);self.assertEqual(log.quantity,10);self.assertEqual(log.kind,'feeding')
        self.assertEqual(CareLog.objects.count(),1)

    def test_sale_auto_income(self):
        self.login();result=self.client.post('/operations/new/animal_out/',self.op_data(batch=self.batch.pk))
        self.assertEqual(result.status_code,302,getattr(result,'context',None) and result.context['form'].errors)
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,90)
        op=Operation.objects.get(kind='animal_out');self.assertEqual(Operation.objects.get(stock_source=op).amount,10000)

    def test_quick_modal_same_origin_and_actions(self):
        self.login();response=self.client.get(f'/batches/{self.batch.pk}/')
        self.assertContains(response,'data-quick-modal',count=4)
        self.assertContains(self.client.get(f'/livestock/areas/{self.area.pk}/'),'data-quick-modal',count=4)
        response=self.client.get(f'/operations/new/stock_out/?batch={self.batch.pk}&care=1&modal=1')
        self.assertEqual(response['X-Frame-Options'],'SAMEORIGIN');self.assertContains(response,'embedded-form')
        self.assertEqual(response.context['form']['care_kind'].value(),'feeding')
        self.assertEqual(self.client.get('/operations/new/stock_out/')['X-Frame-Options'],'DENY')

    def test_delete_unused_and_protect_used(self):
        self.login();breed=Breed.objects.create(farm=self.farm,species=self.species,name='Unused')
        self.assertEqual(self.client.post(f'/breeds/{breed.pk}/delete/').status_code,302)
        self.assertFalse(Breed.objects.filter(pk=breed.pk).exists())
        self.client.post(f'/breeds/{self.breed.pk}/delete/');self.assertTrue(Breed.objects.filter(pk=self.breed.pk).exists())
        species=Species.objects.create(farm=self.farm,name='Unused species',category='other')
        self.client.post(f'/species/{species.pk}/delete/');self.assertFalse(Species.objects.filter(pk=species.pk).exists())

    def test_employee_cannot_approve_quick(self):
        self.login(self.employee);result=self.client.post('/operations/new/animal_out/',self.op_data(batch=self.batch.pk))
        self.assertEqual(result.status_code,403);self.assertFalse(Operation.objects.exists())

    def test_required_custom_care_data_kept(self):
        from farm.models import CustomField
        CustomField.objects.create(farm=self.farm,target='care',species=self.species,key='care_v5_dose',label='Liều thực tế',data_type='text',required=True)
        self.login()
        data=self.op_data(batch=self.batch.pk,item=self.item.pk,care_kind='feeding',unit_price='0')
        response=self.client.post('/operations/new/stock_out/?care=1',data)
        self.assertEqual(response.status_code,200);self.assertFalse(Operation.objects.exists())
        data['custom_care_v5_dose']='10 kg'
        response=self.client.post('/operations/new/stock_out/?care=1',data)
        self.assertEqual(response.status_code,302,getattr(response,'context',None) and response.context['form'].errors)
        self.assertEqual(CareLog.objects.get().custom_data['care_v5_dose'],'10 kg')

    def test_modal_sale_zero_price_blocked(self):
        self.login()
        response=self.client.post(f'/operations/new/animal_out/?batch={self.batch.pk}&modal=1',self.op_data(batch=self.batch.pk,unit_price='0'))
        self.assertEqual(response.status_code,200);self.assertFalse(Operation.objects.exists())

    def test_inline_purchase_invalid_rolls_back_catalog_and_balance(self):
        self.login()
        response=self.client.post('/operations/new/stock_in/',self.op_data(item='',new_item='V5 invalid',new_item_area=self.area.pk,new_item_unit='kg',new_item_category='feed',quantity='0',auto_finance='on'))
        self.assertEqual(response.status_code,200);self.assertFalse(InventoryItem.objects.filter(farm=self.farm,name='V5 invalid').exists());self.assertFalse(Operation.objects.exists())
