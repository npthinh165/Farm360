"""Authenticate the single trusted Worker before rewriting host, scheme and client IP."""
import hmac
import ipaddress
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.db import connection

class TrustedWorkerMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        meta = request.META
        received = meta.pop('HTTP_X_FARM360_PROXY_SECRET', '')
        ip = meta.pop('HTTP_X_FARM360_CLIENT_IP', '')
        meta.pop('HTTP_X_FARM360_VERIFIED_HTTPS', None)
        # Check the original origin host, not an untrusted X-Forwarded-Host.
        if (meta.get('HTTP_HOST', '').lower() != settings.FARM360_ORIGIN_HOST or
                not hmac.compare_digest(str(received).encode(), settings.FARM360_PROXY_SECRET.encode())):
            response = HttpResponse('Farm360: access through the configured Cloudflare Worker.', status=403)
            response['Cache-Control'] = 'no-store'
            return response
        meta['HTTP_HOST'] = settings.FARM360_PUBLIC_HOST
        meta['SERVER_NAME'] = settings.FARM360_PUBLIC_HOST
        meta['SERVER_PORT'] = '443'
        meta['HTTP_X_FARM360_VERIFIED_HTTPS'] = 'https'
        for key in ('HTTP_X_FORWARDED_HOST','HTTP_X_FORWARDED_PROTO','HTTP_X_FORWARDED_PORT','HTTP_FORWARDED'):
            meta.pop(key, None)
        try:
            meta['REMOTE_ADDR'] = str(ipaddress.ip_address(ip))
        except ValueError:
            pass
        if request.path == '/__farm360_health/' and request.method in ('GET', 'HEAD'):
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT 1')
                result = JsonResponse({'status': 'ok', 'version': '13.2', 'database': 'reachable'})
            except Exception:
                result = JsonResponse({'status': 'unavailable'}, status=503)
            result['Cache-Control'] = 'no-store'
            return result
        if (request.path == '/accounts/password-reset/' and
                settings.EMAIL_BACKEND == 'django.core.mail.backends.dummy.EmailBackend'):
            response = HttpResponse('Khôi phục qua email chưa được cấu hình. Hãy liên hệ quản trị viên trang trại.', status=503)
            response['Cache-Control'] = 'no-store'
            return response
        result = self.get_response(request)
        result['Cache-Control'] = 'private, no-store'
        return result
