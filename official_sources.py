"""V35: direct official notice boards, conservative fact-only publishing."""
import json, re, sqlite3, time, hashlib, os
from pathlib import Path
from datetime import datetime, timezone, timedelta
from contextlib import closing
from urllib.parse import urlsplit, urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

AGENT='PrabhatJobJunction/35.0'
IST=timezone(timedelta(hours=5,minutes=30))
SOURCES=(('BPSC','https://bpsc.bihar.gov.in/','Bihar'),('BSSC','https://bssc.bihar.gov.in/NoticeBoard.htm','Bihar'),('BTSC','https://btsc.bihar.gov.in/index.php/recruitment?page=0','Bihar'),('UPSC','https://www.upsc.gov.in/exam-notification/','India'),('NTA','https://nta.ac.in/NoticeBoardArchive','India'))
ROOT=Path(__file__).resolve().parent

def text(s):return ' '.join(str(s or '').split())
def official(u):
    try:
        p=urlsplit(u); h=(p.hostname or '').lower()
        return p.scheme=='https' and not p.username and not p.password and p.port in (None,443) and (h.endswith('.gov.in') or h.endswith('.nic.in') or h in {'nta.ac.in','www.nta.ac.in','data.nta.ac.in'})
    except ValueError:return False

def hostkey(u):return (urlsplit(u).hostname or '').lower().removeprefix('www.')
class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not official(newurl) or hostkey(newurl)!=hostkey(req.full_url):raise ValueError('Unapproved redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def get(u,maxbytes=5_000_000):
    if not official(u):raise ValueError('Not an allowed official URL')
    with build_opener(Redirect()).open(Request(u,headers={'User-Agent':AGENT,'Accept':'text/html,text/plain,application/pdf'}),timeout=18) as r:
        if not official(r.geturl()) or hostkey(r.geturl())!=hostkey(u):raise ValueError('Unexpected final URL')
        b=r.read(maxbytes+1)
        if len(b)>maxbytes:raise ValueError('Response too large')
        return b,r.headers.get_content_charset() or 'utf-8',r.geturl()

def board(u):
    roboturl=urljoin(u,'/robots.txt'); rp=RobotFileParser(roboturl)
    try:
        b,enc,_=get(roboturl,300000); raw=b.decode(enc,'replace')
        if '<html' in raw.lower() or '<!doctype' in raw.lower():raise ValueError('Unexpected robots response')
        rp.parse(raw.splitlines())
    except HTTPError as e:
        if e.code!=404:raise
        rp.parse([])
    if not rp.can_fetch(AGENT,u):raise ValueError('Robots disallows this board')
    rate=rp.request_rate(AGENT); delay=max(2,rp.crawl_delay(AGENT) or 0,rate.seconds/max(1,rate.requests) if rate else 0)
    if delay>30:raise ValueError('Crawl delay too long for scheduled scan')
    time.sleep(delay)
    b,enc,final=get(u)
    if not rp.can_fetch(AGENT,final):raise ValueError('Robots disallows redirected board')
    if urlsplit(final).path.rstrip('/')!=urlsplit(u).path.rstrip('/'):raise ValueError('Board redirected to another page')
    return b.decode(enc,'replace')

def day(t):
    t=text(t); m=re.fullmatch(r'(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?:,?\s+(\d{1,2}):(\d{2})\s*(AM|PM))?',t,re.I)
    if not m:return ''
    try:return datetime(int(m[3]),int(m[2]),int(m[1])).date().isoformat()
    except ValueError:return ''

def deadline_open(raw,now):
    d=day(raw)
    if not d or d<now.date().isoformat():return False
    m=re.search(r'(\d{1,2}):(\d{2})\s*(AM|PM)$',raw,re.I)
    if m:
        try:
            h=int(m[1]); minute=int(m[2]); assert 1<=h<=12 and 0<=minute<=59
            cutoff=datetime.fromisoformat(d).replace(hour=h%12+(12 if m[3].upper()=='PM' else 0),minute=minute,tzinfo=IST)
            return now<cutoff
        except (AssertionError,ValueError):return False
    return True

def category(t):
    if re.search(r'cancel|withdraw|tender|court case|corrigendum|objection disposal|not eligible|rejected|withheld|extension|extended|last date|correction|answer option',t,re.I):return ''
    if re.search(r'\b(?:answer key|response sheet)\b',t,re.I):return 'Answer Keys'
    if re.search(r'\b(?:result|results|merit list|score ?card)\b',t,re.I):return 'Results'
    if re.search(r'\b(?:admit card|hall ticket|call letter)\b',t,re.I):return 'Admit Cards'
    if re.search(r'\bsyllabus\b',t,re.I):return 'Syllabus'
    return ''

def anchors(n,base):
    out=[]
    for a in n.walk():
        if a.tag!='a':continue
        u=urljoin(base,a.attrs.get('href',''))
        if official(u) and u!=base and not urlsplit(u).fragment:out.append((text(a.text()),u))
    return out

def rows(root):
    for table in root.walk():
        if table.tag!='table':continue
        result=[]
        for tr in table.walk():
            if tr.tag!='tr':continue
            cs=[n for n in tr.children if getattr(n,'tag','') in ('td','th')]
            if cs:result.append(cs)
        if result:yield result

def candidate(name,state,base,title,cat,stamp,notice,apply='',deadline='',start='',extra=None,identity='',closed=False):
    title=text(title)[:230]
    if not title or not official(notice or base) or (apply and not official(apply)):return None
    if not re.match(re.escape(name)+r'\b',title,re.I):title=name+' '+title
    dates=[]
    for k,v in [('Notification date',stamp),('Application start date',start),('Application last date',deadline)]:
        if v:dates.append([k,v])
    groups={'Overview':[['Issuing authority',name],['Details','Refer to the official notice for complete conditions and eligibility.']], 'Important dates':dates}
    if extra:groups['Exam and result details']=extra
    links=[['Official notice board',base]]
    if notice and notice!=base:links.insert(0,['Official notice',notice])
    if apply:links.insert(0,['Official application portal',apply])
    details='PJ3:'+json.dumps({'groups':groups,'tables':[],'links':links,'starts':start,'source_date':stamp},ensure_ascii=False,separators=(',',':'))
    key=hashlib.sha256((name+'\0'+cat+'\0'+(identity or notice)).encode()).hexdigest()
    return dict(key=key,closed=closed,stamp=stamp,fields=dict(title=title,category=cat,state=state,qualification='',department=name,summary='Official '+name+' update. Check the notice for complete details.',details=details,deadline=deadline,official_url=base,apply_url=apply,notice_url=notice if notice!=base else '',published=1,demo=0))

def parse(name,base,state,html,now):
    import sources as legacy
    root=legacy.Tree(html).root; posts=[]; review=[]; matched=False
    today=now.date().isoformat(); recent=(now.date()-timedelta(days=30)).isoformat()
    def queue(t,u,why):
        if t and len(t)>10 and official(u) and len(review)<60:review.append({'source':name,'title':text(t)[:240],'url':u,'reason':why})
    for table in rows(root):
        for idx,header in enumerate(table[:4]):
            hs=' | '.join(text(c.text()).lower() for c in header)
            if name=='UPSC' and 'name of exam' in hs and 'notification date' in hs and 'last date' in hs:kind='upsc'
            elif name=='BTSC' and 'advertisement name' in hs and 'application last date' in hs:kind='btsc'
            elif name=='BSSC' and 'date' in hs and ('subject' in hs or 'notice' in hs or 'description' in hs or 'particular' in hs):kind='bssc'
            elif name=='NTA' and ('title' in hs or 'notice' in hs or 'subject' in hs):kind='nta'
            else:continue
            matched=True
            for cs in table[idx+1:]:
                vals=[text(c.text()) for c in cs]; aa=[a for c in cs for a in anchors(c,base)]
                if kind=='upsc' and len(vals)>=7:
                    title,stamp,exam,_,raw=vals[:5]; start=day(stamp); end=day(raw)
                    if not (start and end and start<=end):continue
                    apply=next((u for l,u in anchors(cs[5],base) if 'apply' in l.lower()),'')
                    notice=next((u for l,u in anchors(cs[6],base) if urlsplit(u).path.lower().endswith('.pdf')),base)
                    if re.search(r'\b(?:LDCE|limited departmental)\b',title,re.I):queue(title,notice,'Departmental eligibility; manual review');continue
                    if not apply:queue(title,notice,'No official apply link');continue
                    p=candidate(name,state,base,title,'Latest Jobs',start,notice,apply,end,start,[['Exam date',exam],['Application closing time (IST)',raw]],identity=title.casefold(),closed=not(start<=today and deadline_open(raw,now)))
                    if p:posts.append(p)
                elif kind=='btsc' and len(vals)>=9:
                    _,ad,title,rawstart,_,rawend,fee,_,status=vals[:9]; start,end=day(rawstart),day(rawend)
                    if not (start and end and start<=end and re.search(r'\d+/20\d{2}',ad)):continue
                    notice=next((u for l,u in anchors(cs[7],base)),base)
                    apply=next((u for l,u in anchors(cs[8],base) if re.search(r'apply|registration|register',l,re.I)),'')
                    closed='closed' in status.lower() or not(start<=today and deadline_open(rawend,now))
                    if not apply and not closed:queue(title,notice,'No official apply link');continue
                    p=candidate(name,state,base,title+' (Advt. '+ad+')','Latest Jobs','',notice,apply,end,start,[['Advertisement number',ad],['Payment last date',fee]],identity=ad,closed=closed)
                    if p:posts.append(p)
                elif kind=='bssc':
                    dates=[day(v) for v in vals if day(v)]; title=max(vals,key=len,default=''); cat=category(title)
                    notice=next((u for l,u in aa if urlsplit(u).path.lower().endswith('.pdf')), '')
                    if len(dates)!=1 or not notice or not cat or not recent<=dates[0]<=today:
                        if dates and recent<=dates[0]<=today and aa:queue(title,aa[0][1],'Date, category or notice needs review')
                        continue
                    p=candidate(name,state,base,title,cat,dates[0],notice,identity=notice)
                    if p:posts.append(p)
                elif kind=='nta' and aa:
                    queue(max(vals,key=len,default=''),aa[0][1],'Official notice date and eligibility not yet extracted')
            break
    if name in ('BPSC','NTA'):
        for a in root.walk():
            if a.tag!='a':continue
            t=text(a.text()); u=urljoin(base,a.attrs.get('href',''))
            if official(u) and (category(t) or re.search(r'\b(?:advertisement|notification|application|important notice|date extended)\b',t,re.I)) and len(t)>25:queue(t,u,'Official notice requires date / PDF review')
        if name=='NTA' and not review:
            for table in rows(root):
                for cs in table[:60]:
                    if len(cs)>=2:
                        aa=[a for c in cs for a in anchors(c,base)]
                        if aa:queue(max([text(c.text()) for c in cs],key=len),aa[0][1],'Official notice requires date / PDF review')
    if not matched and not review:raise ValueError('Expected official notice layout not found')
    return posts,list({(x['title'],x['url']):x for x in review}.values())

def scan(db,full=False,*,preview=False):
    if not preview and (ROOT/'SCAN_PAUSED').exists():print('V35 PAUSED',flush=True);return False
    # V37 production: NTA release notices only
    live = not preview and os.environ.get("V37_NTA_LIVE") == "1"
    if not preview and not live:
        print("V37 production flag missing; refusing import",flush=True);return False
    now=datetime.now(IST); results={}; reviews=[]; failed=[]
    for name,base,state in SOURCES:
        if live and name!="NTA":continue
        try:
            posts,r=parse(name,base,state,board(base),now)
            if live or (preview and os.environ.get("V36_PDF_PREVIEW")=="1"):
                from official_pdf_v36 import enrich
                posts,r=enrich(name,base,state,posts,r,now)
            results[name]=posts;reviews+=r
            print('V35 SOURCE:',name,'eligible candidates:',sum(not p['closed'] for p in posts),'review:',len(r),flush=True)
        except Exception as e:
            failed.append(name); print('V35 SOURCE FAILED:',name,type(e).__name__,str(e)[:180],flush=True)
    for r in reviews:print('V35 REVIEW:',r['source'],r['title'],'|',r['reason'],'|',r['url'],flush=True)
    if not results:print('SCAN REPORT: V35 all official sources failed; no state changed',flush=True);return False
    import sources as legacy
    with closing(db()) as c:
        c.execute('CREATE TABLE IF NOT EXISTS v35_official(key TEXT PRIMARY KEY, source TEXT NOT NULL, post_id INTEGER NOT NULL UNIQUE)')
        # Do not deploy stale prior snapshots if an existing source cannot be read.
        owners={r[0] for r in c.execute('SELECT DISTINCT source FROM v35_official')}
        if owners.intersection(failed):print('SCAN REPORT: V35 existing source unavailable; keep current live deployment',flush=True);return False
        added=updated=closed=0
        try:
            for name,posts in results.items():
                seen=set()
                for p in posts:
                    key=p['key']; f=p['fields']; seen.add(key)
                    row=c.execute('SELECT post_id FROM v35_official WHERE key=?',(key,)).fetchone()
                    if p['closed']:
                        if row:c.execute('UPDATE posts SET published=0 WHERE id=? AND published=1',(row[0],));closed+=1
                        continue
                    if row:
                        pid=row[0]; old=c.execute('SELECT * FROM posts WHERE id=?',(pid,)).fetchone()
                        if not old:continue
                        if any(old[k]!=v for k,v in f.items()):c.execute('UPDATE posts SET '+','.join(k+'=?' for k in f)+',updated=CURRENT_TIMESTAMP WHERE id=?',(*f.values(),pid));updated+=1
                    else:
                        if any(legacy.same_event(old,f) for old in c.execute('SELECT * FROM posts WHERE demo=0')):continue
                        pid=c.execute('INSERT INTO posts('+','.join(f)+',created) VALUES('+','.join('?' for _ in f)+',?)',(*f.values(),(p['stamp'] or now.date().isoformat())+' 00:00:00')).lastrowid
                        c.execute('INSERT INTO v35_official VALUES(?,?,?)',(key,name,pid)); added+=1;print('PUBLISHED:',f['title'],flush=True)
                    c.execute('INSERT OR REPLACE INTO auto_fact_posts VALUES(?,?,?)',('official:v35:'+key,f['category'],pid))
                    c.execute('INSERT OR REPLACE INTO v12_verified VALUES(?,?)',(pid,time.time()))
                # Do not treat disappearance from a paginated board as cancellation.
            if live and "NTA" in results:
                cutoff=(now.date()-timedelta(days=14)).isoformat()
                expired=c.execute("UPDATE posts SET published=0 WHERE published=1 AND date(created)<? AND id IN (SELECT post_id FROM v35_official WHERE source='NTA')",(cutoff,)).rowcount
                closed+=expired
            msg=f'V35 {added} published; {updated} updated; {closed} closed; {len(reviews)} review; {len(failed)} sources failed'
            for name in results:c.execute('INSERT OR REPLACE INTO source_status VALUES(?,?,?)',(name,now.isoformat(),msg))
            c.commit()
        except Exception:c.rollback();raise
    legacy.refresh_duplicates(db)
    print('SCAN REPORT:',msg,flush=True);return True
