"""V3 navigation/presentation helpers; business writes stay in services."""
from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl
from django.utils.http import url_has_allowed_host_and_scheme

GROUPS = {'finance': ('income', 'expense'), 'stock': ('stock_in', 'stock_out', 'stock_count'),
          'livestock': ('animal_in', 'animal_out', 'loss', 'transfer', 'close')}
STATUS_TONES = {'approved': 'success', 'active': 'success', 'resolved': 'success',
    'pending': 'warning', 'open': 'warning', 'in_progress': 'info', 'needs_info': 'info',
    'rejected': 'danger', 'critical': 'danger', 'high': 'danger', 'medium': 'warning',
    'low': 'neutral', 'draft': 'neutral', 'cancelled': 'neutral', 'closed': 'neutral',
    'dead': 'danger', 'sold': 'neutral'}

def operation_group(kind):
    return next((group for group, kinds in GROUPS.items() if kind in kinds), '')

def internal_url(request, value, fallback='/'):
    if (value and value.startswith('/') and not value.startswith('//') and '\\' not in value
            and not any(ord(c) < 32 for c in value)
            and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}, require_https=request.is_secure())):
        return value
    return fallback

def clean_return(value, strip_modal=True):
    if not value: return ''
    parts=urlsplit(value)
    return urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode([(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True) if k not in ({'return_to','next','modal'} if strip_modal else {'return_to','next'})]),''))

def return_url(request, fallback='/'):
    value=request.POST.get('return_to') or request.GET.get('return_to') or request.GET.get('next')
    try:
        return clean_return(internal_url(request,value,fallback))
    except ValueError:
        return fallback

def with_return(url, target):
    url=clean_return(url,strip_modal=False)
    target=clean_return(target)
    return url + ('&' if '?' in url else '?') + urlencode({'return_to': target})

def detail_back(request, fallback, allowed=()):
    target=return_url(request,fallback)
    path=urlsplit(target).path
    if path in {urlsplit(fallback).path,*allowed}:
        return target
    return fallback

def reset_url(request):
    keep = {key: request.GET[key] for key in ('group', 'tab') if request.GET.get(key)}
    return request.path + ('?' + urlencode(keep) if keep else '')

def operation_url(kind, pk=None, edit=False):
    root = '/finance/' if operation_group(kind) == 'finance' else '/operations/'
    return root + (f'{pk}/' + ('edit/' if edit else '') if pk is not None else f'new/{kind}/')

def operation_list_url(kind):
    group = operation_group(kind)
    return '/finance/' if group == 'finance' else '/inventory/transactions/' if group == 'stock' else '/operations/'

def finance_group(request):
    return request.path.startswith('/finance/') or request.GET.get('group') == 'finance'

def resource_section(request):
    part = request.path.strip('/').split('/')[0]
    if part == 'finance':
        return 'finance'
    if part == 'operations':
        kind = getattr(request, 'operation_kind', None)
        group = operation_group(kind) if kind else request.GET.get('group', '')
        return 'finance' if group == 'finance' else 'inventory' if group == 'stock' else 'activities'
    return {'': 'dashboard', 'batches': 'livestock', 'animals': 'livestock', 'livestock': 'livestock',
        'care': 'activities', 'incidents': 'activities', 'inventory': 'inventory',
        'reports': 'reports', 'people': 'people'}.get(part, 'settings')
