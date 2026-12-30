"""Supervisor for the existing UITM Forecast task. Runs as the standard reader."""
from pathlib import Path
import json, logging, logging.handlers, os, re, shutil, subprocess, sys, tempfile, time
from urllib import request, error, parse
from zipfile import ZipFile
from io import BytesIO

ROOT=Path(__file__).resolve().parent
STATE=ROOT/'releases'
REPO='MaxwellFung/uitm-tools'
BASE='https://api.github.com/repos/'+REPO
FILES=('site_server.py','commission.py','api.py','excel.py','forecast.py','passwords.py',
       'index.html','portal.js','app.css','uitm-logo.png')
RUNS='/actions/workflows/ci.yml/runs?branch=main&event=push&per_page=1'
_runs_cache=None


def poll_interval():
    return 5 if (ROOT/'github.token').is_file() else 120


def retry_delay(exc):
    delay=max(60,poll_interval())
    if isinstance(exc,error.HTTPError):
        headers=exc.headers or {}
        if exc.code==401:
            delay=max(delay,600)
        retry=headers.get('Retry-After','')
        if retry.isdigit():
            delay=max(delay,int(retry))
        reset=headers.get('X-RateLimit-Reset','')
        if headers.get('X-RateLimit-Remaining')=='0' and reset.isdigit():
            delay=max(delay,int(reset)-int(time.time())+2)
    return delay

class Redirect(request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        url=parse.urlsplit(newurl)
        if url.scheme!='https' or url.hostname!='codeload.github.com':
            raise ValueError('Unexpected download host')
        return request.Request(newurl,headers={'User-Agent':'uitm-releases'})

def github(path,archive=False):
    global _runs_cache
    headers={'User-Agent':'uitm-releases','Accept':'application/vnd.github+json'}
    token=ROOT/'github.token'
    if token.exists():
        headers['Authorization']='Bearer '+token.read_text('ascii').strip()
    conditional=path==RUNS and 'Authorization' in headers
    if conditional and _runs_cache:
        headers['If-None-Match']=_runs_cache[0]
    req=request.Request(BASE+path,headers=headers)
    try:
        with request.build_opener(Redirect).open(req,timeout=20) as resp:
            data=resp.read(8_000_001)
            etag=resp.headers.get('ETag')
    except error.HTTPError as exc:
        if exc.code==304 and conditional and _runs_cache:
            exc.close()
            return _runs_cache[1]
        raise
    if len(data)>8_000_000:raise ValueError('Response exceeds size limit')
    result=data if archive else json.loads(data)
    if path==RUNS:
        _runs_cache=(etag,result) if conditional and etag else None
    return result

def valid(sha):
    return isinstance(sha,str) and bool(re.fullmatch('[a-f0-9]{40}',sha))

def approved():
    runs=github(RUNS)['workflow_runs']
    if not runs:return None
    run=runs[0]
    sha=run['head_sha']
    if (run['status']=='completed' and run['conclusion']=='success' and
        run['head_branch']=='main' and run['event']=='push' and
        run['head_repository']['full_name'].lower()==REPO.lower() and valid(sha)):
        return sha
    return None

def unpack(data,dest):
    with ZipFile(BytesIO(data)) as archive:
        prefix=archive.namelist()[0].split('/')[0]+'/'
        for name in FILES:
            info=archive.getinfo(prefix+name)
            if not 0<info.file_size<=2_000_000:raise ValueError('Unexpected file size')
            contents=archive.read(info)
            if name.endswith('.py'):compile(contents,name,'exec')
            (dest/name).write_bytes(contents)

def mark(name,value):
    tmp=STATE/(name+'.tmp')
    tmp.write_text(value,encoding='ascii')
    tmp.replace(STATE/name)

def get(name):
    f=STATE/name
    if not f.exists():return ''
    value=f.read_text('ascii').strip()
    return value if valid(value) else ''

def path_for(sha):
    return STATE/sha if valid(sha) else ROOT

def stage(sha):
    if not valid(sha):raise ValueError('Invalid commit')
    if github('/branches/main')['commit']['sha']!=sha:return False
    data=github('/zipball/'+sha,True)
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        folder=Path(tmp)/'app'
        folder.mkdir()
        unpack(data,folder)
        if github('/branches/main')['commit']['sha']!=sha:return False
        if path_for(sha).exists():shutil.rmtree(path_for(sha))
        folder.rename(path_for(sha))
    return True

def serve(sha,port):
    sys.path.insert(0,str(path_for(sha)))
    import site_server as site
    site.password_record=(ROOT/'website.auth').read_text('ascii').strip()
    site.api.secret=json.loads((ROOT/'keys.json').read_text('ascii'))['invoice']
    result=site.calculate(*site.snapshot(),3)
    if not result['rows'] or all(r[-1] for r in result['rows']):
        raise RuntimeError('No usable forecasts')
    @site.app.get('/health/version',include_in_schema=False)
    def version():return {'release':sha or 'original','pid':os.getpid()}
    site.api.uvicorn.run(site.app,host='127.0.0.1',port=port,access_log=False,proxy_headers=False)

def launch(sha,port=8766):
    if sha and not valid(sha):raise ValueError('Bad release')
    return subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'serve',sha or 'original',str(port)],
        cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def stop(p):
    if p.poll() is None:
        p.terminate()
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=10)

def ready(p,port):
    local=request.build_opener(request.ProxyHandler({}))
    deadline=time.monotonic()+75
    while time.monotonic()<deadline and p.poll() is None:
        time.sleep(1)
        try:
            base='http://127.0.0.1:'+str(port)
            with local.open(base+'/health/version',timeout=2) as r:
                if json.load(r)['pid']!=p.pid:continue
            with local.open(base+'/',timeout=2) as r:
                if b'UITM' in r.read(50000):return True
        except (OSError,ValueError,KeyError):pass
    return False

def switch(old,sha,port=8766,probe_port=18766):
    probe=launch(sha,probe_port)
    try:
        if not ready(probe,probe_port):raise RuntimeError('Preflight failed')
    finally:stop(probe)
    if github('/branches/main')['commit']['sha']!=sha:return old
    stop(old)
    p=launch(sha,port)
    try:
        if not ready(p,port):raise RuntimeError('Health check failed')
        mark('previous',get('active'))
        mark('active',sha)
    except Exception:
        stop(p)
        raise
    logging.info('Live %s',sha)
    return p

def main():
    handler=logging.handlers.RotatingFileHandler(STATE/'deploy.log',maxBytes=250000,backupCount=2)
    logging.basicConfig(level=logging.INFO,handlers=[handler],format='%(asctime)s %(message)s')
    live=get('active')
    if live and not path_for(live).is_dir():live=get('previous')
    p=launch(live)
    try:
        if not ready(p,8766):
            logging.error('Startup failed for %s',live or 'original')
            if not live:return
            stop(p)
            fallback=get('previous')
            p=launch(fallback)
            if not ready(p,8766):return
            mark('failed',live)
            mark('active',fallback)
        next_poll=0
        while p.poll() is None:
            if time.monotonic()>=next_poll:
                next_poll=time.monotonic()+poll_interval()
                try:
                    sha=approved()
                    if sha and sha not in (get('active'),get('failed')) and stage(sha):
                        logging.info('Testing %s',sha)
                        try:p=switch(p,sha)
                        except RuntimeError:
                            mark('failed',sha)
                            logging.error('Release failed. Retaining previous version.')
                            if p.poll() is not None:p=launch(get('active'))
                        for folder in STATE.iterdir():
                            if valid(folder.name) and folder.name not in (get('active'),get('previous'),get('failed')):
                                shutil.rmtree(folder)
                except Exception as exc:
                    next_poll=time.monotonic()+retry_delay(exc)
                    logging.warning('Update deferred: %s %s',type(exc).__name__,getattr(exc,'code',''))
                    if p.poll() is not None:p=launch(get('active'))
            time.sleep(max(0.1,min(1,next_poll-time.monotonic())))
    finally:stop(p)

if __name__=='__main__':
    if sys.argv[1:2]==['serve']:
        serve('' if sys.argv[2]=='original' else sys.argv[2],int(sys.argv[3]))
    else:main()
