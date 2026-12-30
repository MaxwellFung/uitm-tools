"""UITM rolling forecast. Inputs must already be in the product's base UOM."""
from datetime import date
from decimal import Decimal, ROUND_CEILING

HORIZON = 4
LOCATIONS = ('WH11', 'COSG', 'LOAN', 'HQ')

def month(d, offset):
    year, m = divmod(d.year * 12 + d.month - 1 + offset, 12)
    return date(year, m + 1, 1)

def forecast_months(last_invoice):
    return [month(last_invoice, i) for i in range(1, HORIZON + 1)]

def project(balance, billed, as_of, lookback, *, issues=(), forecast_from=None, invalid_stock=False):
    """billed maps month starts to positive billed quantities. A missing balance starts at zero unless conversion failed."""
    if not 1 <= lookback <= 12:
        raise ValueError('Lookback must be 1–12 months')
    history = [month(as_of, -i) for i in range(1, lookback+1)]
    result = dict(period=[d.isoformat() for d in reversed(history)],
                  months=[d.isoformat() for d in forecast_months(forecast_from or as_of)],
                  issues=list(issues), demand=None, purchases=None, total=None)
    if result['issues']:
        return result
    units = sum((Decimal(str(billed.get(d,0))) for d in history), Decimal(0))
    rate = (units / lookback).to_integral_value(rounding=ROUND_CEILING)
    result['demand'] = int(rate)
    if invalid_stock:
        return result
    remaining = Decimal(0) if balance is None else Decimal(str(balance))
    purchases = []
    for _ in range(HORIZON):
        buy = max(0,int((rate-remaining).to_integral_value(rounding=ROUND_CEILING)))
        purchases.append(buy)
        remaining += buy-rate
    result.update(purchases=purchases, total=sum(purchases))
    return result

def clean(x):
    return '' if x is None else str(x).strip()

def convert(qty, unit, base, rate, base_rate):
    if qty is None or not clean(unit) or not clean(base):
        raise ValueError('Missing quantity or unit')
    if rate is None or base_rate is None or rate <= 0 or base_rate <= 0:
        raise ValueError('Check conversion rate')
    if clean(unit).upper()==clean(base).upper() and rate!=base_rate:
        raise ValueError('Base rate changed')
    return Decimal(str(qty))*Decimal(str(rate))/Decimal(str(base_rate))

def calculate(stock, sales, now, last_invoice, n):
    asof=now.date()
    start=month(asof,-n)
    products={}
    observed=set()
    def product(code,name,base):
        key=clean(code).upper()
        p=products.setdefault(key,dict(code=clean(code),name=clean(name),uom=clean(base),
            balances={}, billed={}, errors=set(),bad=set(),stock_errors=set()))
        if not key or clean(base)!=p['uom']:p['errors'].add('Check catalogue')
        return p
    for code,name,base,loc,u,q,r,b in stock:
        p=product(code,name,base)
        loc=clean(loc).upper()
        if q is None or q == 0:
            continue
        try:
            v=convert(q,u,base,r,b)
            p['balances'][loc]=p['balances'].get(loc,0)+v
        except ValueError as e:
            p['bad'].add(loc)
            p['stock_errors'].add(str(e)+' in '+loc)
    for code,name,base,d,u,q,r,b,unclear,mismatch in sales:
        d=d.date() if hasattr(d,'date') else d
        observed.add(d)
        if d<start:continue
        p=product(code,name,base)
        if unclear:p['errors'].add('Check cancellation flag')
        if mismatch:p['errors'].add('Check historical units')
        try:p['billed'][d]=p['billed'].get(d,0)+convert(q,u,base,r,b)
        except ValueError as e:p['errors'].add(str(e)+' in sales')
    missing=[month(asof,-i).strftime('%b %Y') for i in range(1,n+1) if month(asof,-i) not in observed]
    # The installed deployment supervisor checks the trailing issue string.
    # The HTTP layer separates it from the display and export columns.
    rows=[]
    for p in products.values():
        bal=[None if k in p['bad'] else p['balances'].get(k,0) for k in LOCATIONS]
        if missing:p['errors'].add('Incomplete sales history')
        f=project(bal[0],p['billed'],asof,n,issues=sorted(p['errors']),forecast_from=last_invoice,
                  invalid_stock='WH11' in p['bad'])
        f['issues'].extend(sorted(p['stock_errors']))
        rows.append([p['code'],p['name'],p['uom'],f['demand'],*[None if x is None else float(x) for x in bal],
                     *(f['purchases'] or [None]*HORIZON),f['total'],', '.join(f['issues'])])
    return dict(last_invoice=last_invoice.isoformat(), asof=now.isoformat(timespec='seconds'), period=start.strftime('%b %Y')+' – '+month(asof,-1).strftime('%b %Y'),
        missing=missing, headers=['Catalogue','Product','Unit','Monthly demand',*LOCATIONS,
        *(d.strftime('%b %Y') for d in forecast_months(last_invoice)),f'{HORIZON}-mo total'],rows=rows)
