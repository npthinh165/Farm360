from decimal import Decimal, ROUND_CEILING
from django import template
register=template.Library()
@register.filter
def vnd(value):
    try: return f"{Decimal(str(value)).quantize(Decimal('1'),rounding=ROUND_CEILING):,.0f}".replace(',','.')
    except (ValueError,ArithmeticError): return '—'
@register.filter
def quantity(value):
    try: return f"{Decimal(str(value)):,.3f}".rstrip('0').rstrip('.').translate(str.maketrans({',':'.','.':','}))
    except (ValueError,ArithmeticError): return '—'
