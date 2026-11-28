import time


class InitialPasswordMiddleware:
    """Only newly issued staff passwords require change; existing accounts are untouched."""
    def __init__(self,get_response):
        self.get_response=get_response

    def __call__(self,request):
        from .models import AccountSecurityState
        if request.user.is_authenticated:
            required=AccountSecurityState.objects.filter(user=request.user,must_change_password=True).exists()
            if required and request.path not in {'/accounts/password/','/accounts/password/done/','/accounts/logout/','/accounts/recover-staff/'} and not request.path.startswith('/static/'):
                from django.contrib import messages
                from django.shortcuts import redirect
                messages.info(request,'Hãy đổi mật khẩu ban đầu trước khi sử dụng trang trại. Mật khẩu mới chỉ do bạn biết.')
                return redirect('/accounts/password/')
        return self.get_response(request)


class SessionRefreshMiddleware:
    """Refresh an active session at most every five minutes.

    Session expiry is at most 30 minutes after its last refresh (25–30 minutes
    idle). Read-only pages no longer write the SQLite session table on every GET.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            now = int(time.time())
            if now - request.session.get('_last_touch', 0) >= 300:
                request.session['_last_touch'] = now
                request.session.set_expiry(1800)
        return self.get_response(request)
