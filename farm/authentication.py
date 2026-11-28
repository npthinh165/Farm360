"""Password authentication with explicit aliases and expiring shared rate limits."""
import hashlib
import re
from datetime import timedelta

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import AuthenticationAttempt, LoginAlias

LOGIN_ERROR = 'Thông tin đăng nhập không hợp lệ hoặc cần chờ ít phút. Vui lòng kiểm tra và thử lại.'


def normalize_phone(value):
    value = re.sub(r'[\s().-]', '', str(value))
    if re.fullmatch(r'0\d{9}', value):
        value = '+84' + value[1:]
    elif re.fullmatch(r'84\d{9}', value):
        value = '+' + value
    if not re.fullmatch(r'\+[1-9]\d{7,14}', value):
        raise ValidationError('Nhập số điện thoại dạng 0xxxxxxxxx hoặc +mã quốc gia.')
    if value.startswith('+84') and not re.fullmatch(r'\+84[35789]\d{8}', value):
        raise ValidationError('Số di động Việt Nam phải có 10 chữ số bắt đầu bằng 03, 05, 07, 08 hoặc 09.')
    return value


def normalize_identifier(method, value):
    value = str(value).strip()
    if method == 'phone':
        return normalize_phone(value)
    return value.lower() if '@' in value and method == 'account' else value


def attempt_keys(request, method, value, purpose='login'):
    # REMOTE_ADDR only: never trust a caller-supplied forwarded IP.
    ip = request.META.get('REMOTE_ADDR', '') if request else 'internal'
    values = [(purpose + ':identifier:' + method + ':' + value, 8), (purpose + ':ip:' + ip, 40)]
    return [(salted_hmac('farm360-auth-rate', key).hexdigest(), limit) for key, limit in values]


@transaction.atomic
def reserve_attempt(keys):
    now = timezone.now()
    rows = []
    for key, limit in sorted(keys):
        obj, _ = AuthenticationAttempt.objects.get_or_create(key=key)
        obj = AuthenticationAttempt.objects.select_for_update().get(pk=obj.pk)
        if obj.started_at <= now - timedelta(minutes=15):
            obj.started_at, obj.failures = now, 0
        rows.append((obj, limit))
    blocked = any(obj.failures >= limit for obj, limit in rows)
    for obj, limit in rows:
        obj.failures = min(obj.failures + 1, limit)
        obj.save(update_fields=['failures', 'started_at'])
    return not blocked


class FarmAuthenticationBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, login_method='account', **kwargs):
        if username is None or password is None:
            return None
        User = get_user_model()
        try:
            value = normalize_identifier(login_method, username)
        except ValidationError:
            value = str(username).strip()
        keys = attempt_keys(request, login_method, value)
        allowed = reserve_attempt(keys)
        user = None
        if allowed and login_method in {'account', 'employee'}:
            user = User.objects.filter(username=str(username).strip()).first()
            if user is None and login_method == 'account' and '@' in value:
                alias = LoginAlias.objects.filter(kind='email', value=value, active=True, verified_at__isnull=False).select_related('user').first()
                user = alias.user if alias else None
        elif allowed and login_method == 'phone':
            alias = LoginAlias.objects.filter(kind='phone', value=value, active=True, verified_at__isnull=False).select_related('user').first()
            user = alias.user if alias else None
        if user is None:
            User().set_password(password)  # Same password-hash work for unknown/inactive/limited identifiers.
            return None
        valid = user.check_password(password)
        if valid and self.user_can_authenticate(user):
            AuthenticationAttempt.objects.filter(key=keys[0][0]).delete()
            AuthenticationAttempt.objects.filter(key=keys[1][0], failures__gt=0).update(failures=F('failures') - 1)
            return user
        return None


class FarmAuthenticationForm(AuthenticationForm):
    login_method = forms.ChoiceField(label='Đăng nhập bằng', required=False,
        choices=[('account', 'Email / Tên TK'), ('phone', 'Số điện thoại'), ('employee', 'Mã nhân viên')], initial='account',
        widget=forms.RadioSelect)
    error_messages = {'invalid_login': LOGIN_ERROR, 'inactive': LOGIN_ERROR}

    def clean(self):
        username, password = self.cleaned_data.get('username'), self.cleaned_data.get('password')
        method = self.cleaned_data.get('login_method') or 'account'
        if username is not None and password:
            self.user_cache = authenticate(self.request, username=username, password=password, login_method=method)
            if self.user_cache is None:
                raise ValidationError(LOGIN_ERROR, code='invalid_login')
        return self.cleaned_data


def token_digest(value):
    return hashlib.sha256(value.encode()).hexdigest()
