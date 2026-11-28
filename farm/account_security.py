"""Controlled identifier provisioning and one-use staff recovery, without SMS claims."""
import secrets
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.cache import never_cache

from .authentication import normalize_phone, token_digest, attempt_keys, reserve_attempt
from .models import AccountSecurityState, AuthenticationAttempt, AuditLog, LoginAlias, Membership, StaffRecovery
from .permissions import require


class ProvisionForm(forms.Form):
    kind = forms.ChoiceField(label='Loại định danh', choices=[('phone', 'Số điện thoại'), ('email', 'Email')])
    value = forms.CharField(label='Định danh cần liên kết', max_length=254)
    owner_password = forms.CharField(label='Mật khẩu hiện tại của bạn', widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}))
    confirmed = forms.BooleanField(label='Tôi đã đối chiếu đúng người nhận và quyền sử dụng số điện thoại/email này bằng kênh trực tiếp.')

    def clean(self):
        data = super().clean()
        if data.get('value'):
            if data.get('kind') == 'phone':
                data['value'] = normalize_phone(data['value'])
            else:
                data['value'] = forms.EmailField().clean(data['value']).lower()
        return data


class ReauthenticateForm(forms.Form):
    owner_password = forms.CharField(label='Mật khẩu hiện tại của bạn', widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}))
    confirmed = forms.BooleanField(label='Tôi đã đối chiếu đúng người nhận và sẽ giao mã qua kênh riêng an toàn.')


def controlled_member(request, pk):
    require(request.membership, 'people')
    member = get_object_or_404(Membership.objects.select_related('user'), farm=request.membership.farm, pk=pk, active=True)
    if not member.user_id:
        raise PermissionDenied('Hồ sơ này chưa có tài khoản đăng nhập.')
    # A farm owner cannot take over a shared global account or another owner.
    if member.user_id != request.user.pk and (member.role == 'owner' or
            Membership.objects.filter(user=member.user, active=True).exclude(farm=member.farm).exists()):
        raise PermissionDenied('Tài khoản có quyền ở cơ sở khác cần tự quản lý định danh hoặc dùng khôi phục email.')
    return member


def reauthenticated(request, form):
    if not form.is_valid():
        return False
    keys = attempt_keys(request, 'owner', str(request.user.pk), purpose='reauth')
    allowed = reserve_attempt(keys)
    valid = request.user.check_password(form.cleaned_data['owner_password'])
    if not allowed or not valid:
        form.add_error('owner_password', 'Không xác thực được. Kiểm tra mật khẩu hoặc thử lại sau 15 phút.')
        return False
    from django.db.models import F
    AuthenticationAttempt.objects.filter(key=keys[0][0]).delete()
    AuthenticationAttempt.objects.filter(key=keys[1][0], failures__gt=0).update(failures=F('failures')-1)
    return True


def account_audit(request, target, action, after):
    AuditLog.objects.create(farm=request.membership.farm, actor=request.user, action=action,
        object_type='user', object_id=str(target.pk), after=after)


class FarmPasswordChangeView(PasswordChangeView):
    @transaction.atomic
    def form_valid(self,form):
        response=super().form_valid(form)
        AccountSecurityState.objects.filter(user=self.request.user).update(must_change_password=False)
        members=Membership.objects.filter(user=self.request.user,active=True)
        member=members.filter(farm_id=self.request.session.get('farm_id')).first() or members.first()
        if member:
            AuditLog.objects.create(farm=member.farm,actor=self.request.user,action='access.password_change',object_type='user',
                object_id=str(self.request.user.pk),after={'password_changed':True})
        return response


@never_cache
@sensitive_post_parameters('owner_password')
def manage_access(request, pk):
    from .views import active_farm
    return active_farm(_manage_access)(request, pk)


def _manage_access(request, pk):
    member = controlled_member(request, pk)
    action = request.POST.get('action', 'link')
    form = (ProvisionForm if action == 'link' else ReauthenticateForm)(request.POST or None)
    recovery_code = None
    if request.method == 'POST' and reauthenticated(request, form):
        try:
            with transaction.atomic():
                if action == 'link':
                    kind, value = form.cleaned_data['kind'], form.cleaned_data['value']
                    if kind == 'email':
                        from django.contrib.auth import get_user_model
                        if get_user_model().objects.filter(username__iexact=value).exclude(pk=member.user_id).exists():
                            raise ValidationError('Định danh không thể liên kết. Hãy kiểm tra với người nhận.')
                    alias, created = LoginAlias.objects.get_or_create(kind=kind, value=value,
                        defaults={'user': member.user, 'issued_by': request.user})
                    if alias.user_id != member.user_id:
                        raise ValidationError('Định danh không thể liên kết. Hãy kiểm tra với người nhận.')
                    alias.active, alias.verified_at, alias.issued_by = True, timezone.now(), request.user
                    alias.save(update_fields=['active', 'verified_at', 'issued_by'])
                    account_audit(request, member.user, 'access.alias_link', {'kind': kind, 'alias_id': alias.pk, 'method': 'owner_reauthenticated_direct_check'})
                    messages.success(request, 'Đã liên kết định danh sau đối chiếu trực tiếp.')
                elif action == 'revoke':
                    alias = get_object_or_404(LoginAlias, pk=request.POST.get('alias_id'), user=member.user)
                    alias.active = False
                    alias.save(update_fields=['active'])
                    account_audit(request, member.user, 'access.alias_revoke', {'kind': alias.kind, 'alias_id': alias.pk})
                    messages.success(request, 'Đã thu hồi định danh. Quyền trang trại không thay đổi.')
                elif action == 'recover':
                    recovery_code = secrets.token_urlsafe(24)
                    StaffRecovery.objects.filter(user=member.user, used_at__isnull=True).update(used_at=timezone.now())
                    StaffRecovery.objects.create(user=member.user, token_digest=token_digest(recovery_code),
                        expires_at=timezone.now() + timedelta(minutes=15), issued_by=request.user, farm=member.farm)
                    account_audit(request, member.user, 'access.recovery_issue', {'expires_in_minutes': 15})
                else:
                    raise PermissionDenied
            if not recovery_code:
                return redirect(request.path)
        except (ValidationError, IntegrityError) as exc:
            form.add_error(None, str(exc) if isinstance(exc, ValidationError) else 'Định danh không thể liên kết.')
    aliases = list(LoginAlias.objects.filter(user=member.user))
    for alias in aliases:
        alias.revoke_form = ReauthenticateForm(request.POST if action=='revoke' and str(alias.pk)==request.POST.get('alias_id') else None,
            auto_id=f'revoke-{alias.pk}-%s')
    return render(request, 'registration/access.html', {'page_title': 'Định danh & khôi phục nhân viên',
        'target_member': member, 'form': form if action=='link' else ProvisionForm(),
        'reauth_form': ReauthenticateForm(request.POST if action=='recover' else None, auto_id='recover-%s'),
        'action_errors': form.errors, 'recovery_code': recovery_code,
        'aliases': aliases, 'cancel_url': '/people/', 'hide_bottom_nav': True})


@never_cache
@sensitive_post_parameters('code', 'new_password1', 'new_password2')
def recover_staff(request):
    code = request.POST.get('code', '').strip()
    form = None
    error = ''
    if request.method == 'POST':
        allowed = reserve_attempt(attempt_keys(request, 'recovery', token_digest(code), purpose='recovery'))
        with transaction.atomic():
            recovery = StaffRecovery.objects.select_for_update().filter(token_digest=token_digest(code), used_at__isnull=True,
                expires_at__gt=timezone.now(), user__is_active=True).select_related('user').first() if allowed else None
            valid_issuer = recovery and Membership.objects.filter(user=recovery.issued_by, user__is_active=True, farm=recovery.farm, role='owner', active=True).exists()
            valid_recipient = recovery and Membership.objects.filter(user=recovery.user, farm=recovery.farm, active=True).exists()
            shared = recovery and recovery.user_id != recovery.issued_by_id and Membership.objects.filter(user=recovery.user, active=True).exclude(farm=recovery.farm).exists()
            if recovery and valid_issuer and valid_recipient and not shared:
                form = SetPasswordForm(recovery.user, request.POST)
                if form.is_valid():
                    form.save()  # Hash changes invalidate all old Django sessions.
                    AccountSecurityState.objects.filter(user=recovery.user).update(must_change_password=False)
                    recovery.used_at = timezone.now()
                    recovery.save(update_fields=['used_at'])
                    AuditLog.objects.create(farm=recovery.farm, actor=recovery.user, action='access.recovery_use',
                        object_type='user', object_id=str(recovery.user_id), after={'old_sessions_invalidated': True})
                    messages.success(request, 'Đã đổi mật khẩu. Mã khôi phục đã hết hiệu lực; hãy đăng nhập bằng mật khẩu mới.')
                    return redirect('/accounts/login/')
            else:
                error = 'Mã không hợp lệ hoặc đã hết hạn. Liên hệ chủ trang trại để được cấp mã mới.'
    if form is None:
        from django.contrib.auth import get_user_model
        form = SetPasswordForm(get_user_model()())
    return render(request, 'registration/recover_staff.html', {'page_title': 'Khôi phục không có email', 'form': form,
        'recovery_error': error})
