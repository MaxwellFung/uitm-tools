"""Six-month required receipts. All input quantities and prices use base units."""
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from math import ceil
from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from forecast import month
from excel import stock_xlsx


class PlanRequest(BaseModel):
    lookback: int = Field(default=11, ge=1, le=12)
    buffer: Literal[1.5, 2] = 2
    model_config = ConfigDict(extra="forbid")
    supplier: str = ''
    search: str = Field(default='', max_length=120)
    revision: str = ''


def project_item(item, history, months, buffer):
    # An absent month is unknown. The data provider must supply explicit sales zeros.
    sales = [item['sales'].get(m) for m in history]
    total = None if None in sales else sum(sales)
    average = None if total is None else Fraction(total) / len(history)
    target = None if average is None else average * Fraction(buffer)
    stock = 0 if item['stock'] is None else item['stock']
    receipts, obligations = item['incoming'], item['pending']
    incoming = sum(receipts.values())
    pending = sum(obligations.values())
    balance = stock + incoming - pending
    notes = []
    if average is None:
        notes.append('Incomplete sales history')
    if item['stock'] is None:
        notes.append('Missing WH11 balance treated as zero')
    if item['price'] is None:
        notes.append('No AUD price')
    unscheduled = sum(v for m,v in receipts.items() if m is None or m < months[0])
    if unscheduled:
        notes.append(f'{unscheduled} incoming without a confirmed future date excluded from schedule')
    backlog = sum(v for m,v in obligations.items() if m is None or m < months[0])
    if None in obligations:
        notes.append('Undated customer orders treated as overdue')
    schedule = []
    remaining = stock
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
    return dict(code=item['code'], name=item['name'], supplier=item['supplier'], unit=item['unit'],
                price=price, sales=sales, total=total, average=average, stock=stock, incoming=incoming,
                pending=pending, balance=balance, coverage=balance/average if average else None,
                target=target, schedule=schedule, units=units, cost=cost, notes=notes)


def numeric(value):
    if isinstance(value, (Decimal, Fraction)):
        return float(value)
    if isinstance(value, list):
        return [numeric(v) for v in value]
    if isinstance(value, dict):
        return {k:numeric(v) for k,v in value.items()}
    return value


def calculate_plan(source, options):
    anchor = source['invoice']
    history = [month(source['asof'], -i) for i in range(options.lookback, 0, -1)]
    months = [month(anchor, i) for i in range(1,7)]
    items = source['items']
    rows = [project_item(item, history, months, options.buffer)
            for item in items if (not options.supplier or options.supplier == item['supplier'])
            and options.search.strip().casefold() in (item['code']+' '+item['name']).casefold()]
    return numeric(dict(rows=rows, suppliers=sorted({i['supplier'] for i in items}),
                        months=[d.strftime('%b %Y') for d in months],
                        history=[d.strftime('%b %Y') for d in history],
                        revision=source['revision'], asof=source['asof'].isoformat(),
                        invoice=anchor.isoformat(), source=source['label'], buffer=options.buffer))


def export_plan(plan):
    headers = ['Code','Product','Supplier','Unit',*plan['history'],'Sales total','Monthly average',
               'Price AUD','WH11','Incoming','Pending','Balance','Months covered','Buffer months',
               'Buffer units',*plan['months'],'6-mo new PO qty','Amount AUD','Warnings',
               'Source','As of','Latest invoice']
    rows = []
    for r in plan['rows']:
        rows.append([r['code'],r['name'],r['supplier'],r['unit'],*r['sales'],r['total'],r['average'],
                     r['price'],r['stock'],r['incoming'],r['pending'],r['balance'],r['coverage'],
                     plan['buffer'],r['target'],*[m['qty'] for m in r['schedule']],r['units'],r['cost'],
                     ', '.join(r['notes']),plan['source'],plan['asof'],plan['invoice']])
    return stock_xlsx(headers, rows, sheet_name='Chee San Stock Planning')


def install(app, authorize, snapshot):
    app.state.planning_enabled = True

    @app.post('/api/planning', dependencies=[Depends(authorize)])
    def plan(options: PlanRequest, export: bool=False):
        source = snapshot()
        if (options.revision or export) and options.revision != source['revision']:
            raise HTTPException(409, 'Snapshot changed')
        try:
            result = calculate_plan(source, options)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        if export:
            return Response(export_plan(result), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        return result
