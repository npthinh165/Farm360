from django.test import Client, override_settings
from django.utils import timezone
from farm.models import Operation
from .factories import FarmTestCase
from .test_ux_v10 import Inputs


class SaveHotfixTests(FarmTestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.owner)
        self.path = f'/operations/new/transfer/?area={self.area.pk}&modal=1&return_to=/livestock/areas/{self.area.pk}/'

    def fields(self, client=None):
        r = (client or self.client).get(self.path)
        self.assertEqual(r.status_code, 200)
        fields = Inputs(r.content.decode()).inputs
        self.assertEqual(sum(f.get('name') == 'token' for f in fields), 1)
        data = {f['name']: f.get('value', '') for f in fields if f.get('type') == 'hidden' and f.get('name')}
        data.update(batch=self.batch.pk, target_area=self.other_area.pk, date=timezone.localdate().isoformat(), quantity='5', action='approve_now')
        return data

    def test_modal_approved_and_redirected_to_source(self):
        r = self.client.post(self.path, self.fields(), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, f'/livestock/areas/{self.area.pk}/')
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 95)
        self.assertEqual(Operation.objects.get(kind='transfer').status, 'approved')

    def test_csrf_message_not_permission_error(self):
        data = self.fields(); data['csrfmiddlewaretoken'] = 'invalid'
        r = self.client.post(self.path, data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['code'], 'csrf_failed')
        self.assertFalse(Operation.objects.exists())

    def test_stale_farm_message(self):
        data = self.fields(); data['_farm_context'] = self.other_farm.pk
        r = self.client.post(self.path, data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['code'], 'permission_denied')
        self.assertIn('Trang trại đã thay đổi', r.json()['message'])
        self.assertFalse(Operation.objects.exists())

    @override_settings(DEBUG=False, SECURE_SSL_REDIRECT=False)
    def test_missing_route_message(self):
        r = self.client.get('/operations/new/transfer/not-a-route/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()['code'], 'not_found')
