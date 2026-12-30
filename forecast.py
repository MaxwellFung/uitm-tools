"""UITM rolling forecast. Inputs must already be in the product's base UOM."""
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from fractions import Fraction
from math import ceil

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


# Six-month purchase planning in base units.
def project_item(item, history, months, buffer):
    # An absent month is unknown. The data provider must supply explicit sales zeros.
    sales = [item['sales'].get(m) for m in history]
    total = None if None in sales else sum(Fraction(v) for v in sales)
    average = None if total is None else Fraction(total) / len(history)
    target = None if average is None else max(0, average) * Fraction(buffer)
    stock = 0 if item['stock'] is None else item['stock']
    receipts = {m:Fraction(q) for m,q in item['incoming'].items()}
    obligations = {m:Fraction(q) for m,q in item['pending'].items()}
    if stock is not None:
        stock = Fraction(stock)
    incoming = sum(receipts.values())
    pending = sum(obligations.values())
    balance = stock + incoming - pending
    notes = list(item.get('notes', ()))
    if average is None:
        notes.append('Incomplete sales history')
    if item['stock'] is None and not item.get('blocked'):
        notes.append('Missing WH11 balance treated as zero')
    if item['price'] is None:
        notes.append('No AUD price')
    unscheduled = sum(v for m,v in receipts.items() if m is None or m < months[0])
    if unscheduled:
        notes.append(f'{unscheduled} incoming without a confirmed future date excluded from schedule')
    backlog = sum(v for m,v in obligations.items() if m is None or m < months[0])
    if backlog and None not in obligations:
        notes.append(f'{backlog} customer units due before the plan')
    if None in obligations:
        notes.append('Undated customer orders treated as overdue')
    schedule = []
    remaining = None if item.get("blocked") else stock
    for i, period in enumerate(months):
        due = obligations.get(period, 0)
        late = backlog if i == 0 else 0
        supply = receipts.get(period, 0)
        demand = None if average is None else max(average, due) + late
        closing = qty = None
        if remaining is not None and demand is not None:
            before = remaining + supply - demand
            step = item.get('increment', 1)
            qty = max(0, ceil((target - before) / step) * step)
            closing = before + qty
        schedule.append(dict(opening=remaining, supply=supply, due=due, overdue=late,
                             demand=demand, qty=qty, closing=closing))
        remaining = closing
    units = None if remaining is None else sum(m['qty'] for m in schedule)
    price = item['price']
    cost = None if price is None or units is None else (Decimal(str(price))*units).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    if item.get('blocked'):
        incoming = pending = None
        balance = stock = None
    return dict(code=item['code'], name=item['name'], supplier=item['supplier'], unit=item['unit'],
                price=price, price_source=item.get('price_source',''), sales=sales, total=total, average=average, stock=stock, incoming=incoming,
                pending=pending, balance=balance, coverage=balance/average if average and average > 0 and balance is not None else None,
                target=target, schedule=schedule, units=units, cost=cost, notes=notes)


def numeric(value):
    if isinstance(value, (Decimal, Fraction)):
        return float(value)
    if isinstance(value, list):
        return [numeric(v) for v in value]
    if isinstance(value, dict):
        return {k:numeric(v) for k,v in value.items()}
    return value


def route_receipts(items, mappings):
    """Move only outstanding receipts, in base units, before supplier filtering."""
    if not mappings:
        return items
    by_code = {row['code']: row for row in items}
    if len(by_code) != len(items) or mappings.keys() & set(mappings.values()):
        raise ValueError('Ambiguous purchase mapping')
    for origin, destination in mappings.items():
        if origin not in by_code or not by_code[origin]['incoming']:
            continue
        if destination not in by_code:
            raise ValueError('Missing sales item for mapped receipts')
        src, dst = by_code[origin], by_code[destination]
        if src['unit'] != 'VIAL' or dst['unit'] != 'VIAL' or src['supplier'] != dst['supplier']:
            raise ValueError('Verify mapped receipt units and supplier')
        receipts = dict(dst['incoming'])
        for period, quantity in src['incoming'].items():
            receipts[period] = receipts.get(period, 0) + quantity
        by_code[destination] = dict(dst, incoming=receipts, notes=[
            *dst.get('notes', ()), f"Includes incoming vials from {origin}"])
        by_code[origin] = dict(src, incoming={}, notes=[
            *src.get('notes', ()), f"Incoming vials assigned to {destination}"])
    return list(by_code.values())


def calculate_plan(source, options):
    anchor = source['invoice']
    history = [month(source['asof'], -i) for i in range(options.lookback, 0, -1)]
    months = [month(anchor, i) for i in range(1,7)]
    items = route_receipts(source['items'], source.get('receipt_map', {}))
    rows = [project_item(item, history, months, options.buffer)
            for item in items if not item.get('routing_only')
            and options.search.strip().casefold() in (item['code']+' '+item['name']+' '+item['supplier']).casefold()]
    return numeric(dict(rows=rows,
                        months=[d.strftime('%b %Y') for d in months],
                        history=[d.strftime('%b %Y') for d in history],
                        revision=source['revision'], asof=source['asof'].isoformat(),
                        invoice=anchor.isoformat(), source=source['label'], buffer=options.buffer))


def build_plan_source(stock, sales, now, latest, products, orders, pairs):
    """Combine the existing reporting views with normalized, read-only order data."""
    from hashlib import sha256
    asof = now.date()
    catalogue, rates = {}, {}
    def key(value):
        return clean(value).upper()

    for code, label, unit, base_rate, supplier, price, price_rate, origin, priced_on in products:
        code = key(code)
        if not code or code in catalogue:
            raise ValueError('Duplicate catalogue item')
        rates[code] = base_rate
        aud = None
        if price and price_rate and base_rate and min(price_rate,base_rate)>0:
            aud = (Decimal(str(price))*Decimal(str(base_rate))/Decimal(str(price_rate))).quantize(
                Decimal('0.01'), rounding=ROUND_HALF_UP)
        catalogue[code] = dict(code=code,name=clean(label) or code,unit=key(unit),
            supplier=clean(supplier) or 'Unassigned',stock=0,sales={},incoming={},pending={},
            notes=[],price=aud,price_source=(f'{origin} {str(priced_on)[:10]}' if aud is not None else ''))
    mappings = {key(src):key(dst) for src,dst in pairs}
    if len(mappings)!=len(pairs) or not mappings:
        raise ValueError('Verify receipt mapping')
    active = set()
    def lookup(raw):
        code=key(raw)
        active.add(code)
        if code not in catalogue:
            raise ValueError('Missing catalogue item')
        return catalogue[code]

    def block(row, message):
        row['blocked']=True
        if message not in row['notes']:
            row['notes'].append(message)

    for code,_,base,location,uom,q,factor,br in stock:
        if key(location)!='WH11' or not q:
            continue
        row=lookup(code)
        try:
            if key(base)!=row['unit'] or br!=rates[key(code)]:
                raise ValueError()
            row['stock']+=convert(q,uom,base,factor,br)
        except ValueError:
            block(row,'Verify warehouse units')

    history = [month(asof, -i) for i in range(1,13)]
    for code,_,base,period,uom,q,factor,br,unclear,mismatch in sales:
        row=lookup(code)
        period=month(period,0)
        try:
            if unclear or mismatch or key(base)!=row['unit'] or br!=rates[key(code)]:
                raise ValueError()
            value=convert(q,uom,base,factor,br)
            if row['sales'].get(period,0) is not None:
                row['sales'][period]=row['sales'].get(period,0)+value
        except ValueError:
            row['sales'][period]=None

    for code,kind,due,small,bad in orders:
        row=lookup(code)
        rate=rates[key(code)]
        if bad or not rate or rate<=0 or small is None or small<0:
            block(row,'Verify order units')
            continue
        period=month(due,0) if due else None
        if due and due<asof:
            period=min(period,month(latest,0))
        bucket=row['incoming' if kind=='PO' else 'pending']
        bucket[period]=bucket.get(period,0)+Decimal(str(small))/Decimal(str(rate))

    for src,dst in mappings.items():
        source,target=lookup(src),lookup(dst)
        target['notes'].append('Check pending orders against customer commitments')
        if source.get('blocked'):
            block(target,'Verify bulk item units')
        if not source['sales'] and not source['stock'] and not source['pending'] and not source.get('blocked'):
            source['routing_only']=True
        # Bulk and retail prices can differ. Keep each price on its own item.
    rows=[]
    for code in sorted(active):
        row=catalogue[code]
        for period in history:
            row['sales'].setdefault(period,0)
        rows.append(row)
    # Use stable input ordering so unchanged data can be exported after a cache refresh.
    import json
    def stable(value):
        if isinstance(value,dict):
            return sorted((str(k),stable(v)) for k,v in value.items())
        if isinstance(value,list):
            return [stable(v) for v in value]
        return str(value)
    payload=json.dumps(stable([asof,latest,rows,mappings]),ensure_ascii=False)
    return dict(items=rows,receipt_map=mappings,asof=asof,invoice=latest,label='AutoCount',
                revision=sha256(payload.encode()).hexdigest())
