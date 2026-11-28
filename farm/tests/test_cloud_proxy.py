from django.conf import settings
from django.test import Client, override_settings
from django.core import mail
from django.urls import reverse
from farm.models import Operation
from .factories import FarmTestCase
from .test_ux_v10 import Inputs
from django.utils import timezone

PUBLIC = 'farm360.example.workers.dev'
ORIGIN = 'farm360.pythonanywhere.com'
SECRET = 'x' * 64

@override_settings(
    MIDDLEWARE=['config.cloud_proxy.TrustedWorkerMiddleware', *settings.MIDDLEWARE],
    FARM360_PUBLIC_HOST=PUBLIC, FARM360_ORIGIN_HOST=ORIGIN, FARM360_PROXY_SECRET=SECRET,
    ALLOWED_HOSTS=[PUBLIC], CSRF_TRUSTED_ORIGINS=['https://' + PUBLIC],
    SECURE_PROXY_SSL_HEADER=('HTTP_X_FARM360_VERIFIED_HTTPS','https'), SECURE_SSL_REDIRECT=True,
    CSRF_COOKIE_SECURE=True, SESSION_COOKIE_SECURE=True,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class CloudProxyTests(FarmTestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST=ORIGIN, HTTP_X_FARM360_PROXY_SECRET=SECRET, HTTP_X_FARM360_CLIENT_IP='203.0.113.7')

    def test_direct_access_blocked(self):
        r = Client(HTTP_HOST=ORIGIN).get('/'); self.assertEqual(r.status_code,403)
        r = Client(HTTP_HOST=PUBLIC,HTTP_X_FARM360_PROXY_SECRET=SECRET).get('/'); self.assertEqual(r.status_code,403)
        r = self.client.get('/__farm360_health/'); self.assertEqual(r.json()['database'],'reachable')

    def test_secure_login_cookie_and_host(self):
        url=reverse('login'); r=self.client.get(url)
        self.assertEqual(r.status_code,200); self.assertTrue(r.cookies['csrftoken']['secure'])
        self.owner.set_password('CloudTestStrong!123'); self.owner.save()
        data={'username':self.owner.username,'password':'CloudTestStrong!123','login_method':'account','csrfmiddlewaretoken':self.client.cookies['csrftoken'].value}
        r=self.client.post(url,data,HTTP_ORIGIN='https://'+PUBLIC)
        self.assertEqual(r.status_code,302); self.assertTrue(r.cookies['sessionid']['secure']); self.assertEqual(r['Cache-Control'],'private, no-store')
        self.assertEqual(self.client.get('/').status_code,200)

    def test_transfer_modal_csrf_and_wrong_origin(self):
        self.client.force_login(self.owner)
        path=f'/operations/new/transfer/?area={self.area.pk}&modal=1&return_to=/livestock/areas/{self.area.pk}/'
        r=self.client.get(path);self.assertEqual(r.status_code,200)
        fields=Inputs(r.content.decode()).inputs
        data={f['name']:f.get('value','') for f in fields if f.get('type')=='hidden' and f.get('name')}
        data.update(batch=self.batch.pk,target_area=self.other_area.pk,date=timezone.localdate().isoformat(),quantity='5',action='approve_now')
        r=self.client.post(path,data,HTTP_ORIGIN='https://wrong.example',HTTP_X_REQUESTED_WITH='XMLHttpRequest');self.assertEqual(r.status_code,403);self.assertFalse(Operation.objects.exists())
        r=self.client.post(path,data,HTTP_ORIGIN='https://'+PUBLIC,HTTP_X_REQUESTED_WITH='XMLHttpRequest');self.assertEqual(r.status_code,302)
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,95);self.assertEqual(Operation.objects.get(kind='transfer').status,'approved')

    def test_password_reset_uses_public_https_domain(self):
        self.owner.email='owner@example.com';self.owner.save()
        url=reverse('password_reset');self.client.get(url)
        r=self.client.post(url,{'email':self.owner.email,'csrfmiddlewaretoken':self.client.cookies['csrftoken'].value},HTTP_ORIGIN='https://'+PUBLIC)
        self.assertEqual(r.status_code,302);self.assertEqual(len(mail.outbox),1);self.assertIn('https://'+PUBLIC+'/accounts/reset/',mail.outbox[0].body)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.dummy.EmailBackend')
    def test_unconfigured_email_reset_reports_unavailable(self):
        self.assertEqual(self.client.get(reverse('password_reset')).status_code,503)
