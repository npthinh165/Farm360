import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, override_settings
from django.utils import timezone

from farm.models import Batch, CareLog, CustomField, Membership, Operation
from farm.services import review_operation, submit_operation
from .factories import FarmTestCase


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class HttpWorkflowTests(FarmTestCase):
    def sign_in(self, user=None):
        self.client.force_login(user or self.owner)
        session = self.client.session
        session['farm_id'] = self.farm.pk
        session.save()

    def loss_data(self, **overrides):
        data = {'date': timezone.localdate().isoformat(), 'batch': self.batch.pk, 'quantity': '5',
            'description': 'Kiểm thử hao hụt qua biểu mẫu', 'token': str(uuid.uuid4()), 'action': 'submit'}
        data.update(overrides)
        return data

    def test_owner_pages_and_forms_render(self):
        self.sign_in()
        routes = ['/', '/settings/', '/reports/', '/accounts/profile/', '/accounts/password/', '/farms/edit/',
            '/batches/', '/care/', '/inventory/', '/operations/', '/incidents/', '/people/', '/audit/',
            '/areas/', '/species/', '/breeds/', '/fields/', '/categories/', '/batches/new/',
            f'/batches/new/?species={self.species.pk}',
            f'/care/new/?batch={self.batch.pk}', '/inventory/new/', '/incidents/new/', '/people/new/',
            '/areas/new/', '/species/new/', '/breeds/new/', '/fields/new/', '/categories/new/',
            f'/batches/{self.batch.pk}/', f'/inventory/{self.item.pk}/', '/operations/new/']
        routes += ['/operations/new/' + kind + '/' for kind in Operation.Kind.values]
        for route in routes:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 200)

    def test_login_required(self):
        self.assertEqual(self.client.get('/').status_code, 302)
        self.assertEqual(self.client.get('/export/reports/').status_code, 302)

    def test_login_logout(self):
        self.assertTrue(self.client.login(username='owner', password='Test-only-123!'))
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/accounts/logout/').status_code, 405)
        self.assertEqual(self.client.post('/accounts/logout/').status_code, 302)
        self.assertEqual(self.client.get('/').status_code, 302)

    def test_registration_creates_owner_and_farm(self):
        response = self.client.post('/accounts/register/', {'username': 'new_farmer', 'first_name': 'Người mới',
            'email': 'new@example.test', 'farm_name': 'Cơ sở mới', 'password1': 'Safe-Registration-7821!', 'password2': 'Safe-Registration-7821!'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Membership.objects.filter(user__username='new_farmer', role='owner', farm__name='Cơ sở mới').exists())

    def test_password_recovery_sends_real_token(self):
        response = self.client.post('/accounts/password-reset/', {'email': self.owner.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/accounts/reset/', mail.outbox[0].body)

    def test_password_recovery_done_pages(self):
        for route in ['/accounts/password-reset/done/', '/accounts/reset/done/']:
            self.assertEqual(self.client.get(route).status_code, 200)

    def test_employee_cannot_change_accounts(self):
        self.sign_in(self.employee)
        self.assertEqual(self.client.get('/people/new/').status_code, 403)
        self.assertEqual(self.client.post('/farms/edit/', {'name': 'Hacked'}).status_code, 403)

    def test_employee_cannot_read_other_farm_or_area(self):
        self.sign_in(self.employee)
        for pk in [self.foreign_batch.pk, self.outside_batch.pk]:
            self.assertEqual(self.client.get(f'/batches/{pk}/').status_code, 404)
        response = self.client.get('/batches/')
        self.assertNotContains(response, self.outside_batch.name)
        self.assertNotContains(response, self.foreign_batch.name)

    def test_employee_cannot_switch_unrelated_farm(self):
        self.sign_in(self.employee)
        self.assertEqual(self.client.post('/farms/switch/', {'farm_id': self.other_farm.pk}).status_code, 404)

    def test_revoked_membership_applies_next_request(self):
        self.sign_in(self.employee)
        self.employee_membership.active = False
        self.employee_membership.save()
        self.assertEqual(self.client.get('/batches/').status_code, 302)

    def test_csrf_is_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post('/operations/new/loss/', self.loss_data()).status_code, 403)

    def test_employee_submission_manager_confirmation_and_idempotency(self):
        self.sign_in(self.employee)
        data = self.loss_data()
        response = self.client.post('/operations/new/loss/', data)
        self.assertEqual(response.status_code, 302, getattr(response, 'context', None))
        op = Operation.objects.get(idempotency_key=data['token'])
        self.assertEqual(op.status, 'pending')
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 100)
        self.assertEqual(self.client.post('/operations/new/loss/', data).status_code, 302)
        self.assertEqual(Operation.objects.filter(idempotency_key=data['token']).count(), 1)
        self.assertEqual(self.client.post(f'/operations/{op.pk}/', {'action': 'approve'}).status_code, 403)
        self.sign_in(self.manager)
        self.assertEqual(self.client.post(f'/operations/{op.pk}/', {'action': 'approve'}).status_code, 302)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 95)

    def test_foreign_key_post_is_rejected(self):
        self.sign_in(self.employee)
        response = self.client.post('/operations/new/loss/', self.loss_data(batch=self.foreign_batch.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Operation.objects.filter(created_by=self.employee).exists())

    def test_scope_post_rejects_own_farm_outside_area(self):
        self.sign_in(self.employee)
        response = self.client.post('/operations/new/loss/', self.loss_data(batch=self.outside_batch.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Operation.objects.filter(created_by=self.employee).exists())

    def test_form_create_batch_and_field_history(self):
        self.sign_in()
        field = CustomField.objects.create(farm=self.farm, species=self.species, key='purpose', target='batch', label='Mục đích', required=True)
        data = {'code': 'NEW', 'name': 'Lứa mới', 'area': self.area.pk, 'species': self.species.pk, 'breed': self.breed.pk,
            'mode': 'mixed', 'start_date': timezone.localdate(), 'initial_quantity': '50', 'custom_purpose': 'Lấy thịt'}
        response = self.client.post('/batches/new/', data)
        self.assertEqual(response.status_code, 302)
        batch = Batch.objects.get(code='NEW')
        self.assertEqual(batch.current_quantity, 50)
        self.assertEqual(batch.custom_data['purpose'], 'Lấy thịt')
        field.active = False
        field.save()
        data.pop('custom_purpose')
        data['name'] = 'Đổi tên lứa'
        response = self.client.post(f'/batches/{batch.pk}/edit/', data)
        self.assertEqual(response.status_code, 302)
        batch.refresh_from_db()
        self.assertEqual(batch.custom_data['purpose'], 'Lấy thịt')

    def test_required_custom_field_blocks_save(self):
        self.sign_in()
        CustomField.objects.create(farm=self.farm, species=self.species, key='purpose', target='batch', label='Mục đích', required=True)
        response = self.client.post('/batches/new/', {'code': 'INVALID', 'name': 'Thiếu mục đích', 'area': self.area.pk,
            'species': self.species.pk, 'mode': 'herd', 'start_date': timezone.localdate(), 'initial_quantity': 10})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Batch.objects.filter(code='INVALID').exists())

    def test_care_does_not_deduct_again(self):
        issue = self.operation('stock_out', item=self.item, batch=self.batch, quantity=20)
        submit_operation(issue, self.employee)
        review_operation(issue, self.owner, 'approve')
        self.sign_in(self.employee)
        response = self.client.post('/care/new/', {'batch': self.batch.pk, 'date': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
            'kind': 'feeding', 'note': 'Cho ăn qua HTTP', 'stock_issue': issue.pk, 'quantity': 10})
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 180)
        self.assertEqual(CareLog.objects.get(note='Cho ăn qua HTTP').quantity, 10)

    def test_finance_is_scoped(self):
        op = self.operation('expense', user=self.owner, amount=1234567, quantity=0, category=self.expense_category)
        submit_operation(op, self.owner)
        review_operation(op, self.owner, 'approve')
        self.sign_in(self.employee)
        self.assertEqual(self.client.get(f'/operations/{op.pk}/').status_code, 404)
        self.assertNotContains(self.client.get('/reports/'), 'Thu chi &amp; chi phí sử dụng')
        self.assertNotContains(self.client.get('/reports/'), '1 234 567')
        self.assertEqual(self.client.get('/categories/').status_code, 403)

    def test_employee_export_denied_and_owner_excel_real(self):
        self.sign_in(self.employee)
        self.assertEqual(self.client.get('/export/batches/').status_code, 403)
        self.sign_in()
        response = self.client.get('/export/batches/')
        self.assertEqual(response.status_code, 200)
        from openpyxl import load_workbook
        from io import BytesIO
        self.assertIn('spreadsheetml.sheet',response['Content-Type'])
        values=[v for row in load_workbook(BytesIO(response.content)).active.values for v in row]
        self.assertIn(self.batch.name,values)
        self.assertNotIn(self.foreign_batch.name,values)

    def test_excel_neutralizes_spreadsheet_formulas(self):
        self.batch.name = '=HYPERLINK("https://example.test")'
        self.batch.save()
        self.sign_in()
        from openpyxl import load_workbook
        from io import BytesIO
        response=self.client.get('/export/batches/')
        cells=[c for row in load_workbook(BytesIO(response.content)).active for c in row if c.value==self.batch.name]
        self.assertEqual(len(cells),1)
        self.assertEqual(cells[0].data_type,'s')

    def test_all_filters_can_be_cleared(self):
        self.sign_in()
        self.assertContains(self.client.get('/batches/'), '>Tất cả</option>')

    def test_new_member_can_be_created(self):
        self.sign_in()
        response = self.client.post('/people/new/', {'username': 'new_staff', 'full_name': 'Nhân viên mới',
            'email': 'staff@example.test', 'password': 'Strong-initial-731!', 'role': 'employee', 'areas': [self.area.pk], 'active': 'on'})
        self.assertEqual(response.status_code, 302)
        member = Membership.objects.get(user__username='new_staff')
        self.assertTrue(member.areas.filter(pk=self.area.pk).exists())

    def test_approved_operation_edit_denied(self):
        op = self.operation()
        submit_operation(op, self.employee)
        review_operation(op, self.owner, 'approve')
        self.sign_in(self.owner)
        self.assertEqual(self.client.get(f'/operations/{op.pk}/edit/').status_code, 403)

    def test_confirmed_operation_details_and_reversal(self):
        op = self.operation()
        submit_operation(op, self.employee)
        review_operation(op, self.owner, 'approve')
        self.sign_in()
        self.assertEqual(self.client.get(f'/operations/{op.pk}/').status_code, 200)
        response = self.client.post(f'/operations/{op.pk}/', {'action': 'correct', 'note': 'Đảo phiếu nhập sai'})
        self.assertEqual(response.status_code, 302)
        correction = Operation.objects.get(correction_of=op)
        self.assertEqual(self.client.post(f'/operations/{correction.pk}/', {'action': 'approve'}).status_code, 302)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.current_quantity, 100)

    def test_invalid_filter_dates_do_not_crash(self):
        self.sign_in()
        self.assertEqual(self.client.get('/reports/?from=2026-99-99').status_code, 200)

    def test_repeated_reads_do_not_write_sessions(self):
        self.sign_in()
        self.client.get('/')
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        with CaptureQueriesContext(connection) as captured:
            self.client.get('/')
        writes = [q['sql'] for q in captured if q['sql'].upper().startswith(('UPDATE', 'INSERT', 'DELETE'))]
        self.assertEqual(writes, [])

    def test_export_unknown_resource_returns_404(self):
        self.sign_in()
        self.assertEqual(self.client.get('/export/passwords/').status_code, 404)

    def test_incident_image_upload_display_and_scope(self):
        import tempfile
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from farm.models import Incident
        source = BytesIO()
        Image.new('RGB', (32, 24), 'green').save(source, 'PNG')
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            self.sign_in(self.employee)
            response = self.client.post('/incidents/new/', {'area': self.area.pk, 'batch': self.batch.pk,
                'title': 'Ảnh kiểm tra hiện trường', 'description': 'Kiểm tra ảnh có quyền truy cập', 'severity': 'high',
                'image': SimpleUploadedFile('test.png', source.getvalue(), content_type='image/png')})
            self.assertEqual(response.status_code, 302)
            incident = Incident.objects.get(title='Ảnh kiểm tra hiện trường')
            self.assertContains(self.client.get(response.url), f'src="/incidents/{incident.pk}/image/"')
            image_response = self.client.get(f'/incidents/{incident.pk}/image/')
            self.assertEqual(image_response.status_code, 200)
            self.assertEqual(image_response['Content-Type'], 'image/jpeg')
            self.assertTrue(b''.join(image_response.streaming_content).startswith(b'\xff\xd8'))
            image_response.close()
            self.employee_membership.areas.set([self.other_area])
            self.assertEqual(self.client.get(f'/incidents/{incident.pk}/image/').status_code, 404)
            self.client.logout()
            self.assertEqual(self.client.get(f'/incidents/{incident.pk}/image/').status_code, 302)
