"""Executable evidence for the V3 UI, scoped context and authentication requirements."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, RequestFactory, override_settings
from django.utils import timezone

from farm.authentication import normalize_phone
from farm.models import AuthenticationAttempt, AuditLog, Batch, LoginAlias, Membership, Operation, StaffRecovery
from farm.presentation import internal_url
from farm.report_ui import bundle, normalized_request
from farm.services import submit_operation, review_operation
from .factories import FarmTestCase


class V3ScreenTests(FarmTestCase):
    def sign_in(self, user=None):
        self.client.force_login(user or self.owner)
        session=self.client.session;session['farm_id']=self.farm.pk;session.save()

    def loss_data(self, **updates):
        import uuid
        data={'batch':self.batch.pk,'quantity':'5','date':timezone.localdate().isoformat(),
            'loss_reason':'Bệnh dịch','description':'','token':str(uuid.uuid4()),'action':'submit'}
        data.update(updates)
        return data

    def test_picker_is_one_flow_and_hides_finance_from_employee(self):
        self.sign_in(self.employee)
        response=self.client.get('/record/')
        self.assertContains(response,'Ghi nhật ký chăm sóc')
        self.assertContains(response,'Lịch sử phiếu đã gửi')
        self.assertNotContains(response,'/operations/new/income/')
        self.assertEqual(self.client.get('/operations/new/?group=finance').status_code,403)
        self.assertEqual(self.client.post('/operations/new/income/',{}).status_code,403)

    def test_finance_picker_only_has_finance(self):
        self.sign_in()
        response=self.client.get('/finance/new/')
        self.assertContains(response,'/finance/new/income/')
        self.assertNotContains(response,'/operations/new/loss/')

    def test_role_initials_and_eight_top_level_items(self):
        for user,initials in [(self.owner,'CT'),(self.manager,'QL'),(self.employee,'NV')]:
            self.sign_in(user)
            response=self.client.get('/')
            self.assertEqual(response.context['role_initials'],initials)
            self.assertLessEqual(len(response.context['nav']),8)
            self.assertEqual(sum(item['active'] for item in response.context['nav']),1)

    def test_nav_new_detail_edit_and_finance(self):
        self.sign_in()
        op=self.operation('income',user=self.owner)
        submit_operation(op,self.owner,submit=False)
        for route,expected in [(f'/batches/{self.batch.pk}/','livestock'),(f'/batches/{self.batch.pk}/edit/','livestock'),
            ('/species/new/','settings'),('/operations/new/income/','finance'),(f'/operations/{op.pk}/','finance'),
            (f'/operations/{op.pk}/edit/','finance'),('/operations/?group=finance','finance')]:
            with self.subTest(route=route):
                response=self.client.get(route)
                self.assertEqual(response.status_code,200)
                self.assertEqual([n['key'] for n in response.context['nav'] if n['active']],[expected])

    def test_context_back_filters_and_external_return(self):
        self.sign_in()
        response=self.client.get('/finance/?status=pending&page=1')
        self.assertEqual(response.context['reset_url'],'/finance/')
        self.assertTrue(response.context['has_filters'])
        self.assertTrue(response.context['create_url'].startswith('/finance/new/'))
        response=self.client.get('/operations/new/loss/',{'return_to':'https://evil.example/'})
        self.assertEqual(response.context['cancel_url'],'/operations/')

    def test_return_url_rejects_slash_backslash_control(self):
        request=RequestFactory().get('/')
        for value in ['//evil.example','/\\evil.example','/\nevil','https://evil.example']:
            self.assertEqual(internal_url(request,value,'/batches/'),'/batches/')

    def test_invalid_dates_and_low_stock_filter(self):
        self.sign_in()
        for route in ['/batches/?from=2026-02-30','/operations/?from=2026-12-01&to=2026-01-01','/reports/?preset=custom&from=not-date']:
            self.assertEqual(self.client.get(route).status_code,200)
        self.item.min_quantity=250;self.item.save()
        response=self.client.get('/inventory/?low=1')
        self.assertEqual(len(response.context['rows']),1)

    def test_no_area_has_guidance_not_fake_empty_farm(self):
        self.manager_membership.areas.clear()
        self.sign_in(self.manager)
        for path in ['/','/batches/','/operations/new/loss/']:
            response=self.client.get(path)
            self.assertContains(response,'chưa được phân công khu vực')
        self.assertNotContains(self.client.get('/'),'Tài chính trong tháng')

    def test_owner_onboarding_counts_actual_data_and_later(self):
        from farm.models import Farm
        empty=Farm.objects.create(name='Farm QA mới')
        Membership.objects.create(user=self.owner,farm=empty,role='owner')
        self.sign_in()
        self.client.post('/farms/switch/',{'farm_id':empty.pk})
        self.assertRedirects(self.client.get('/'),'/onboarding/')
        response=self.client.get('/onboarding/')
        self.assertEqual(response.context['completed'],1)
        self.assertContains(response,'Tùy chọn')
        self.client.post('/onboarding/',{'action':'later'})
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/onboarding/').context['completed'],1)

    def test_empty_farm_prerequisite_returns_specific_actions(self):
        from farm.models import Farm
        empty=Farm.objects.create(name='Farm QA prerequisite')
        Membership.objects.create(user=self.owner,farm=empty,role='owner')
        self.sign_in();self.client.post('/farms/switch/',{'farm_id':empty.pk})
        self.assertContains(self.client.get('/batches/new/'),'Tạo khu nuôi')
        self.assertContains(self.client.get('/batches/new/'),'Tạo loài vật nuôi')
        self.assertContains(self.client.get('/care/new/'),'Tạo đàn / lứa nuôi')

    def test_loss_reason_maps_to_existing_description_and_draft_preserves_date(self):
        self.sign_in(self.employee)
        response=self.client.post('/operations/new/loss/',self.loss_data(action='draft'))
        self.assertEqual(response.status_code,302)
        op=Operation.objects.get(kind='loss')
        self.assertEqual(op.description,'Bệnh dịch')
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,100)
        response=self.client.get(f'/operations/{op.pk}/edit/')
        self.assertEqual(response.context['form']['loss_reason'].value(),'Bệnh dịch')
        self.assertEqual(response.context['form']['date'].value(),op.date)

    def test_other_reason_allows_blank_note(self):
        self.sign_in(self.employee)
        response=self.client.post('/operations/new/loss/',self.loss_data(loss_reason='Khác'))
        self.assertEqual(response.status_code,302)
        self.assertEqual(Operation.objects.get(kind='loss').description,'')

    def test_invalid_quantity_does_not_save(self):
        self.sign_in(self.employee)
        for qty in ['0','-1','101','1.5']:
            response=self.client.post('/operations/new/loss/',self.loss_data(quantity=qty))
            self.assertEqual(response.status_code,200)
            self.assertIn('quantity',response.context['form'].errors)
        self.assertFalse(Operation.objects.exists())

    def test_blank_required_quantity_but_count_zero_is_valid(self):
        self.sign_in()
        self.assertIsNone(self.client.get('/operations/new/loss/').context['form']['quantity'].value())
        self.assertEqual(self.client.get('/operations/new/stock_count/').context['form']['quantity'].value(),0)

    def test_prefill_last_batch_and_forbidden_context(self):
        self.sign_in(self.employee)
        session=self.client.session;session[f'recent_batch_{self.farm.pk}']=self.batch.pk;session.save()
        self.assertEqual(self.client.get('/operations/new/loss/').context['form']['batch'].value(),self.batch.pk)
        for batch in [self.foreign_batch,self.outside_batch]:
            self.assertEqual(self.client.get('/operations/new/loss/',{'batch':batch.pk}).status_code,404)
        session=self.client.session;session[f'recent_batch_{self.farm.pk}']=self.outside_batch.pk;session.save()
        self.assertIsNone(self.client.get('/operations/new/loss/').context['form']['batch'].value())

    def test_loss_history_scope_order_and_pending_balance(self):
        self.sign_in(self.employee)
        op=self.operation(quantity=5);submit_operation(op,self.employee)
        data=self.client.get('/ui/loss-history/',{'batch':self.batch.pk}).json()
        self.assertEqual(data['history'][0]['status'],'pending')
        self.assertEqual(self.client.get('/ui/loss-history/',{'batch':self.foreign_batch.pk}).status_code,404)
        self.assertEqual(self.client.get('/ui/loss-history/',{'batch':self.outside_batch.pk}).status_code,404)
        self.batch.refresh_from_db();self.assertEqual(self.batch.current_quantity,100)

    def test_local_date_year_boundary(self):
        from datetime import date
        self.sign_in()
        with patch('farm.views.timezone.localdate',return_value=date(2027,1,1)):
            self.assertEqual(self.client.get('/ui/local-dates/').json(),{'today':'2027-01-01','yesterday':'2026-12-31'})

    def test_report_tabs_finance_scope_and_excel(self):
        self.sign_in()
        response=self.client.get('/reports/?tab=stock')
        self.assertEqual(len(response.context['reports']),1)
        self.assertEqual(response.context['report_tab'],'stock')
        from openpyxl import load_workbook
        from io import BytesIO
        wb=load_workbook(BytesIO(self.client.get('/export/reports/?tab=stock').content))
        values=[v for ws in wb for row in ws.values for v in row]
        self.assertIn('Nhập — xuất — tồn kho',values)
        self.assertNotIn('Thu chi & chi phí sử dụng',values)
        self.sign_in(self.manager)
        self.assertEqual(self.client.get('/reports/?tab=finance').status_code,403)

    def test_quick_period_month_and_year_boundary(self):
        from datetime import date
        request=RequestFactory().get('/reports/?preset=previous')
        with patch('farm.report_ui.timezone.localdate',return_value=date(2027,1,1)):
            _,_,start,end=normalized_request(request)
        self.assertEqual(start,date(2026,12,1));self.assertEqual(end,date(2026,12,31))

    def test_finance_kpi_chart_excel_matches_approved_not_pending(self):
        op=self.operation('income',user=self.owner,amount=37500,quantity=3,unit_price=12500)
        submit_operation(op,self.owner);review_operation(op,self.owner,'approve')
        submit_operation(self.operation('income',user=self.owner,amount=10000,quantity=0),self.owner)
        self.sign_in()
        response=self.client.get('/reports/?tab=finance')
        self.assertEqual(response.context['kpis'][0]['value'],'37.500')
        self.assertEqual(response.context['charts'][0]['points'][0]['display'],'37.500')
        from openpyxl import load_workbook
        from io import BytesIO
        wb=load_workbook(BytesIO(self.client.get('/export/reports/?tab=finance').content))
        self.assertTrue(any(v in (37500,'37.500') for ws in wb for row in ws.values for v in row))

    def test_decimal_half_up_matches_ledger(self):
        import uuid
        self.sign_in()
        response=self.client.post('/operations/new/income/',{'area':self.area.pk,'category':self.income_category.pk,
            'date':timezone.localdate().isoformat(),'quantity':'0.005','unit':'tấn','unit_price':'25','amount':'0.13',
            'description':'Kiểm tra làm tròn tiền','token':str(uuid.uuid4()),'action':'submit'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(Operation.objects.get(kind='income').amount,Decimal('0.13'))

    @override_settings(DEBUG=False)
    def test_branded_errors(self):
        self.sign_in(self.employee)
        self.assertContains(self.client.get('/people/new/'),'Bạn chưa có quyền',status_code=403)
        self.assertContains(self.client.get('/not-a-route/'),'Không tìm thấy trang',status_code=404)


class V3AuthenticationTests(FarmTestCase):
    def login(self, value, method='account', password='Test-only-123!'):
        self.client.logout()
        return self.client.post('/accounts/login/',{'username':value,'password':password,'login_method':method})

    def owner_session(self):
        self.client.force_login(self.owner)
        session=self.client.session;session['farm_id']=self.farm.pk;session.save()

    def test_old_username_and_employee_code_both_work(self):
        self.assertEqual(self.login('employee').status_code,302)
        self.assertEqual(self.login('employee','employee').status_code,302)

    def test_existing_username_containing_uppercase_email_still_works(self):
        get_user_model().objects.create_user('Legacy@Example.test',password='Test-only-123!')
        self.assertEqual(self.login('Legacy@Example.test').status_code,302)

    def test_new_staff_without_email_must_change_initial_password(self):
        from farm.models import AccountSecurityState
        self.owner_session()
        response=self.client.post('/people/new/',{'username':'staff_without_email','full_name':'Nhân viên QA',
            'password':'Initial-Staff-Secret-829!','role':'employee','areas':[self.area.pk],'active':'on'})
        self.assertEqual(response.status_code,302)
        user=get_user_model().objects.get(username='staff_without_email')
        self.assertTrue(AccountSecurityState.objects.get(user=user).must_change_password)
        self.login(user.username,password='Initial-Staff-Secret-829!')
        self.assertRedirects(self.client.get('/'),'/accounts/password/')
        self.assertEqual(self.client.get('/accounts/password/').context['role_initials'],'NV')
        response=self.client.post('/accounts/password/',{'old_password':'Initial-Staff-Secret-829!',
            'new_password1':'Private-Staff-Secret-731!','new_password2':'Private-Staff-Secret-731!'})
        self.assertEqual(response.status_code,302)
        self.assertFalse(AccountSecurityState.objects.get(user=user).must_change_password)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertTrue(AuditLog.objects.filter(action='access.password_change',actor=user).exists())

    def test_linked_phone_and_email_only(self):
        self.employee_membership.phone='0901234567';self.employee_membership.save()
        self.assertEqual(self.login('0901234567','phone').status_code,200)
        self.assertEqual(self.login(self.employee.email).status_code,200)
        LoginAlias.objects.create(kind='phone',value='+84901234567',user=self.employee,issued_by=self.owner)
        LoginAlias.objects.create(kind='email',value=self.employee.email,user=self.employee,issued_by=self.owner)
        self.assertEqual(self.login('090 123 4567','phone').status_code,302)
        self.assertEqual(self.login('+84901234567','phone').status_code,302)
        self.assertEqual(self.login(self.employee.email).status_code,302)

    def test_normalization_duplicate_inactive_revoke(self):
        self.assertEqual(normalize_phone('0901-234-567'),'+84901234567')
        with self.assertRaises(ValidationError):normalize_phone('123')
        alias=LoginAlias.objects.create(kind='phone',value='+84901234567',user=self.employee)
        with self.assertRaises(IntegrityError),transaction.atomic():
            LoginAlias.objects.create(kind='phone',value=alias.value,user=self.manager)
        alias.active=False;alias.save()
        self.assertEqual(self.login('0901234567','phone').status_code,200)
        self.employee.is_active=False;self.employee.save()
        self.assertEqual(self.login('employee').status_code,200)

    def test_wrong_and_unknown_have_same_error(self):
        known=self.login('employee',password='incorrect').context['form'].non_field_errors()
        unknown=self.login('nonexistent',password='incorrect').context['form'].non_field_errors()
        self.assertEqual(list(known),list(unknown))

    def test_rate_limit_expires(self):
        for _ in range(8):self.login('employee',password='incorrect')
        self.assertEqual(self.login('employee').status_code,200)
        AuthenticationAttempt.objects.update(started_at=timezone.now()-timedelta(minutes=16))
        self.assertEqual(self.login('employee').status_code,302)

    def test_external_next_rejected(self):
        response=self.client.post('/accounts/login/?next=https://evil.example/',{'username':'owner','password':'Test-only-123!'})
        self.assertEqual(response.url,'/')

    def test_alias_owner_reauth_and_audit(self):
        self.owner_session()
        url=f'/people/{self.employee_membership.pk}/access/'
        data={'action':'link','kind':'phone','value':'0901234567','confirmed':'on','owner_password':'incorrect'}
        self.assertEqual(self.client.post(url,data).status_code,200)
        self.assertFalse(LoginAlias.objects.exists())
        data['owner_password']='Test-only-123!'
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertTrue(LoginAlias.objects.filter(user=self.employee,value='+84901234567').exists())
        self.assertTrue(AuditLog.objects.filter(action='access.alias_link').exists())

    def test_manager_cannot_provision_and_shared_user_protected(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(f'/people/{self.employee_membership.pk}/access/').status_code,403)
        Membership.objects.create(user=self.employee,farm=self.other_farm,role='manager')
        self.owner_session()
        self.assertEqual(self.client.get(f'/people/{self.employee_membership.pk}/access/').status_code,403)

    def test_staff_recovery_one_use_password_change_and_old_session_invalidated(self):
        employee_client=Client();employee_client.force_login(self.employee)
        self.owner_session()
        response=self.client.post(f'/people/{self.employee_membership.pk}/access/',{'action':'recover',
            'owner_password':'Test-only-123!','confirmed':'on'})
        code=response.context['recovery_code']
        self.assertTrue(code)
        self.assertNotEqual(StaffRecovery.objects.get().token_digest,code)
        data={'code':code,'new_password1':'New-Staff-Password-447!','new_password2':'New-Staff-Password-447!'}
        self.client.logout()
        self.assertEqual(self.client.post('/accounts/recover-staff/',data).status_code,302)
        self.assertEqual(self.client.post('/accounts/recover-staff/',data).status_code,200)
        self.assertEqual(employee_client.get('/').status_code,302)
        self.employee.refresh_from_db();self.assertTrue(self.employee.check_password(data['new_password1']))
        self.assertTrue(AuditLog.objects.filter(action='access.recovery_use').exists())

    def test_recovery_expired_or_issuer_revoked_is_rejected(self):
        from farm.authentication import token_digest
        recovery=StaffRecovery.objects.create(user=self.employee,issued_by=self.owner,farm=self.farm,
            token_digest=token_digest('test-code'),expires_at=timezone.now()-timedelta(seconds=1))
        data={'code':'test-code','new_password1':'New-Staff-Password-447!','new_password2':'New-Staff-Password-447!'}
        self.assertEqual(self.client.post('/accounts/recover-staff/',data).status_code,200)
        recovery.expires_at=timezone.now()+timedelta(minutes=15);recovery.save()
        self.owner_membership.active=False;self.owner_membership.save()
        self.assertEqual(self.client.post('/accounts/recover-staff/',data).status_code,200)
        self.employee.refresh_from_db();self.assertTrue(self.employee.check_password('Test-only-123!'))
