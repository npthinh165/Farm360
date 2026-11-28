"""Read-only lifecycle classification based on effective ledger, not destructive archiving."""
from django.db.models import OuterRef, Subquery, Q, DateField
from django.db.models.functions import Coalesce
from .models import Operation


def lifecycle(qs):
    sales = Operation.objects.filter(batch_id=OuterRef('pk'),kind='animal_out',status='approved',correction_of__isnull=True).exclude(corrections__status='approved').order_by('-date','-pk')
    closes = Operation.objects.filter(batch_id=OuterRef('pk'),kind='close',status='approved',correction_of__isnull=True).exclude(corrections__status='approved').order_by('-date','-pk')
    return qs.annotate(last_sale=Subquery(sales.values('date')[:1],output_field=DateField()), last_close=Subquery(closes.values('date')[:1],output_field=DateField())).annotate(history_date=Coalesce('last_sale','last_close','start_date'))


def history_condition():
    return Q(closed=True) | Q(current_quantity=0,last_sale__isnull=False)


def active(qs):
    return lifecycle(qs).exclude(history_condition()).filter(archived=False)


def history(qs):
    return lifecycle(qs).filter(history_condition())


def history_requested(request):
    return request.GET.get('tab')=='history' or request.GET.get('status')=='closed'


def is_history(batch):
    if batch.closed: return True
    if batch.current_quantity != 0: return False
    if hasattr(batch,'last_sale'): return batch.last_sale is not None
    return Operation.objects.filter(batch=batch,kind='animal_out',status='approved',correction_of__isnull=True).exclude(corrections__status='approved').exists()


def listing(request,qs):
    return history(qs) if history_requested(request) else active(qs)
