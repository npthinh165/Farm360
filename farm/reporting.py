"""Period reports roll forward signed ledger effects, including dated reversals."""
from decimal import Decimal

from django.utils.dateparse import parse_date

ZERO = Decimal('0')


def safe_date(value):
    try:
        return parse_date(value)
    except (ValueError, TypeError):
        return None


def period(request):
    return safe_date(request.GET.get('from', '')), safe_date(request.GET.get('to', ''))


def inside(day, start, end):
    return (not start or day >= start) and (not end or day <= end)


def initial_in_period(batch, start, end):
    """Opening animals enter the selected period on the cycle's start date."""
    return batch.initial_quantity if start and inside(batch.start_date, start, end) else ZERO


def balance_rows(objects, operations, section, start=None, end=None):
    rows = []
    entries = list(operations.filter(status='approved'))
    for obj in objects:
        key = str(obj.pk)
        current = obj.quantity if section == 'inventory' else obj.current_quantity
        changes = []
        for op in entries:
            effect = op.effects.get(section, {}).get(key)
            if effect is not None:
                delta = Decimal(str(effect.get('quantity', '0') if section == 'inventory' else effect))
                changes.append((op.date, delta, op.kind))
        initial = current - sum((delta for _, delta, _ in changes), ZERO)
        added_initial = ZERO
        if section == 'batches':
            added_initial = initial_in_period(obj, start, end)
            if (start and obj.start_date >= start) or (end and obj.start_date > end):
                initial = ZERO
        opening = initial + sum((delta for day, delta, _ in changes if start and day < start), ZERO)
        increase = added_initial + sum((delta for day, delta, _ in changes if inside(day, start, end) and delta > 0), ZERO)
        decrease = -sum((delta for day, delta, _ in changes if inside(day, start, end) and delta < 0), ZERO)
        rows.append((obj, opening, increase, decrease, opening + increase - decrease))
    return rows
