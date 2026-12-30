"""Monthly commission from invoice lines and dated, allocated receipts in MYR."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from calendar import monthrange
from excel import stock_xlsx

PARTS = ['Standard','Reagent','LiverScan','Rental','Tender','Override']
UNITS = [5000,5000,5000,4000,6000,20000]
HEAD = ['Sales rep','Total RM','Standard','Reagent','LiverScan','Rental','Tender','Override',
        'Target','Sales','Achieved %','Earned %','Standard base','Pending RM','Excluded base','Adjustment']
DETAIL = ['Invoice','Date','Customer','Item','Type','GP %','Paid on','Base RM','Calculation','Status','Commission RM']


def num(x):
    return Decimal(str(x))


def cash(x):
    return num(x).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def cutoff(d):
    m = (d.month + 5) % 12 + 1
    y = d.year + int(d.month > 6)
    return date(y,m,min(d.day,monthrange(y,m)[1]))


def rate(year, sales, target, pair=None, manager=False):
    if not target or year not in (2026,2027):
        return None
    pct = num(sales)*100/target
    if manager:
        if year == 2026:
            return num(1 if pct >= 100 else .5 if pct >= 80 else .2)
        if 80 <= pct < 85:
            return None
        return num(.84 if pct >= 100 else .42 if pct >= 85 else 0)
    if year == 2026:
        return num(3 if pct >= 100 else 2 if pct >= 85 else 1 if pct >= 65 else 0)
    if pair:
        return num(pair[1] if pct >= 100 else pair[0] if pct >= 85 else 0)


def classify(line,policy):
    year = line['date'].year
    agent, item = line['agent'], line['item'].strip().upper()
    if agent == 'TENDER 999':
        return 'Tender' if line['customer'] in policy['excluded'][:1+(year>=2027)] else 'NIL'
    if agent in policy['nil']:
        return 'NIL'
    if item == 'REAGENT-T':
        return 'Reagent'
    if line.get('rental'):
        return 'Rental'
    if item in ('LS 001','LS 002','LS 002-L'):
        return 'LiverScan'
    return 'Standard'


def month_targets(policy,day):
    """Return principal rows and rep totals in roster order for one invoice year."""
    monthly=policy.get('monthly_targets',{}).get(day.isoformat()[:7])
    if monthly is not None:
        return {},[monthly.get(agent) for agent in policy['agents']]
    schedules=policy.get('targets_by_year')
    if schedules is None:
        schedule=policy
    else:
        schedule=schedules.get(str(day.year),{})
    table=schedule.get('targets',{})
    count=len(policy['names'])-1
    totals=[sum(group) for group in zip(*table.values(),strict=True)]
    if len(totals)>count:
        raise ValueError('Too many target columns')
    return table,totals+[None]*(count-len(totals))+[schedule.get('group_target')]


def roster_policy(policy):
    """Restore reps stored separately by older policies without shifting rate columns."""
    policy=dict(policy)
    agents=list(policy['agents'])
    names=list(policy['names'])
    for code in policy.pop('inactive',[]):
        if code not in agents:
            agents.insert(-1,code)
            names.insert(-1,code.rsplit(' ',1)[0].title() if code.split()[-1].isdigit() else code.title())
    return dict(policy,agents=agents,names=names)


def report(policy, lines, period, adjustments=()):
    policy=roster_policy(policy)
    first = date.fromisoformat(period+'-01')
    end = first.replace(day=monthrange(first.year,first.month)[1])
    names, agents = policy['names'], policy['agents']
    manager = len(names)-1
    table,targets=month_targets(policy,first)
    invoice_targets={first:targets}
    display_policy=dict(policy,targets=table,group_target=targets[manager])
    display_policy.pop('targets_by_year',None)
    display_policy.pop('monthly_targets',None)
    sales = defaultdict(int)
    annual = defaultdict(int)
    notes = set()
    if not table and all(t is None for t in targets):
        notes.add(f'{first.year} monthly targets are missing. Target-based commissions require review.')
    ledger = []
    seen = set()
    for raw in lines:
        d = date.fromisoformat(raw['date'])
        if d > end or raw.get('cancelled'):
            continue
        line = dict(raw,date=d,net=num(raw['net']))
        ident = (line['invoice'],line['line'])
        if ident in seen or line['net'] <= 0:
            raise ValueError('Duplicate line or nonpositive base')
        seen.add(ident)
        kind = classify(line,policy)
        if kind == 'NIL':
            continue
        if kind != 'Tender' and line['agent'] not in agents:
            notes.add('Unmapped sales agent · '+line['agent'])
            continue
        rep = agents.index(line['agent']) if kind != 'Tender' else None
        if rep == manager:
            rep = None
        override = kind == 'Standard' and not (d.year >= 2027 and line['customer'] in policy['excluded'])
        if kind == 'Standard':
            if rep is not None:
                sales[rep,d.replace(day=1)] += line['net']
            if override:
                sales[manager,d.replace(day=1)] += line['net']
            if d.year == first.year:
                annual[line['principal']] += line['net']
        ledger.append((line,kind,rep,override))
    def earned(i,d):
        pair = policy['rates'][i] if i < len(policy['rates']) else None
        month=d.replace(day=1)
        if month not in invoice_targets:
            invoice_targets[month]=month_targets(policy,month)[1]
        return rate(d.year,sales[i,month],invoice_targets[month][i],pair,i==manager)

    rows = []
    for i,name in enumerate(names):
        target, total = targets[i], sales[i,first]
        r = earned(i,first)
        rows.append(dict(name=name,agent=agents[i],target=target,sales=total,rate=r,
                         pct=num(total)*100/target if target else None,details=[],parts=dict.fromkeys(PARTS,0),
                         pending=0,excluded=0,base=0,adjustment=0,issues=[]))
        if r is None:
            rows[-1]['issues'].append('Missing target or rate tier')
    counts = defaultdict(int)
    for line,kind,rep,override in sorted(ledger,key=lambda x:(x[0]['date'],x[0]['invoice'],x[0]['line'])):
        d,net = line['date'],line['net']
        due = cutoff(d)
        gp = None if line.get('cost') is None else (net-num(line['cost']))*100/net
        events = []
        paid = num(0)
        for day,value in sorted(line['payments']):
            when = date.fromisoformat(day)
            if when > end:
                continue
            value = num(value)
            if value <= 0 or paid+value > net or when < d:
                raise ValueError('Invalid payment allocation')
            if when >= first:
                events.append((day,paid,value,'Late' if when>due else 'Payable'))
            paid += value
        if paid < net and (due >= first or d>=first):
            events.append(('',paid,net-paid,'Pending' if end<=due else 'Expired'))
        if line.get('review'):
            events = [(line.get('prepayment',''),0,net,'Review')]
        recipients = [] if rep is None else [(rep,kind)]
        if override or kind in ('Tender','Reagent','LiverScan'):
            recipients.append((manager,'Override' if override else kind))
        for i,part in recipients:
            row = rows[i]
            pct = earned(i,d)
            full = None
            fixed = part=='LiverScan' and i!=manager
            formula = 'Missing rate or target'
            if part == 'Reagent':
                tests = line.get('tests')
                formula = 'Missing test conversion'
                if tests is not None and num(tests)>0:
                    price = num('.075' if i==manager else '.15')
                    full = num(tests)*price
                    formula = f'{tests} tests × RM {price} × paid share'
            elif fixed:
                start = counts[i,d.year]
                n = line.get('units',0)
                formula = 'Check unit count, assignment or tier'
                if isinstance(n,int) and n>0:
                    counts[i,d.year] += n
                    if i < len(policy['units']) and start+n<=len(UNITS):
                        full = sum(UNITS[start:start+n])
                        formula = f'Units {start+1}–{start+n} · RM {full} on full payment'
            else:
                pct = {'Rental':num(2),'LiverScan':num(1),'Tender':num('.5')}.get(part,pct)
                if pct is not None:
                    full = net*pct/100
                    formula = f'Base × {pct}%'
            for day,before,value,state in events:
                payout = None
                calc = formula
                if line.get('review'):
                    state,calc = 'Review',line['review']
                    if calc not in row['issues']:
                        row['issues'].append(calc)
                elif gp is not None and gp < 15:
                    state = 'GP below 15%'
                if state == 'Review':
                    pass
                elif state in ('Late','Expired','GP below 15%'):
                    row['excluded'] += value
                    payout = 0
                elif gp is None or full is None:
                    state = 'Review'
                    if gp is None:
                        calc = 'Missing cost'
                    if calc not in row['issues']:
                        row['issues'].append(calc)
                else:
                    if fixed:
                        payout = full if before+value == net else 0
                        if before+value < net:
                            state = 'Part paid'
                    else:
                        payout = cash(full*(before+value)/net)-cash(full*before/net)
                    if state == 'Payable':
                        row['parts'][part] += payout
                        if part in ('Standard','Override'):
                            row['base'] += value
                    elif state == 'Pending':
                        row['pending'] += payout
                row['details'].append([line['invoice'],d.isoformat(),line['customer'],line['item'],part,
                                       gp,day,value,calc,state,payout])
    for adj in adjustments:
        if adj['period']==period:
            row=rows[agents.index(adj['agent'])]
            value=cash(adj['amount'])
            row['adjustment']+=value
            row['details'].append([adj['invoice'],'','','','Adjustment',None,'',None,adj['reason'],'Payable',value])
    for row in rows:
        row['total']=sum(row['parts'].values())+row['adjustment']
        row['values']=[row['name'],row['total'],*row['parts'].values(),row['target'],row['sales'],
                       row['pct'],row['rate'],row['base'],row['pending'],row['excluded'],row['adjustment']]
    pools=[]
    for name,t26,low,high,t27,award in policy['annual']:
        target = t26 if first.year==2026 else t27
        full_pool = high if first.year==2026 else award
        actual = annual[name]
        if first.year==2026:
            award = high if actual>=target else low if actual*5>=target*4 else 0
        elif actual<target:
            award = 0
        pools.append([name,target,actual,full_pool,award])
    return dict(period=period,rows=rows,notes=sorted(notes),pools=pools,policy=display_policy,
                head=HEAD,detailHead=DETAIL,units=UNITS)


def workbook(result):
    def cells(values):
        return [float(cash(v)) if isinstance(v,Decimal) else v for v in values]
    rows = [cells(r['values'])+[' / '.join(r['issues']),result['period'],result['source']] for r in result['rows']]
    rows += [[],['Rep',*DETAIL]]
    for row in result['rows']:
        rows.extend([row['name'],*cells(detail)] for detail in row['details'])
    rows += [[],['Principal','Annual target','Sales','Full pool','Indicative only'],*map(cells,result['pools'])]
    rows.extend([note] for note in result['notes'])
    return stock_xlsx(HEAD+['Review','Month','Source'],rows,'Commission')


def live_source(records, policy, period, current):
    """Group a single read of invoice lines and receipt allocations at month end."""
    lines, allocations, paid = {}, set(), defaultdict(int)
    months = set()
    until = period or current
    brands = {a[0].casefold():a[0] for a in policy['annual']}
    brands.update({k.casefold():v for k,v in policy.get('brand_map',{}).items()})
    def text(v):
        return str(v or '').strip()
    for (invoice, day, customer, agent, key, item, brand, unit, qty, net, cost,
         payment, allocation, value, credit, mismatch) in records:
        day = day.isoformat()[:10]
        months.add(day[:7])
        if payment:
            payment = payment.isoformat()[:10]
            months.add(payment[:7])
        if day[:7] > until:
            continue
        ident = (invoice,key)
        if ident not in lines:
            sku = text(item).upper()
            line = dict(invoice=text(invoice),date=day,customer=text(customer),agent=text(agent).upper(),
                        line=key,item=sku,principal=brands.get(text(brand).casefold(),text(brand)),
                        net=num(net),cost=cost if cost and cost>0 else None,payments=[])
            if sku=='REAGENT-T' and text(unit).upper()=='TEST':
                line['tests']=qty
            if sku in ('LS 001','LS 002','LS 002-L'):
                if sku in policy.get('rental_items',[]):
                    line['rental']=True
                elif sku=='LS 002-L':
                    line['review']='Verify rental classification'
                elif text(unit).upper()=='UNIT' and qty and int(qty)==qty:
                    line['units']=int(qty)
            if credit and credit.isoformat()[:7]<=until:
                line['review']='Credit applied to invoice'
            lines[ident]=line
        line=lines[ident]
        if allocation is None or (payment and payment[:7]>until):
            continue
        if allocation in allocations:
            raise ValueError('Duplicate allocation')
        allocations.add(allocation)
        if not payment or mismatch or not value or value<=0 or paid[ident]+value>line['net']:
            line['review']='Check receipt allocation'
        elif payment<day:
            line['review']='Payment before invoice'
            line['prepayment']=payment
        else:
            paid[ident]+=value
            line['payments'].append((payment,value))
    return dict(months=sorted(months),lines=list(lines.values()))
