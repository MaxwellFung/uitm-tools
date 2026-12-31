"""Annual commission policies, invoice-month eligibility and dated receipts in MYR."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from calendar import monthrange
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from excel import Formula, ReportSheet, excel_column, report_xlsx

DETAIL = ['Invoice','OR no.','Date','Customer','Item','Type','GP %','OR / CN date','Base RM','Calculation','Status','Commission RM','Pending RM','Credit note']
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


class CustomerIncrease(Settings):
    customer:Label
    name:Label
    percent:Annotated[float, Field(gt=0,le=100)]


# 2026 manager sheet, rows 7–22. Target credit is independent of
# the recipient of any special payment on a tender or rental.
INACTIVE_REPS=frozenset({'LELIA 379','MAISARA'})
GROUP_BRANDS={
    'amt','spectrum','spectrum vascular','bard','bard (makna)','makna port',
    'b braun','b.braun','cg bio','diagast','diagast excl. tender','immulab',
    'meril','kangji','enmind','evomed','kangji/enmind','machine service',
    'radiaderm','alton','baxter','nursing','coloplast',
}


EXCLUDED_CUSTOMERS = ('B-T001',)


class SalesFilter(Settings):
    name:Label
    enabled:bool=True
    products:Codes=[]
    customers:Codes=[]
    agents:Codes=[]
    principals:Codes=[]
    prefixes:Codes=[]
    ledgers:Codes=[]
    projects:Codes=[]
    categories:Codes=[]
    blankPrincipal:bool=False

    @model_validator(mode='after')
    def scope(self):
        if self.enabled and not any(getattr(self,k) for k in SalesFilter.model_fields if k not in ('name','enabled')):
            raise ValueError(f'{self.name} needs at least one matching condition.')
        if self.blankPrincipal and (self.prefixes or self.principals):
            raise ValueError('A blank principal cannot also match a principal name.')
        return self


class TargetFilter(SalesFilter):
    include:bool=False
    countCredits:bool=False


class SalesSplit(SalesFilter):
    matchPairedAcrossCustomers:bool=False
    pairedProducts:Codes=[]
    pairedPrincipals:Codes=[]
    descriptionLedgers:Codes=[]
    descriptionProjects:Codes=[]
    allowBlankProject:bool=False


class SalesRules(Settings):
    repRulesVersion:Literal[2]=2
    inactive:Codes=sorted(INACTIVE_REPS)
    excludedCustomers:Codes=list(EXCLUDED_CUSTOMERS)
    excludedProducts:Codes=[]
    excludedInvoiceText:Codes=['NPSI']
    excludedCreditText:Codes=['NPSCN']
    settlement:Literal['invoice','receipts']='invoice'
    reviewAdvances:bool=False
    allowMissingCost:bool=False
    countReplacementSales:bool=False
    zeroCostProducts:Codes=['COURIER']
    groupByPrincipal:bool=True
    groupPrincipals:Codes=sorted(GROUP_BRANDS)
    repRules:list[TargetFilter]=[
        TargetFilter(name='Courier',products=['COURIER']),
        TargetFilter(name='Deposit',enabled=False,ledgers=['302-1500']),
        TargetFilter(name='Ledger 502-1000',enabled=False,ledgers=['502-1000']),
        TargetFilter(name='Coloplast',include=True,categories=['Coloplast']),
        TargetFilter(name='PT self-payment',include=True,categories=['PT self-payment'])]
    groupRules:list[TargetFilter]=[
        TargetFilter(name='Courier',products=['COURIER']),
        TargetFilter(name='Qwalys equipment',principals=['DIAGAST'],products=['90870']),
        TargetFilter(name='Nipro set',include=True,principals=['NIPRO'],products=['C-SHIS2025-WYS-E.']),
        TargetFilter(name='Unbranded projects',include=True,blankPrincipal=True,ledgers=['501-2000'],projects=['HEM','ADV','SVR']),
        TargetFilter(name='Unbranded categories',include=True,blankPrincipal=True,ledgers=['501-2000'],categories=['Coloplast','Bard pledgets','Spectrum']),
        TargetFilter(name='Services',include=True,principals=['SERVICES'],products=['EST','PM']),
        TargetFilter(name='Pharmaniaga tender',prefixes=['DIAGAST'],customers=['S-R025'])]
    agentLabels:dict[Label,Label]={'UI 888':'UI','SA 001':'Sales Admin','NOT USED 000':'Unassigned','TENDER 999':'Other tender'}
    splits:list[SalesSplit]=[
        SalesSplit(name='MAKNA',agents=['UI 888'],customers=['KL-M011'],pairedProducts=['8808060','8806060'],
                   pairedPrincipals=['BARD'],matchPairedAcrossCustomers=True,descriptionLedgers=['501-2000'],descriptionProjects=['SUR'],allowBlankProject=True),
        SalesSplit(name='Sea Snake',agents=['TENDER 999'],products=['MS 001']),
        SalesSplit(name='Chee San Diagast (Pharmaniaga Tender)',agents=['TENDER 999'],customers=['S-R025'],prefixes=['DIAGAST']),
        SalesSplit(name='Chee San Diagast (PDN PK Range Tender)',agents=['TENDER 999'],customers=['KL-D003']),
        SalesSplit(name='Qwalys equipment',agents=['NOT USED 000'],products=['90870'],principals=['DIAGAST']),
        SalesSplit(name='Courier service',agents=['SA 001','UI 888'],products=['COURIER'])]

    @model_validator(mode='after')
    def unique(self):
        for rules in (self.splits,self.repRules,self.groupRules):
            if len(rules)>80 or len({r.name.casefold() for r in rules})!=len(rules):
                raise ValueError('Use up to 80 distinct names per sales rule list.')
        return self


class AnnualRules(Settings):
    salesRules:SalesRules=Field(default_factory=SalesRules)
    year:int=Field(ge=2000,le=2199)
    people:list[Person]=Field(min_length=2,max_length=150)
    repBands:Bands
    managerBands:Bands
    gp:Percent=15
    window:int=Field(default=6,ge=0,le=60)
    full:bool=True
    ignored:Codes
    noOverride:Codes
    rentals:Codes
    uncertain:Codes
    increases:list[CustomerIncrease]=Field(default_factory=list,max_length=500)
    specials:list[Special]=Field(max_length=60)
    pools:list[Pool]=Field(max_length=200)
    targets:dict[Label,list[Amount | None]]=Field(default_factory=dict,max_length=200)
    memo:str=Field(default='',max_length=1500)

    @model_validator(mode='after')
    def valid(self):
        if 'salesRules' not in self.model_fields_set:
            self.salesRules=SalesRules(groupByPrincipal=self.year==2026 and self.people[-1].code.upper()=='CHEE SAN 181')
            if self.year!=2026:
                self.salesRules.repRules=[]
        self.full=self.salesRules.settlement=='invoice'
        check_steps(self.repBands,'Sales')
        check_steps(self.managerBands,'Manager')
        codes=[p.code.upper() for p in self.people]
        if contains(self.salesRules.inactive,codes[-1]):
            raise ValueError('Choose an active manager before deactivating this person.')
        if any(r.name.upper() in set(codes)|{x.upper() for x in self.ignored} for r in self.salesRules.splits):
            raise ValueError('Sales category names must differ from agent codes.')
        if len(set(codes))!=len(codes):
            raise ValueError('Each person needs a unique agent code.')
        for p in self.people:
            # Keep the legacy wire format. The latest explicit target applies
            # all year. The manager's legacy December-only exception is dropped.
            values=[v for v in p.targets if v is not None]
            if values:
                target=values[-1]
                if self.year==2026 and p is self.people[-1] and len(values)==12 and len(set(values[:-1]))==1:
                    target=values[0]
                p.targets=[target]*12
            if p.bands:
                check_steps(p.bands,p.name)
        if any(len(v)>len(codes)-1 for v in self.targets.values()):
            raise ValueError('Check the number of principal targets.')
        if len({r.customer.casefold() for r in self.increases})!=len(self.increases):
            raise ValueError('Use one commission increase per customer code.')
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
        schedule_by_month=policy.get('monthly_targets',{})
        has_schedule=any(k.startswith(f'{year}-') for k in schedule_by_month)
        for i,(name,code) in enumerate(zip(names,agents,strict=True)):
            manager=i==len(names)-1
            base=schedule.get('group_target') if manager else None
            targets=[]
            for m in range(1,13):
                explicit=schedule_by_month.get(f'{year}-{m:02d}')
                targets.append(explicit.get(code) if explicit is not None else (None if has_schedule else base))
            bands=None
            if not manager and not old and i<len(policy['rates']):
                bands=initial_bands(year,policy['rates'][i])
            people.append(dict(name=name,code=code,targets=targets,bands=bands,
                               unitTarget=policy['units'][i] if i<len(policy['units']) else None))
        pools=[dict(name=name,target=t26 if old else t27,steps=[[80,low],[100,high]] if old else [[100,award]])
               for name,t26,low,high,t27,award in policy['annual']]
        rules=AnnualRules(year=year,people=people,repBands=initial_bands(year),
            managerBands=initial_bands(year,manager=True),targets=table,pools=pools,
            increases=policy.get('increases',[]),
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


def credit_events(line,end):
    """Dated reductions in the balance. A credit never counts as an OR payment."""
    credits=[]
    total=0
    for day,amount,ref in sorted(line.get('credits',[])):
        when=date.fromisoformat(day)
        if when>end:
            continue
        amount=num(amount)
        if amount<=0 or total+amount>line['net'] or when<line['date']:
            line['review']='Check credit allocation '+ref
            continue
        credits.append((when,amount,ref))
        total+=amount
    return credits


def invoice_events(lines,first,end,due,settings=None):
    """One settlement per customer invoice, before applying per-line GP and rates."""
    events=defaultdict(list)
    bases={line['line']:line['net'] for line in lines}
    outstanding=sum(bases.values())
    timeline=defaultdict(lambda:defaultdict(Decimal))
    history=defaultdict(Decimal)
    review=False
    for line in lines:
        key=line['line']
        review |= bool(line.get('review') or line.get('unverified'))
        for when,value,ref in line['credits']:
            history[when,'CN',ref]+=value
            timeline[when,False,ref][key]+=value
        paid=0
        for day,value,*refs in line['payments']:
            when=date.fromisoformat(day)
            if when>end:
                continue
            if settings and settings.reviewAdvances and when<line['date']:
                review=True
                line.setdefault('review','Check advance payment')
            value=num(value)
            paid+=value
            if value<=0 or paid>line['net']:
                raise ValueError('Invalid payment allocation')
            history[when,'OR',refs[0] if refs else '']+=value
            # An advance can only settle a matched invoice once it exists.
            when=max(when,line['date'])
            timeline[when,True,refs[0] if refs else ''][key]+=value
    if review:
        # A missing allocation can change the settlement date of every line.
        for line in lines:
            line.setdefault('review','Verify payment or credit on another invoice line')
            key=line['line']
            for day,value,ref in line.get('unverified',[]):
                events[key].append((day,value,'Review',ref,'',0,0))
            if not events[key] and (first<=due or any(day>=first for day,_,_ in timeline)):
                events[key].append(('',line['net'],'Review','','',0,0))
        return events

    remaining=outstanding
    trail=[]
    for (day,kind,ref),value in sorted(history.items()):
        remaining-=value
        trail.append([day.isoformat(),kind,ref,value,remaining])
    lines[0]['trail']=trail
    if settings and settings.settlement=='receipts':
        # Apply each eligible receipt once. A linked credit can reverse only
        # the excess above the new net base, including after the deadline.
        earned=defaultdict(int)
        for (when,is_or,ref),allocations in sorted(timeline.items()):
            for key,value in allocations.items():
                start=earned[key]
                if is_or:
                    state='Payable' if when<=due else 'Late'
                    if when<=due:
                        earned[key]=min(bases[key],start+value)
                else:
                    state='Credit'
                    bases[key]-=value
                    earned[key]=min(start,bases[key])
                if when>=first:
                    events[key].append((when.isoformat(),value if is_or else -value,state,
                                        ref if is_or else '', '' if is_or else ref,start,earned[key]))
        if due>=first:
            for key,base in bases.items():
                if base>earned[key]:
                    events[key].append(('',base-earned[key],'Pending' if end<=due else 'Expired','','',earned[key],base))
        return events
    when_closed=None
    collected=0
    last_or=''
    for (when,is_or,ref),allocations in sorted(timeline.items()):
        if is_or:
            collected+=sum(allocations.values())
            last_or=ref
        else:
            for key,value in allocations.items():
                bases[key]-=value
        outstanding-=sum(allocations.values())
        closing=when_closed is None and outstanding<=0
        if when>=first:
            if closing:
                # A credit can complete settlement after the last OR. Never
                # backdate that payout or commission a fully credited invoice.
                for key,base in bases.items():
                    if when>due:
                        state='Late'
                    elif not base or not collected:
                        state='Credit'
                    else:
                        state='Payable'
                    events[key].append((when.isoformat(),base,state,last_or,
                                        '' if is_or else ref,0,base))
            else:
                for key,value in allocations.items():
                    if is_or:
                        entry=(value,'Part paid',ref,'',0,0)
                    elif when_closed is not None and when_closed<=due:
                        entry=(-value,'Credit','',ref,bases[key]+value,bases[key])
                    else:
                        entry=(-value,'Credit','',ref,0,0)
                    events[key].append((when.isoformat(),*entry))
        if closing:
            when_closed=when
    if when_closed is None and due>=first:
        for key,base in bases.items():
            if base:
                events[key].append(('',base,'Pending' if end<=due else 'Expired','','',0,base))
    return events


def visible_invoice(invoice):
    return not invoice.strip().upper().startswith('SM')


def customer_excluded(customer,settings=None):
    return contains(settings.excludedCustomers if settings else EXCLUDED_CUSTOMERS,customer.strip())


def document_match(number,terms):
    folded=(number or '').casefold()
    return next((term for term in terms if term.casefold() in folded),None)


def invoice_exclusion(number,settings):
    return document_match(number,settings.excludedInvoiceText)


def classification_matches(rule,line):
    if rule.blankPrincipal and line['principal'].strip():
        return False
    if rule.prefixes and not line['principal'].strip().casefold().startswith(tuple(x.casefold() for x in rule.prefixes)):
        return False
    if rule.customers and not contains(rule.customers,(line.get('customer') or '').strip()):
        # Rebilling and standalone credits can carry a different customer.
        if not (isinstance(rule,SalesSplit) and rule.matchPairedAcrossCustomers
                and contains(rule.pairedProducts,(line.get('item') or '').strip())
                and (not rule.pairedPrincipals or contains(rule.pairedPrincipals,line['principal'].strip()))):
            return False
    return all(not codes or contains(codes,(line.get(key) or '').strip()) for codes,key in (
        (rule.products,'item'),(rule.agents,'agent'),
        (rule.principals,'principal'),(rule.ledgers,'ledger'),(rule.projects,'project'),
        (rule.categories,'category')))


def target_reason(line,rules):
    for rule in rules:
        if rule.enabled and classification_matches(rule,line):
            return '' if rule.include else rule.name
    return None


def group_reason(line,settings=None):
    settings=settings or SalesRules()
    reason=target_reason(line,settings.groupRules)
    if reason is not None:
        return reason
    if not line['principal'].strip():
        return 'Missing principal'
    if not contains(settings.groupPrincipals,line['principal'].strip()):
        return 'Outside principal list'
    return ''


def individual_reason(line,replacements,settings=None):
    if replacements and not (settings and settings.countReplacementSales):
        return 'Special rule · '+replacements[0].name
    if settings is None:
        settings=SalesRules() if line['date'].year==2026 else SalesRules(repRules=[])
    return target_reason(line,settings.repRules) or ''


def split_for(settings,line):
    return next((r for r in settings.splits if r.enabled and classification_matches(r,line)),None)


def port_match_key(line):
    return (line['agent'].upper(),line['customer'].upper(),line['invoice'].strip().upper(),line['date'],num(line['net']))


def report(policy, lines, period, adjustments=(), *, plans=None):
    plans=initial_rules(policy) if plans is None else plans
    first=date.fromisoformat(period+'-01')
    end=first.replace(day=monthrange(first.year,first.month)[1])
    plan=plans[first.year]
    roster={y:{p.code.upper():i for i,p in enumerate(cfg.people)} for y,cfg in plans.items()}
    increases={year:{r.customer.casefold():r for r in cfg.increases} for year,cfg in plans.items()}
    def position(cfg,code):
        return roster[cfg.year].get(code.upper())
    manager=plan.people[-1].code.upper()
    sales=defaultdict(int)
    breakdown=defaultdict(list)
    other=defaultdict(int)
    labels={}
    mapped_agents=set()

    def record(code,reason='',filters=None):
        count_credit=bool(reason and filters and any(
            f.enabled and f.name==reason and f.countCredits and classification_matches(f,line)
            for f in filters))
        for day,amount,ref,excluded in audit:
            month=day.replace(day=1)
            count=not excluded and (not reason or (amount<0 and count_credit))
            treatment=excluded or ('Credit included' if count and reason else reason or 'Included')
            if count:
                sales[code,month]+=amount
            if month==first:
                doc=line['invoice']
                if visible_invoice(doc):
                    breakdown[code].append([day.isoformat(),doc,ref,agent,line['principal'],line['item'],amount,treatment,amount if count else 0])
                else:
                    breakdown[code].append([day.isoformat(),'SM (hidden)','','','','',amount,treatment,amount if count else 0])

    annual=defaultdict(int)
    volumes=defaultdict(int)
    notes=set()
    ledger=[]
    invoices=defaultdict(list)
    excluded_docs=set()
    seen=set()
    parts=['Standard',*[r.name for r in plan.specials if r.enabled and (r.rep.kind!='off' or r.manager.kind!='off')],'Override']
    # Pair at most one descriptive line per coded port, independent of SQL order.
    # This is a reporting classification only. Retain the full settlement ledger.
    lines=list(lines)
    ports=defaultdict(int)
    split_map={}
    for raw in lines:
        cfg=plans.get(int(raw['date'][:4]))
        if not cfg or raw.get('cancelled') or position(cfg,raw['agent']) is not None:
            continue
        split=split_for(cfg.salesRules,raw)
        if not split:
            continue
        split_map[id(raw)]=split
        if (not raw.get('creditOnly') and raw['invoice'].strip()
                and (not split.pairedPrincipals or contains(split.pairedPrincipals,raw['principal']))
                and contains(split.pairedProducts,raw['item'])):
            ports[split.name,port_match_key(raw)]+=1
    for raw in lines:
        d=date.fromisoformat(raw['date'])
        if d>end or raw.get('cancelled'):
            continue
        cfg=plans.get(d.year)
        if not cfg:
            notes.add(f'No rules for {d.year} invoices. Check any later collections.')
            continue
        line=dict(raw,date=d,net=num(raw['net']))
        invoice=(line['customer'].strip().casefold(),line['invoice'].strip().casefold())
        ident=(invoice,line['line'])
        if ident in seen or line['net']<=0:
            raise ValueError('Duplicate line or nonpositive base')
        seen.add(ident)
        # Keep ignored credits visible without letting them settle the invoice,
        # reverse an earlier payout, or reduce volume and annual incentives.
        settings=cfg.salesRules
        standalone=line.get('creditOnly','')
        credit_marker=document_match(standalone,settings.excludedCreditText)
        audit=[(d,-line['net'] if standalone else line['net'],standalone,'')]
        line['credits']=[]
        for day,value,ref in raw.get('credits',[]):
            when=date.fromisoformat(day)
            if when>end:
                continue
            terms=plans.get(when.year,cfg).salesRules.excludedCreditText
            match=document_match(ref,terms)
            if match:
                audit.append((when,-num(value),ref,'Excluded credit note · '+match))
            else:
                line['credits'].append((day,value,ref))
        line['credits']=credit_events(line,end)
        audit.extend((when,-value,ref,'') for when,value,ref in line['credits'])
        audit.sort(key=lambda entry:entry[0])
        movements=[(when.replace(day=1),amount) for when,amount,_,excluded in audit if not excluded]
        agent=line['agent'].upper()
        boss=cfg.people[-1].code.upper()
        # Keep an audit trail but never send excluded sales to settlement,
        # special rules, volume tiers, overrides or annual incentives.
        marker=invoice_exclusion(line['invoice'] or line.get('originalInvoice',''),settings)
        excluded_reason=''
        if marker:
            excluded_reason='Excluded invoice · '+marker
        elif credit_marker:
            excluded_reason='Excluded credit note · '+credit_marker
        elif customer_excluded(line['customer'],settings):
            excluded_reason='Excluded customer · '+line['customer'].strip().upper()
        elif contains(settings.excludedProducts,line['item']):
            excluded_reason='Excluded product · '+line['item']
        if agent!=boss and position(cfg,agent) is None and any(when>=first for when,_,_,_ in audit):
            bucket=agent
            treatment=excluded_reason
            split=split_map.get(id(raw))
            if split:
                bucket=split.name
                mapped_agents.add(agent)
                labels.setdefault(bucket,set()).add(agent)
                match=(bucket,port_match_key(raw))
                project=raw.get('project') or ''
                if (not raw.get('creditOnly') and not raw['item'].strip() and not raw['principal'].strip()
                        and (not split.descriptionLedgers or contains(split.descriptionLedgers,raw.get('ledger') or ''))
                        and (not split.descriptionProjects or contains(split.descriptionProjects,project)
                             or (not project and split.allowBlankProject)) and ports.get(match,0)>0):
                    ports[match]-=1
                    treatment=excluded_reason or 'Paired description · '+bucket
            record(('other',bucket),treatment)
            other[bucket]=sales[('other',bucket),first]
        if excluded_reason:
            reason=excluded_reason
            if (marker or customer_excluded(line['customer'],settings)) and invoice[1]:
                excluded_docs.add(invoice[1])
            if not marker and not line.get('creditOnly'):
                invoices[invoice].append(line)
            if agent!=boss and position(cfg,agent) is not None:
                record(agent,reason)
            record(boss,reason)
            continue
        if not line.get('creditOnly'):
            invoices[invoice].append(line)
        if standalone and line.get('live') and d>=first:
            notes.add(f'{standalone} · No linked invoice. Check commission reversal and agent assignment.')
        rental=line.get('rental') or contains(cfg.rentals,line['item'])
        selected=[r for r in cfg.specials if matches_rule(r,line,bool(rental))]
        ignored=contains(cfg.ignored,agent)
        grouped=settings.groupByPrincipal
        if grouped:
            record(boss,group_reason(line,settings),settings.groupRules)
        if ignored:
            if agent!=boss and position(cfg,agent) is not None:
                record(agent)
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
        if rep:
            record(rep,individual_reason(line,replacements,settings),None if replacements and not settings.countReplacementSales else settings.repRules)
        eligible_rep=rep and not contains(settings.inactive,agent)
        if not replacements:
            if eligible_rep:
                recipients.append((rep,'Standard',None))
            if not contains(cfg.noOverride,line['customer']):
                if not grouped:
                    record(boss)
                recipients.append((boss,'Override',None))
            for month,amount in movements:
                if month.year==first.year:
                    annual[line['principal'].casefold()]+=amount
        for r in replacements[:1]+[r for r in selected if r.mode=='add']:
            if eligible_rep and r.rep.kind!='off':
                recipients.append((rep,r.name,r.rep))
            if r.manager.kind!='off':
                recipients.append((boss,r.name,r.manager))
        for code,part,payment in recipients:
            if payment and payment.kind=='tier':
                for month,amount in movements:
                    volumes[code,part,month]+=amount
        ledger.append((line,recipients))

    for group in invoices.values():
        issued=group[0]['date']
        if any(line['date']!=issued for line in group):
            raise ValueError('Inconsistent invoice date')
        by_line=invoice_events(group,first,end,cutoff(issued,plans[issued.year].window),plans[issued.year].salesRules)
        for line in group:
            line['trail']=group[0].get('trail',[])
            line['events']=by_line[line['line']]

    def earned(code,d):
        cfg=plans[d.year]
        i=position(cfg,code)
        p=cfg.people[i]
        bands=cfg.managerBands if i==len(cfg.people)-1 else (p.bands or cfg.repBands)
        return lookup(bands,sales[code,d.replace(day=1)],person_target(cfg,i,d.month))

    rows={}
    def add_person(p,historical=False):
        code=p.code.upper()
        inactive=contains(plan.salesRules.inactive,code)
        target=None if historical or inactive else person_target(plan,position(plan,code),first.month)
        total=sales[code,first]
        r=None if historical or inactive else earned(code,first)
        row=dict(name=p.name,inactive=inactive,agent=p.code,salesLines=breakdown[code],settlements={},target=target,sales=total,rate=r,
                 pct=num(total)*100/num(target) if target else None,details=[],parts=dict.fromkeys(parts,0),
                 pending=0,excluded=0,base=0,adjustment=0,issues=[])
        if r is None and not historical and not inactive:
            row['issues'].append('Missing target or rate tier')
        rows[code]=row
    for p in plan.people:
        add_person(p)
    counts=defaultdict(int)
    standard_collections=0
    invoice_years={first.year}
    for line,recipients in sorted(ledger,key=lambda x:(x[0]['date'],x[0]['invoice'],x[0]['line'])):
        d,net=line['date'],line['net']
        cfg=plans[d.year]
        cost=line.get('cost')
        if line.get('live') and cost==0 and not contains(cfg.salesRules.zeroCostProducts,line['item']):
            cost=None
        gp=None if cost is None else (net-num(cost))*100/net
        if line.get('creditOnly'):
            if d>=first:
                for code,part,_ in recipients:
                    row=rows[code]
                    issue='Check commission reversal for '+line['creditOnly']
                    if issue not in row['issues']:
                        row['issues'].append(issue)
                    row['details'].append(['','','',line['customer'],line['item'],part,None,d.isoformat(),
                                           -net,issue,'Review',None,0,line['creditOnly']])
            continue
        events=line['events']
        if (events and recipients) or any(when.year==first.year for when,_,_ in line['credits']):
            invoice_years.add(d.year)
        # A stacked bonus shares the same underlying receipt as the standard payout.
        excluded=set()
        for code,part,payment in recipients:
            if payment:
                full,formula=special_amount(payment,line,counts,(code,d.year,part),code,net,
                                            volumes.get((code,part,d.replace(day=1)),0))
            else:
                pct=earned(code,d)
                full=net*pct/100 if pct is not None else None
                formula=f'Base × {pct}%' if pct is not None else 'Missing rate or target'
            if not events:
                continue
            increase=increases[d.year].get(line['customer'].strip().casefold())
            if increase and full is not None:
                factor=1+num(increase.percent)/100
                full*=factor
                formula+=f' × {factor} ({increase.name} +{increase.percent:g}%)'
            if part not in parts:
                parts.append(part)
            if code not in rows:
                add_person(cfg.people[position(cfg,code)],True)
            row=rows[code]
            if line['trail'] and visible_invoice(line['invoice']):
                label=line['invoice']+' · '+line['customer']
                row['settlements'][label]=line['trail']
            for idx,(day,value,state,receipt,credit,start,finish) in enumerate(events):
                pending=0
                payout=None
                calc=formula
                is_credit=state=='Credit'
                if line.get('review'):
                    state,calc='Review',line['review']
                elif state=='Part paid':
                    payout=0
                    calc='Awaiting full invoice settlement'
                elif gp is not None and gp<num(cfg.gp):
                    state=f'GP below {cfg.gp:g}%'
                if state in ('Review','Part paid'):
                    pass
                elif state in ('Late','Expired',f'GP below {cfg.gp:g}%'):
                    if (code,idx) not in excluded and value>0:
                        row['excluded']+=value
                        excluded.add((code,idx))
                    payout=0
                elif (gp is None and not cfg.salesRules.allowMissingCost) or full is None:
                    state='Review'
                    if gp is None and not cfg.salesRules.allowMissingCost:
                        calc='Missing cost'
                else:
                    if gp is None:
                        calc+=' · Missing cost allowed'
                    payout=cash(full*finish/net)-cash(full*start/net)
                    if state=='Payable' and credit:
                        calc+=f' · Settled by {credit} after OR {receipt or "payment"}'
                    elif is_credit:
                        calc+=f' · Commission base RM {start:,.2f} to {finish:,.2f}'
                    if state in ('Payable','Credit'):
                        row['parts'][part]=row['parts'].get(part,0)+payout
                        if part in ('Standard','Override'):
                            row['base']+=finish-start
                        if part=='Standard':
                            standard_collections+=finish-start
                    elif state=='Pending':
                        row['pending']+=payout
                        pending,payout=payout,0
                if state=='Review' and calc not in row['issues']:
                    row['issues'].append(calc)
                if state=='Payable':
                    advances=[f'{ref[0] if ref else "OR"} {paid}' for paid,_,*ref in line['payments'] if paid<d.isoformat()]
                    if advances:
                        calc+=' · Advance '+', '.join(advances)
                if visible_invoice(line['invoice']):
                    row['details'].append([line['invoice'],receipt,d.isoformat(),line['customer'],line['item'],part,
                                           gp,day,value,calc,state,payout,pending,credit])
                else:
                    row['hiddenSM']=True
    for adj in adjustments:
        if adj['period']==period:
            if invoice_exclusion(adj['invoice'],plan.salesRules):
                notes.add('Excluded invoice · adjustment withheld for '+adj['invoice'])
                continue
            if customer_excluded(adj.get('customer',''),plan.salesRules) or adj['invoice'].strip().casefold() in excluded_docs:
                notes.add('Excluded transaction · adjustment withheld for '+adj['invoice'])
                continue
            row=rows.get(adj['agent'].upper())
            if row is None:
                notes.add('Unassigned adjustment for '+adj['agent']+' on '+adj['invoice'])
                continue
            if row['inactive']:
                notes.add('Inactive agent · adjustment withheld for review on '+adj['invoice'])
                continue
            value=cash(adj['amount'])
            row['adjustment']+=value
            if not visible_invoice(adj['invoice']):
                row['hiddenSM']=True
                continue
            row['details'].append([adj['invoice'],'','','','','Adjustment',None,'',None,adj['reason'],'Payable',value,0,''])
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
    other_rows=[]
    codes=set(other)|({code.upper() for code in plan.ignored}-mapped_agents)
    aliases={k.upper():v for k,v in plan.salesRules.agentLabels.items()}
    for code in sorted(codes-rows.keys()):
        source=', '.join(sorted(labels[code])) if code in labels else code
        title=code if code in labels else aliases.get(code,code)
        other_rows.append(dict(agent=source,name=title or 'Unassigned',sales=other.get(code,0),
                               salesOnly=True,salesLines=breakdown[('other',code)]))
    return dict(period=period,excludedCustomers=plan.salesRules.excludedCustomers,otherSales=sorted(other.items()),
                otherRows=other_rows,rows=list(rows.values()),notes=sorted(notes),pools=pools,
                standardCollections=standard_collections,
                policy=plan.model_dump(mode='json'),head=head,detailHead=DETAIL,parts=parts,
                invoiceYears=sorted(invoice_years,reverse=True))


def _fraction(points):
    return num(points)/100 if points is not None else None


def _version(version):
    return f'Version {version}' if version else 'Original rules'


def _summary(result):
    people, parts = result['rows'], result['parts']
    period = result['period']
    widths = [27,24,24,22,15,15,18,17] + [max(17,min(30,len(part)+5)) for part in parts] + [17,19,18,21,16]
    sheet = ReportSheet('Summary',widths,f'Monthly commissions for {period}',span=6)
    sheet.line(f"{result['source']}.  {period[:4]} policy.  {_version(result.get('version'))}.  All amounts in RM.")
    sheet.header(['Calculated commission','Standard collections','Pending commission',f'Needs review (of {len(people)})'])
    first = len(sheet.rows)+4
    last = first+len(people)-1
    # Standard collections exclude manager overrides and stacked bonuses.
    # Use the engine's value because the invoice breakdown omits SM transactions.
    sheet.row([Formula(f'SUM(B{first}:B{last})',sum(r['total'] for r in people)),
               result['standardCollections'],
               Formula(f'SUM(G{first}:G{last})',sum(r['pending'] for r in people)),
               Formula(f'COUNTIFS(H{first}:H{last},"Review")',sum(bool(r['issues']) for r in people))],
              ['metric','metric','metric','count'],height=25)
    sheet.line('Totals cover calculated amounts only. Check the review items below before payment.')
    sheet.header(['Sales rep','Total RM','Sales','Target','Achieved','Rate','Pending RM','Status',
                  *parts,'Adjustment','Standard base','Excluded base','Agent code','SM included'],
                 count=len(people)+len(result.get('otherRows',[])),freeze_columns=1)
    adjustment_col = excel_column(9+len(parts))
    for n,r in enumerate(people,first):
        status = 'Inactive' if r.get('inactive') else 'Review' if r['issues'] else 'Targets only' if result.get('future') else 'Calculated'
        total = Formula(f'SUM(I{n}:{adjustment_col}{n})',r['total'])
        sheet.row([r['name'],total,r['sales'],r['target'],_fraction(r['pct']),_fraction(r['rate']),
                   r['pending'],status,*(r['parts'][p] for p in parts),r['adjustment'],r['base'],r['excluded'],
                   r['agent'],'Yes' if r.get('hiddenSM') else 'No'],
                  ['text','strong','money','money','ratio','percent','money',
                   'flag' if r['issues'] else 'status',*['money']*(len(parts)+3)])
    for r in result.get('otherRows',[]):
        sheet.row([r['name'],None,r['sales'],None,None,None,None,'Sales only',
                   *[None]*(len(parts)+3),r['agent']],['text','money','money'])
    if any(r['issues'] for r in people):
        sheet.section('Items to review')
        for r in people:
            for issue in r['issues']:
                sheet.line(f"{r['name']} ({r['agent']})   {issue}",'review')
    sheet.section('Report notes')
    if any(r.get('hiddenSM') for r in people):
        sheet.line('SM invoices are included in totals and hidden from the breakdown.')
    sheet.line('Sales and targets cover the selected month. Earlier invoices keep their original rates.')
    for note in result['notes']:
        sheet.line(note)
    return sheet


def _invoice_details(result):
    sheet = ReportSheet('Invoice details',[24,20,22,19,18,18,16,18,19,23,15,18,20,20,50,19],
                        f"Invoice breakdown for {result['period']}",span=6)
    sheet.line('Receipts can appear for both the rep and manager, or for additional bonuses.')
    count = sum(len(r['details']) for r in result['rows'])
    sheet.header(['Sales rep','Invoice','OR no.','Credit note','Invoice date','OR / CN date','Customer','Item',
                  'Type','Status','GP %','Base RM','Commission RM','Pending RM','Calculation','Agent code'],
                 count=count,freeze_columns=2)
    if not count:
        sheet.line('Targets only for this month.' if result.get('future') else 'No visible invoice entries for this month.')
    for r in result['rows']:
        for invoice,receipt,day,customer,item,part,gp,paid,base,calc,state,payout,pending,credit in r['details']:
            sheet.row([r['name'],invoice,receipt,credit,day and date.fromisoformat(day),paid and date.fromisoformat(paid),
                       customer,item,part,state,_fraction(gp),base,payout,pending,calc,r['agent']],
                      ['text']*4+['date','date','text','text','text','flag' if state=='Review' else 'status',
                                  'ratio','money','strong','money'])
    return sheet


def _annual_incentives(result, plan):
    sheet = ReportSheet('Annual incentives',[33,22,22,18,21,23],
                        f"Annual incentives through {result['period']}")
    sheet.line('Pools use year-to-date standard sales by principal, net of credits. Monthly commissions exclude these amounts.')
    sheet.line('Pool amounts are estimates. The report does not allocate individual shares or schedule a payout.')
    if plan.memo:
        sheet.section('Annual policy notes')
        sheet.line(plan.memo,'text')
    if not plan.pools:
        sheet.line('No annual incentive pools configured.')
        return sheet
    sheet.section('Year-to-date results in RM')
    sheet.header(['Principal','Annual target','Sales YTD','Achieved','Full pool','Indicative pool'])
    for name,target,sales,full,award in result['pools']:
        sheet.row([name,target,sales,num(sales)/num(target) if target else None,full,award],
                  ['text','money','money','ratio','money','strong','money'])
    sheet.section('Annual checkpoints')
    sheet.line('The highest checkpoint reached sets the pool. Awards at different checkpoints do not add together.')
    sheet.header(['Principal','Target reached','Sales needed (RM)','Pool (RM)'])
    for pool in plan.pools:
        for threshold,award in pool.steps:
            sheet.row([pool.name,_fraction(threshold),num(pool.target)*_fraction(threshold) if pool.target else None,award],
                      ['text','percent','money','money'])
    return sheet


_MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()


def _targets(sheet, plan, label):
    sheet.section(f'{label}. Monthly targets in RM')
    sheet.line('One monthly target per year overrides principal totals. Blanks mean pending. Unit targets are for reference.')
    sheet.header(['Name','Agent code','Rate scale',*_MONTHS,'Unit target','Months using principal totals'])
    for i,person in enumerate(plan.people):
        manager = i==len(plan.people)-1
        scale = 'Manager' if manager else 'Personal' if person.bands else 'Shared'
        targets = [person_target(plan,i,m) for m in range(1,13)]
        inherited = [month for month,t,value in zip(_MONTHS,person.targets,targets) if t is None and value is not None]
        sheet.row([person.name,person.code,scale,*targets,person.unitTarget,
                   'All months' if len(inherited)==12 else ', '.join(inherited) or 'None'],
                  ['text']*3+['money']*12)
    sheet.section(f'{plan.year} sales checkpoints')
    sheet.line('Apply the highest minimum reached. Personal rates replace the shared scale. Review means the rate is missing.')
    sheet.header(['Rate scale','Agent code','Minimum achieved','Rate'])
    scales = [('Shared','',plan.repBands),('Manager',plan.people[-1].code,plan.managerBands)]
    scales += [(p.name,p.code,p.bands) for p in plan.people[:-1] if p.bands]
    for name,code,steps in scales:
        for minimum,rate in steps:
            sheet.row([name,code,_fraction(minimum),'Review' if rate is None else _fraction(rate)],
                      ['text','text','percent','flag' if rate is None else 'percent'])
    sheet.section(f'{plan.year} monthly targets by principal in RM')
    if plan.targets:
        reps = plan.people[:-1]
        sheet.header(['Principal',*(p.name+' ('+p.code+')' for p in reps)])
        for principal,values in plan.targets.items():
            sheet.row([principal,*values],['text']+['money']*len(values))
    else:
        sheet.line('No targets by principal configured.')


def _eligibility(sheet, plan, label):
    sheet.section(f'{label}. Payment eligibility')
    sheet.line(f'Minimum gross margin is {plan.gp:g}%. Collect within {plan.window} calendar months of invoicing, including the last day.','text')
    sheet.line('Full invoice settlement required. Receipts and credits clear the balance. Only the net amount earns commission.' if plan.full else 'Commission is released proportionally with each receipt.','text')
    sheet.line('Advance payments require review.' if plan.salesRules.reviewAdvances else 'Matched advances apply on the invoice date.')
    sheet.line('Missing costs bypass the margin check.' if plan.salesRules.allowMissingCost else 'Missing costs require review.')
    sheet.line('Individual sales filters apply to replacement sales.' if plan.salesRules.countReplacementSales else 'Replacement sales excluded from individual targets.')
    sheet.line('Unpaid and low-margin standard sales count toward targets. Check disputed allocations.')
    sheet.line('Credits reduce sales in the credit month. Only excess earned commission is reversed.')
    sheet.section(f'{plan.year} exclusions and rental products')
    for title,codes in [('Sales-only agent codes',plan.ignored),('Inactive reps',plan.salesRules.inactive),
                        ('Exclude invoice numbers containing',plan.salesRules.excludedInvoiceText),
                        ('Exclude credit note numbers containing',plan.salesRules.excludedCreditText),
                        ('Excluded products',plan.salesRules.excludedProducts),('Zero cost allowed',plan.salesRules.zeroCostProducts),('Customers excluded from standard override',plan.noOverride),
                        ('Rental products',plan.rentals),('Verify rental status',plan.uncertain)]:
        sheet.line(f"{title}   {', '.join(codes) or 'None'}",'text')
    sheet.line('Excluded from sales achievement and all commissions · '+', '.join(plan.salesRules.excludedCustomers))
    sheet.line('An excluded agent can still qualify the manager for a payout under a replacement rule.')
    rules=plan.salesRules
    for code,title in rules.agentLabels.items():
        sheet.line(f'{code} · {title}','text')
    sheet.line('Manager achievement uses principal rules.' if rules.groupByPrincipal else 'Manager achievement uses standard override sales.')
    sheet.line('Group principals · '+', '.join(rules.groupPrincipals))
    for title,filters in [('Individual targets',rules.repRules),('Manager targets',rules.groupRules),('Sales categories',rules.splits)]:
        sheet.section(title+' · first match wins')
        for f in filters:
            action='Off' if not f.enabled else 'Separate' if isinstance(f,SalesSplit) else 'Include' if f.include else 'Exclude'
            scope=' · '.join(k+' '+(', '.join(v) if isinstance(v,list) else str(v)) for k,v in f.model_dump().items()
                            if v and k not in ('name','enabled','include'))
            sheet.line(f'{action} · {f.name} · {scope}','text')
    sheet.line('See Special rules for conditions that apply only to specific agents, customers or products.')
    sheet.section(f'{plan.year} customer increases')
    if not plan.increases:
        sheet.line('No customer increases configured.')
        return
    sheet.line('Multiply rep and manager commissions before rounding. Sales and targets stay the same.')
    sheet.header(['Customer','Customer code','Increase','Multiplier'])
    for inc in plan.increases:
        sheet.row([inc.name,inc.customer,_fraction(inc.percent),1+_fraction(inc.percent)],['text','text','percent','factor'])


def _special_rules(sheet, plan, label):
    sheet.section(f'{label}. Special rules in priority order')
    sheet.line('Every listed condition must match. Matching ignores case. Values in the same list are alternatives.')
    sheet.line('The first matching replacement removes standard commission, override and target credit. Bonuses can stack.')
    if not plan.specials:
        sheet.line('No special rules configured.')
    for index,rule in enumerate(plan.specials,1):
        mode = 'Replaces standard' if rule.mode=='replace' else 'Additional bonus'
        channel = {'any':'Sales and rentals','sale':'Sales only','rental':'Rentals only'}[rule.channel]
        state = 'Active' if rule.enabled else 'Disabled'
        sheet.section(f'{index}. {rule.name}     {state}     {mode}     {channel}')
        for field,codes in [('Agent codes',rule.agents),('Customers',rule.customers),('Products',rule.products),
                            ('Principals',rule.principals),('Except products',rule.exceptProducts),
                            ('Except customers',rule.exceptCustomers)]:
            if codes:
                sheet.line(f"{field}   {', '.join(codes)}",'text')
        sheet.header(['Recipient','Calculation','Payment timing','Eligible agents'])
        for role,payment in [('Sales rep',rule.rep),('Manager',rule.manager)]:
            if payment.kind=='off':
                sheet.row([role,'No payout',None,None])
                continue
            if payment.kind=='percent':
                calculation = f'{payment.value:g}% of receipts'
            elif payment.kind=='unit':
                calculation = f'RM {payment.value:,} per {payment.uom}'
            elif payment.kind=='tier':
                calculation = f'Monthly target of RM {payment.target:,} on matching sales'
            else:
                calculation = f'Successive bonuses per {payment.uom} in invoice order'
            timing = 'Full invoice settlement'
            agents = ', '.join(payment.eligible) or 'All matching'
            sheet.row([role,calculation,timing,agents if len(agents)<=300 else 'See list below'])
            if len(agents)>300:
                sheet.line(f'{role} eligibility   {agents}','text')
        for role,payment in [('Sales rep',rule.rep),('Manager',rule.manager)]:
            if payment.kind=='tier':
                sheet.header([role,'Minimum achieved','Sales needed (RM)','Rate'])
                for threshold,rate in payment.bands:
                    sheet.row([rule.name,_fraction(threshold),num(payment.target)*_fraction(threshold),
                               'Review' if rate is None else _fraction(rate)],
                              ['text','percent','money','review' if rate is None else 'percent'])
            elif payment.kind=='ladder':
                sheet.line('The count resets each year for each recipient. Units beyond this list require review.')
                sheet.header([role,'Unit number','Bonus (RM)'])
                for unit,amount in enumerate(payment.amounts,1):
                    sheet.row([rule.name,unit,amount],['text','text','money'])


def workbook(result, *, plans=None, history=None):
    """Export one collection month and the published invoice policies used for it."""
    year = int(result['period'][:4])
    if plans is None:
        plans = {year:AnnualRules.model_validate(result['policy'])}
    applicable = [plans[y] for y in result['invoiceYears'] if y in plans]
    widths = [31,22,22]+[18]*12+[16,31]
    widths += [21]*max(0,max(len(plan.people) for plan in applicable)-len(widths))
    targets = ReportSheet('Targets and rates',widths,'Sales targets and commission rates',freeze=(1,2),span=6)
    eligibility = ReportSheet('Eligibility',[37,32,26,25],'Eligibility and customer rules')
    specials = ReportSheet('Special rules',[23,42,24,35],'Special commission rules')
    targets.line('Use the invoice month to find the target and rate, even when payment arrives later.')
    for plan in applicable:
        version = result.get('version') if plan.year==year else len((history or {}).get(plan.year,[]))
        label = f'{plan.year}   {_version(version)}'
        _targets(targets,plan,label)
        _eligibility(eligibility,plan,label)
        _special_rules(specials,plan,label)
    return report_xlsx([_summary(result),_invoice_details(result),_annual_incentives(result,plans[year]),
                        targets,eligibility,specials])


def live_source(records, policy, period, current, plans=None):
    """Keep each OR allocation and each credit line once, regardless of SQL order."""
    lines, allocations, paid = {}, set(), defaultdict(int)
    months, notes, credit_ids = set(), set(), set()
    credits=[]
    until = period or current
    brands = {a[0].casefold():a[0] for a in policy['annual']}
    brands.update({k.casefold():v for k,v in policy.get('brand_map',{}).items()})
    def text(v):
        return str(v or '').strip()
    for (invoice, day, customer, agent, key, item, brand, unit, qty, net, cost,
         payment, allocation, value, credit, mismatch, *extra) in records:
        ref,kind=extra[:2] or ('','IV')
        ref=text(ref)
        day = day.isoformat()[:10]
        months.add(day[:7])
        if payment:
            payment = payment.isoformat()[:10]
            months.add(payment[:7])
        if day[:7] > until:
            continue
        ident = (text(invoice),key)
        principal=brands.get(text(brand).casefold(),text(brand))
        if kind in ('CN','AR'):
            if (kind,allocation) in credit_ids:
                raise ValueError('Duplicate credit allocation')
            credit_ids.add((kind,allocation))
            credits.append((ident,day,ref,text(customer),text(agent),text(item),principal,value,allocation))
            continue
        if ident not in lines:
            line = dict(invoice=text(invoice),date=day,customer=text(customer),agent=text(agent).upper(),
                        line=key,item=text(item).upper(),principal=principal,
                        net=num(net),cost=cost if cost is not None and cost>=0 else None,payments=[],credits=[])
            if len(extra)>2:
                ledger,project,category=extra[2:]
                line.update(ledger=text(ledger),project=text(project),category=text(category))
            line.update(live=True,uom=text(unit).upper(),qty=qty)
            if not extra and credit and credit.isoformat()[:7]<=until:
                line['review']='Credit amount unavailable. Review invoice'
            lines[ident]=line
        line=lines[ident]
        if allocation is None or (payment and payment[:7]>until):
            continue
        if allocation in allocations:
            raise ValueError('Duplicate allocation')
        allocations.add(allocation)
        if not payment or mismatch or not value or value<=0 or paid[ident]+value>line['net']:
            line['review']='Check receipt allocation'
            line.setdefault('unverified',[]).append((payment or '',value,ref))
        else:
            paid[ident]+=value
            line['payments'].append((payment,value,ref))
    standalone=[]
    for ident,day,ref,customer,agent,item,principal,value,allocation in credits:
        cfg=(plans or {}).get(int(day[:4]))
        settings=cfg.salesRules if cfg else SalesRules()
        excluded=(customer_excluded(customer,settings) or invoice_exclusion(ident[0],settings)
                  or document_match(ref,settings.excludedCreditText))
        line=lines.get(ident)
        if (line and line['customer'].casefold()==customer.casefold()
                and day>=line['date'] and value and value>0):
            line['credits'].append((day,value,ref))
        elif agent and value and value>0:
            # A known sale return with no reliable original line affects net
            # sales on its own date. A chargeback needs a verifiable receipt.
            standalone.append(dict(invoice='',originalInvoice=ident[0],line=allocation,creditOnly=ref,date=day,
                                   customer=customer,agent=agent,item=item,principal=principal,
                                   net=num(value),payments=[],credits=[],cost=None,live=True))
        elif not excluded:
            notes.add(f'{ref} · Cannot match credit to an invoice or sales agent. Review before payout.')
    return dict(months=sorted(months),lines=[*lines.values(),*standalone],notes=sorted(notes))
