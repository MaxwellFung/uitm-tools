"""Annual commission policies, invoice-month eligibility and dated receipts in MYR."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from calendar import monthrange
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from excel import stock_xlsx

DETAIL = ['Invoice','Date','Customer','Item','Type','GP %','Paid on','Base RM','Calculation','Status','Commission RM']
Amount = Annotated[float, Field(ge=0,le=1e12)]
Percent = Annotated[float, Field(ge=0,le=100)]
Label = Annotated[str, Field(min_length=1,max_length=100,pattern=r'^[^\x00-\x1f]+$')]
Codes = Annotated[list[Label],Field(max_length=500)]
Bands = Annotated[list[tuple[Amount,Percent | None]],Field(min_length=1,max_length=40)]


def num(x):
    return Decimal(str(x))


def cash(x):
    return num(x).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


class Settings(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True,allow_inf_nan=False)


class Person(Settings):
    name:Label
    code:Label
    targets:list[Amount | None]=Field(min_length=12,max_length=12)
    bands:Bands | None=None
    unitTarget:Amount | None=None


class Payment(Settings):
    kind:Literal['percent','unit','ladder','tier','off']='off'
    value:Amount=0
    target:Amount | None=None
    bands:Bands | None=None
    uom:Label='UNIT'
    amounts:list[Amount]=Field(default_factory=list,max_length=200)
    full:bool=False
    eligible:Codes=Field(default_factory=list)

    @model_validator(mode='after')
    def valid(self):
        if self.kind=='percent' and self.value>100:
            raise ValueError('A percentage cannot exceed 100%.')
        if self.kind=='tier':
            if not self.bands or not self.target:
                raise ValueError('Enter a positive monthly target and at least one checkpoint.')
            check_steps(self.bands,'Product sales')
        if self.kind=='ladder' and not self.amounts:
            raise ValueError('Enter at least one unit bonus.')
        return self


class Special(Settings):
    name:Label
    enabled:bool=True
    mode:Literal['replace','add']='replace'
    channel:Literal['any','sale','rental']='any'
    products:Codes=Field(default_factory=list)
    customers:Codes=Field(default_factory=list)
    agents:Codes=Field(default_factory=list)
    principals:Codes=Field(default_factory=list)
    exceptProducts:Codes=Field(default_factory=list)
    exceptCustomers:Codes=Field(default_factory=list)
    rep:Payment=Field(default_factory=Payment)
    manager:Payment=Field(default_factory=Payment)


class Pool(Settings):
    name:Label
    target:Amount
    steps:list[tuple[Amount,Amount]]=Field(min_length=1,max_length=40)


def check_steps(steps, title, start=True):
    if start and steps[0][0]!=0:
        raise ValueError(f'{title} must start at 0% achievement.')
    if any(a[0]>=b[0] for a,b in zip(steps,steps[1:])):
        raise ValueError(f'{title} checkpoints must increase without duplicates.')


class AnnualRules(Settings):
    year:int=Field(ge=2000,le=2199)
    people:list[Person]=Field(min_length=2,max_length=150)
    repBands:Bands
    managerBands:Bands
    gp:Percent=15
    window:int=Field(default=6,ge=0,le=60)
    full:bool=False
    ignored:Codes
    noOverride:Codes
    rentals:Codes
    uncertain:Codes
    specials:list[Special]=Field(max_length=60)
    pools:list[Pool]=Field(max_length=200)
    targets:dict[Label,list[Amount | None]]=Field(default_factory=dict,max_length=200)
    memo:str=Field(default='',max_length=1500)

    @model_validator(mode='after')
    def valid(self):
        check_steps(self.repBands,'Sales')
        check_steps(self.managerBands,'Manager')
        codes=[p.code.upper() for p in self.people]
        if len(set(codes))!=len(codes):
            raise ValueError('Each person needs a unique agent code.')
        for p in self.people:
            if p.bands:
                check_steps(p.bands,p.name)
        if any(len(v)>len(codes)-1 for v in self.targets.values()):
            raise ValueError('Check the number of principal targets.')
        labels={'standard','override','adjustment','__proto__','constructor','prototype'}
        for r in self.specials:
            if r.name.casefold() in labels:
                raise ValueError('Give each rule a distinct name. Standard, Override and Adjustment are reserved.')
            labels.add(r.name.casefold())
            if r.enabled and r.channel=='any' and not (r.products or r.customers or r.agents or r.principals):
                raise ValueError(f'{r.name} needs a product, customer, agent, principal or transaction type.')
            if r.enabled and r.mode=='add' and r.rep.kind==r.manager.kind=='off':
                raise ValueError(f'{r.name} has no additional payout.')
        if len(set(p.name.casefold() for p in self.pools))!=len(self.pools):
            raise ValueError('Use each annual principal only once.')
        for p in self.pools:
            check_steps(p.steps,p.name,False)
        return self


def cutoff(d,months=6):
    years,month=divmod(d.month-1+months,12)
    return date(d.year+years,month+1,min(d.day,monthrange(d.year+years,month+1)[1]))


def lookup(steps,actual,target):
    if not target:
        return None
    for threshold,value in reversed(steps):
        if num(actual)*100>=num(threshold)*num(target):
            return None if value is None else num(value)
    return num(0)


# Only the migration knows the old year-specific formats.
def initial_bands(year,pair=None,manager=False):
    if manager:
        return [[0,.2],[80,.5],[100,1]] if year==2026 else [[0,0],[80,None],[85,.42],[100,.84]]
    if year==2026:
        return [[0,0],[65,1],[85,2],[100,3]]
    return [[0,0],[85,pair[0]],[100,pair[1]]] if pair else [[0,None]]


def rate(year,sales,target,pair=None,manager=False):
    return lookup(initial_bands(year,pair,manager),sales,target)


def initial_rules(policy):
    agents=list(policy['agents'])
    names=list(policy['names'])
    for code in policy.get('inactive',[]):
        if code not in agents:
            agents.insert(-1,code)
            names.insert(-1,code.rsplit(' ',1)[0].title() if code.split()[-1].isdigit() else code.title())
    plans={}
    for year in (2026,2027):
        old=year==2026
        schedule=policy['targets_by_year'].get(str(year),{}) if 'targets_by_year' in policy else policy
        table=schedule.get('targets',{})
        people=[]
        for i,(name,code) in enumerate(zip(names,agents,strict=True)):
            manager=i==len(names)-1
            base=schedule.get('group_target') if manager else None
            targets=[]
            for m in range(1,13):
                explicit=policy.get('monthly_targets',{}).get(f'{year}-{m:02d}')
                targets.append(explicit.get(code) if explicit is not None else base)
            bands=None
            if not manager and not old and i<len(policy['rates']):
                bands=initial_bands(year,policy['rates'][i])
            people.append(dict(name=name,code=code,targets=targets,bands=bands,
                               unitTarget=policy['units'][i] if i<len(policy['units']) else None))
        pools=[dict(name=name,target=t26 if old else t27,steps=[[80,low],[100,high]] if old else [[100,award]])
               for name,t26,low,high,t27,award in policy['annual']]
        rules=AnnualRules(year=year,people=people,repBands=initial_bands(year),
            managerBands=initial_bands(year,manager=True),targets=table,pools=pools,
            ignored=list(dict.fromkeys([*policy['nil'],'TENDER 999'])),
            noOverride=[] if old else policy['excluded'],rentals=policy.get('rental_items',[]),
            uncertain=['LS 002-L'],
            memo=('Tender target RM 2,280,000. No tender pool.' if old else
                  'Tender target RM 4,116,000. No tender pool. Proposed principal split of 50% to the leader and the rest to other contributors by sales. '
                  'Proposed LiverScan pool RM 30,000 for 15 machines and RM 3 million, with 10% to the leader and 90% shared by contribution including the leader. Confirm splits before payment.'),
            specials=[
             dict(name='Tender',agents=['TENDER 999'],customers=policy['excluded'][:1 if old else 2],
                  manager=dict(kind='percent',value=.5)),
             dict(name='Reagent',products=['REAGENT-T'],rep=dict(kind='unit',uom='TEST',value=.15),
                  manager=dict(kind='unit',uom='TEST',value=.075)),
             dict(name='Rental',channel='rental',rep=dict(kind='percent',value=2)),
             dict(name='LiverScan',products=['LS 001','LS 002','LS 002-L'],channel='sale',
                  rep=dict(kind='ladder',full=True,amounts=[5000,5000,5000,4000,6000,20000],
                           eligible=agents[:len(policy['units'])]),manager=dict(kind='percent',value=1))])
        plans[year]=rules
    return plans


def person_target(plan,index,month):
    direct=plan.people[index].targets[month-1]
    if direct is not None or index==len(plan.people)-1:
        return direct
    cells=[num(row[index]) for row in plan.targets.values() if index<len(row) and row[index] is not None]
    return sum(cells) if cells else None


def contains(items,value):
    return any(s.casefold()==value.casefold() for s in items)


def matches_rule(r,line,rental):
    return (r.enabled and (r.channel=='any' or (r.channel=='rental')==rental)
            and all(not codes or contains(codes,line[k]) for codes,k in
                    [(r.products,'item'),(r.customers,'customer'),(r.principals,'principal'),(r.agents,'agent')])
            and not contains(r.exceptProducts,line['item']) and not contains(r.exceptCustomers,line['customer']))


def special_amount(payment,line,counts,bucket,code,net,volume):
    if payment.eligible and not contains(payment.eligible,code):
        return None,'Check eligibility for unit bonus'
    if payment.kind=='tier':
        pct=lookup(payment.bands,volume,payment.target)
        if pct is None:
            return None,'Missing product rate'
        return net*pct/100,f'RM {volume} of {payment.target:g} target · base × {pct}%'
    if payment.kind=='percent':
        return net*num(payment.value)/100,f'Base × {payment.value:g}%'
    uom=payment.uom.upper()
    quantity=line.get('qty') if line.get('uom','').upper()==uom else None
    if quantity is None and uom in ('TEST','UNIT'):
        quantity=line.get('tests' if uom=='TEST' else 'units')
    if quantity is None or num(quantity)<=0:
        return None,'Verify quantity in '+uom
    qty=num(quantity)
    if payment.kind=='unit':
        return qty*num(payment.value),f'{qty} {uom} × RM {payment.value:g} × paid share'
    if qty!=int(qty):
        return None,'Check whole units'
    start=counts[bucket]
    counts[bucket]+=int(qty)
    if counts[bucket]>len(payment.amounts):
        return None,'Check unit count, assignment or tier'
    full=sum(map(num,payment.amounts[start:counts[bucket]]))
    return full,f'Units {start+1}–{counts[bucket]} · RM {full}'


def report(policy, lines, period, adjustments=(), *, plans=None):
    plans=initial_rules(policy) if plans is None else plans
    first=date.fromisoformat(period+'-01')
    end=first.replace(day=monthrange(first.year,first.month)[1])
    plan=plans[first.year]
    roster={y:{p.code.upper():i for i,p in enumerate(cfg.people)} for y,cfg in plans.items()}
    def position(cfg,code):
        return roster[cfg.year].get(code.upper())
    manager=plan.people[-1].code.upper()
    sales=defaultdict(int)
    annual=defaultdict(int)
    volumes=defaultdict(int)
    notes=set()
    ledger=[]
    seen=set()
    parts=['Standard',*[r.name for r in plan.specials if r.enabled and (r.rep.kind!='off' or r.manager.kind!='off')],'Override']
    for raw in lines:
        d=date.fromisoformat(raw['date'])
        if d>end or raw.get('cancelled'):
            continue
        cfg=plans.get(d.year)
        if not cfg:
            notes.add(f'No rules for {d.year} invoices. Check any later collections.')
            continue
        line=dict(raw,date=d,net=num(raw['net']))
        ident=(line['invoice'],line['line'])
        if ident in seen or line['net']<=0:
            raise ValueError('Duplicate line or nonpositive base')
        seen.add(ident)
        agent=line['agent'].upper()
        boss=cfg.people[-1].code.upper()
        rental=line.get('rental') or contains(cfg.rentals,line['item'])
        selected=[r for r in cfg.specials if matches_rule(r,line,bool(rental))]
        ignored=contains(cfg.ignored,agent)
        if ignored:
            selected=[r for r in selected if r.agents and r.mode=='replace']
            if not selected:
                continue
        elif position(cfg,agent) is None:
            notes.add('Unmapped sales agent · '+agent)
            continue
        if not rental and contains(cfg.uncertain,line['item']) and line.get('live'):
            line.setdefault('review','Verify rental classification')
        rep=None if ignored or agent==boss else agent
        recipients=[]
        replacements=[r for r in selected if r.mode=='replace']
        if len(replacements)>1:
            notes.add(f"Overlapping rules. {replacements[0].name} takes priority over {replacements[1].name}.")
        if not replacements:
            if rep:
                sales[rep,d.replace(day=1)]+=line['net']
                recipients.append((rep,'Standard',None))
            if not contains(cfg.noOverride,line['customer']):
                sales[boss,d.replace(day=1)]+=line['net']
                recipients.append((boss,'Override',None))
            if d.year==first.year:
                annual[line['principal'].casefold()]+=line['net']
        for r in replacements[:1]+[r for r in selected if r.mode=='add']:
            if rep and r.rep.kind!='off':
                recipients.append((rep,r.name,r.rep))
            if r.manager.kind!='off':
                recipients.append((boss,r.name,r.manager))
        for code,part,payment in recipients:
            if payment and payment.kind=='tier':
                volumes[code,part,d.replace(day=1)]+=line['net']
        ledger.append((line,recipients))

    def earned(code,d):
        cfg=plans[d.year]
        i=position(cfg,code)
        p=cfg.people[i]
        bands=cfg.managerBands if i==len(cfg.people)-1 else (p.bands or cfg.repBands)
        return lookup(bands,sales[code,d.replace(day=1)],person_target(cfg,i,d.month))

    rows={}
    def add_person(p,historical=False):
        code=p.code.upper()
        target=None if historical else person_target(plan,position(plan,code),first.month)
        total=sales[code,first]
        r=None if historical else earned(code,first)
        row=dict(name=p.name,agent=p.code,target=target,sales=total,rate=r,
                 pct=num(total)*100/num(target) if target else None,details=[],parts=dict.fromkeys(parts,0),
                 pending=0,excluded=0,base=0,adjustment=0,issues=[])
        if r is None and not historical:
            row['issues'].append('Missing target or rate tier')
        rows[code]=row
    for p in plan.people:
        add_person(p)
    counts=defaultdict(int)
    standard_collections=0
    for line,recipients in sorted(ledger,key=lambda x:(x[0]['date'],x[0]['invoice'],x[0]['line'])):
        d,net=line['date'],line['net']
        cfg=plans[d.year]
        due=cutoff(d,cfg.window)
        gp=None if line.get('cost') is None else (net-num(line['cost']))*100/net
        events=[]
        paid=num(0)
        for day,value in sorted(line['payments']):
            when=date.fromisoformat(day)
            if when>end:
                continue
            value=num(value)
            if value<=0 or paid+value>net or when<d:
                raise ValueError('Invalid payment allocation')
            if when>=first:
                events.append((day,paid,value,'Late' if when>due else 'Payable'))
            paid+=value
        if paid<net and (due>=first or d>=first):
            events.append(('',paid,net-paid,'Pending' if end<=due else 'Expired'))
        if line.get('review') and (events or d.year==first.year):
            events=[(line.get('prepayment',''),0,net,'Review')]
        # A stacked bonus shares the same underlying receipt as the standard payout.
        excluded=set()
        for code,part,payment in recipients:
            fixed=cfg.full or (payment is not None and payment.full)
            if payment:
                full,formula=special_amount(payment,line,counts,(code,d.year,part),code,net,
                                            volumes.get((code,part,d.replace(day=1)),0))
            else:
                pct=earned(code,d)
                full=net*pct/100 if pct is not None else None
                formula=f'Base × {pct}%' if pct is not None else 'Missing rate or target'
            if not events:
                continue
            if part not in parts:
                parts.append(part)
            if code not in rows:
                add_person(cfg.people[position(cfg,code)],True)
            row=rows[code]
            for day,before,value,state in events:
                payout = None
                calc = formula
                if line.get('review'):
                    state,calc = 'Review',line['review']
                    if calc not in row['issues']:
                        row['issues'].append(calc)
                elif gp is not None and gp < num(cfg.gp):
                    state = f'GP below {cfg.gp:g}%'
                if state == 'Review':
                    pass
                elif state in ('Late','Expired',f'GP below {cfg.gp:g}%'):
                    if (code,before) not in excluded:
                        row['excluded'] += value
                        excluded.add((code,before))
                    payout = 0
                elif gp is None or full is None:
                    state = 'Review'
                    if gp is None:
                        calc = 'Missing cost'
                    if calc not in row['issues']:
                        row['issues'].append(calc)
                else:
                    if fixed:
                        payout = cash(full) if before+value == net else 0
                        if before+value < net:
                            state = 'Part paid'
                    else:
                        payout = cash(full*(before+value)/net)-cash(full*before/net)
                    if state == 'Payable':
                        row['parts'][part] = row['parts'].get(part,0)+payout
                        if part in ('Standard','Override'):
                            row['base'] += value
                        if part=='Standard':
                            standard_collections += value
                    elif state == 'Pending':
                        row['pending'] += payout
                row['details'].append([line['invoice'],d.isoformat(),line['customer'],line['item'],part,
                                       gp,day,value,calc,state,payout])
    for adj in adjustments:
        if adj['period']==period:
            row=rows.get(adj['agent'].upper())
            if row is None:
                notes.add('Unassigned adjustment for '+adj['agent']+' on '+adj['invoice'])
                continue
            value=cash(adj['amount'])
            row['adjustment']+=value
            row['details'].append([adj['invoice'],'','','','Adjustment',None,'',None,adj['reason'],'Payable',value])
    rows[manager]=rows.pop(manager)
    for row in rows.values():
        row['parts']={part:row['parts'].get(part,0) for part in parts}
        row['total']=sum(row['parts'].values())+row['adjustment']
        row['values']=[row['name'],row['total'],*row['parts'].values(),row['target'],row['sales'],
                       row['pct'],row['rate'],row['base'],row['pending'],row['excluded'],row['adjustment']]
    pools=[]
    for pool in plan.pools:
        actual=annual[pool.name.casefold()]
        award=lookup(pool.steps,actual,pool.target) or 0
        pools.append([pool.name,pool.target,actual,pool.steps[-1][1],award])
    head=['Sales rep','Total RM',*parts,'Target','Sales','Achieved %','Earned %','Standard base','Pending RM','Excluded base','Adjustment']
    return dict(period=period,rows=list(rows.values()),notes=sorted(notes),pools=pools,standardCollections=standard_collections,
                policy=plan.model_dump(mode='json'),head=head,detailHead=DETAIL,parts=parts)


def workbook(result):
    def cells(values):
        return [float(cash(v)) if isinstance(v,Decimal) else v for v in values]
    rows = [cells(r['values'])+[' / '.join(r['issues']),result['period'],result['source']] for r in result['rows']]
    rows += [[],['Rep',*DETAIL]]
    for row in result['rows']:
        rows.extend([row['name'],*cells(detail)] for detail in row['details'])
    rows += [[],['Principal','Annual target','Sales','Full pool','Indicative only'],*map(cells,result['pools'])]
    if 'version' in result:
        rows.append(['Policy',result['period'][:4],('Version '+str(result['version'])) if result['version'] else 'Original rules'])
    rows.extend([note] for note in result['notes'])
    return stock_xlsx(result['head']+['Review','Month','Source'],rows,'Commission')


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
            line.update(live=True,uom=text(unit).upper(),qty=qty)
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
