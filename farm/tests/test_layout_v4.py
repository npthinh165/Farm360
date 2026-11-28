from io import BytesIO
import json
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from farm.models import LayoutPin, FarmLayout, Animal
from farm.services import submit_operation
from .factories import FarmTestCase

class LayoutV4Tests(FarmTestCase):
    def sign_in(self,user=None):
        self.client.force_login(user or self.owner)
        s=self.client.session;s['farm_id']=self.farm.pk;s.save()

    def save_pin(self,area=None,**extra):
        data={'action':'save','area':(area or self.area).pk,'x':.32,'y':.71,'rotation':90,'sex':'auto'}
        data.update(extra)
        return self.client.post('/livestock/layout/update/',json.dumps(data),content_type='application/json')

    def test_finance_independent_and_links(self):
        self.sign_in()
        cash=self.operation('income',user=self.owner);submit_operation(cash,self.owner)
        loss=self.operation('loss',user=self.owner);submit_operation(loss,self.owner)
        finance=self.client.get('/finance/')
        self.assertEqual(finance.status_code,200)
        self.assertEqual([n['key'] for n in finance.context['nav'] if n['active']],['finance'])
        self.assertFalse(finance.context['tabs'])
        self.assertEqual(len(finance.context['rows']),1)
        self.assertIn(f'/finance/{cash.pk}/',finance.context['rows'][0]['url'])
        self.assertEqual(len(self.client.get('/operations/').context['rows']),1)
        self.assertEqual(self.client.get(f'/finance/{loss.pk}/').status_code,404)
        self.assertEqual(self.client.get('/finance/new/loss/?choose=1').status_code,404)
        self.assertContains(self.client.get('/finance/new/'),'/finance/new/expense/')
        self.assertNotContains(self.client.get('/operations/new/'),'/finance/new/income/')
        self.assertEqual(self.client.get('/export/finance/').status_code,200)
        self.sign_in(self.employee)
        for url in ('/finance/','/finance/new/','/finance/new/income/',f'/finance/{cash.pk}/','/export/finance/'):
            self.assertEqual(self.client.get(url).status_code,403 if url!='/export/finance/' else 403)

    def test_overview_scope_and_detail(self):
        self.sign_in(self.manager)
        response=self.client.get('/livestock/')
        self.assertEqual(response.status_code,200)
        self.assertEqual({c['id'] for c in response.context['cards']},{self.area.pk,self.child_area.pk})
        self.assertEqual(response.context['cards'][0]['total'],100)
        self.assertContains(self.client.get(f'/livestock/areas/{self.area.pk}/'),'Lịch sử chăm sóc')
        self.assertEqual(self.client.get(f'/livestock/areas/{self.other_area.pk}/').status_code,404)
        self.assertEqual(self.client.get(f'/livestock/areas/{self.foreign_area.pk}/').status_code,404)
        self.assertEqual(self.client.get('/livestock/?view=animals').status_code,200)

    def test_pin_persistence_scope_and_validation(self):
        self.sign_in()
        self.assertEqual(self.save_pin().status_code,200)
        pin=LayoutPin.objects.get(area=self.area)
        self.assertEqual((pin.x,pin.y,pin.rotation),(.32,.71,90))
        self.assertEqual(self.save_pin(x=1.5).status_code,400)
        self.assertEqual(self.save_pin(x=float('nan')).status_code,400)
        self.assertEqual(self.save_pin(self.foreign_area).status_code,404)
        self.assertEqual(self.save_pin(self.other_area).status_code,200)
        self.assertEqual(self.save_pin(sex='female').status_code,200)
        c=next(c for c in self.client.get('/livestock/layout/').context['cards'] if c['id']==self.area.pk)
        self.assertEqual(c['pin']['sex'],'female')
        self.assertEqual(c['status'],'unknown')
        self.sign_in(self.manager)
        data=self.client.get('/livestock/layout/').context
        self.assertFalse(data['editable'])
        self.assertNotIn(self.other_area.pk,[c['id'] for c in data['cards']])
        self.assertEqual(self.save_pin().status_code,403)
        self.sign_in()
        self.assertEqual(self.save_pin(action='delete').status_code,200)
        self.assertFalse(LayoutPin.objects.filter(area=self.area).exists())
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,100)

    def test_background_upload_remove_and_isolation(self):
        self.sign_in()
        img=BytesIO();Image.new('RGB',(320,200),'white').save(img,'PNG')
        response=self.client.post('/livestock/layout/update/',{'action':'background','image':SimpleUploadedFile('plan.png',img.getvalue(),content_type='image/png')})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['width'],320)
        self.assertEqual(self.client.get('/livestock/layout/background/')['Content-Type'],'image/jpeg')
        self.assertEqual(self.client.post('/livestock/layout/update/',{'action':'background','image':SimpleUploadedFile('bad.png',b'bad')}).status_code,400)
        self.sign_in(self.outsider)
        self.assertEqual(self.client.get('/livestock/layout/background/').status_code,404)
        self.sign_in()
        self.save_pin()
        self.assertEqual(self.client.post('/livestock/layout/update/',{'action':'remove_background'}).status_code,200)
        self.assertFalse(FarmLayout.objects.get(farm=self.farm).background)
        self.assertTrue(LayoutPin.objects.filter(area=self.area).exists())
