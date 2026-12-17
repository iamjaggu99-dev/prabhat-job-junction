import re, threading, time, json, hashlib, zipfile
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit,urldefrag
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from datetime import datetime,timezone,date,timedelta
from collections import defaultdict
from difflib import SequenceMatcher
SOURCES=(('SarkariResult','https://www.sarkariresult.com/','India'),)
HOSTS={'www.sarkariresult.com','sarkariresult.com'}
AGENT='PrabhatJobJunction/21.0'
LOCK=threading.Lock()
APPLICATION_CATS={'Latest Jobs','Bihar Jobs','Admissions','Scholarships','Government Schemes'}
DATERX=r"\b(\d{1,2})[-./](\d{1,2})[-./](20\d{2})\b"
def clean(s):return ' '.join(s.split())

def india_today():return (datetime.now(timezone.utc)+timedelta(hours=5,minutes=30)).date().isoformat()

def parse_day(text):
    text=clean(text).replace('–','-').replace('—','-')
    m=re.search(r'\b(20\d{2})-(\d{1,2})-(\d{1,2})\b',text)
    if m:
        try:return date(*map(int,m.groups())).isoformat()
        except ValueError:return ''
    m=re.search(DATERX,text)
    if m:
        try:return date(int(m[3]),int(m[2]),int(m[1])).isoformat()
        except ValueError:return ''
    for pat,formats in [(r'\b\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\s*,?\s+20\d{2}\b',('%d %B %Y','%d %b %Y')),(r'\b[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?\s*,?\s+20\d{2}\b',('%B %d %Y','%b %d %Y'))]:
        m=re.search(pat,text,re.I)
        if m:
            value=re.sub(r'(?<=\d)(st|nd|rd|th)\b','',m[0],flags=re.I).replace(',','')
            for fmt in formats:
                try:return datetime.strptime(clean(value),fmt).date().isoformat()
                except ValueError:pass
    return ''

def date_label(label):
    s=clean(re.sub(r'[^\w ]',' ',label.lower())).strip()
    for name,rx in _DATE_FIELDS:
        if re.fullmatch(rx,s,re.I):return name
    return ''

def date_value(value):
    v=clean(value).strip(' .:;');
    iso_range=re.fullmatch(r'(20\d{2}-\d{2}-\d{2})\s*([–&])\s*(20\d{2}-\d{2}-\d{2})',v)
    if iso_range and parse_day(iso_range[1]) and parse_day(iso_range[3]) and iso_range[1]<=iso_range[3]:return iso_range[1]+' '+iso_range[2]+' '+iso_range[3]
    v=re.sub(r'\s*\((?:(?:date )?extend(?:ed)?|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\)\s*$','',v,flags=re.I).strip(' .:;'); v=re.sub(r'(?<=\d)(?:st|nd|rd|th)\b','',v,flags=re.I)
    if v.casefold()=='check official notice':return 'Check official notice'
    if re.fullmatch(r'notify later|to be (?:notified|announced)(?: later)?|not announced|soon',v,re.I):return 'To be announced'
    # Do not truncate a range to its first date. Validate complete dates only.
    if re.fullmatch(r'20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}[-./]\d{1,2}[-./]20\d{2}|\d{1,2} [A-Za-z]{3,9},? 20\d{2}|[A-Za-z]{3,9} \d{1,2},? 20\d{2}',v):return parse_day(v)
    m=re.fullmatch(r'(\d{1,2})\s*([-–—&]|and|to)\s*(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2})',v,re.I)
    if m:
        a=parse_day(f'{m[1]} {m[4]} {m[5]}');b=parse_day(f'{m[3]} {m[4]} {m[5]}')
        if a and b and a<=b:return a+(' & ' if m[2].lower() in ('&','and') else ' – ')+b
    parts=re.split(r'\s+to\s+',v,flags=re.I)
    if len(parts)==2 and all(parse_day(x) for x in parts):
        a,b=map(parse_day,parts)
        if a<=b:return a+' – '+b
    if re.fullmatch(r'[A-Za-z]{3,9} 20\d{2}',v):
        for fmt in ('%B %Y','%b %Y'):
            try:return datetime.strptime(v,fmt).strftime('%B %Y')
            except ValueError:pass
    return ''

def tidy_dates(rows):
    values={}
    for row in rows:
        if not isinstance(row,(list,tuple)) or len(row)!=2:continue
        k,v=map(str,row); k=date_label(k); v=date_value(v)
        if k and v:values.setdefault(k,set()).add(v)
    conflicts=set(); out=[]
    for k,_ in _DATE_FIELDS:
        opts=values.get(k,set())
        if not opts:continue
        if len(opts)>1:opts=opts-{'To be announced'}
        if len(opts)>1 or 'Check official notice' in opts:conflicts.add(k);out.append([k,'Check official notice'])
        else:out.append([k,next(iter(opts))])
    cleanmap=dict(out)
    start=cleanmap.get('Application start date',''); end=cleanmap.get('Application last date',''); fee=cleanmap.get('Fee payment last date','')
    for k,v in [('Application last date',end),('Fee payment last date',fee)]:
        if re.fullmatch(r'20\d\d-\d\d-\d\d',start) and re.fullmatch(r'20\d\d-\d\d-\d\d',v) and v<start:conflicts.add(k)
    return [[k,'Check official notice' if k in conflicts else v] for k,v in out],conflicts

def tidy_obj(obj):
    groups=obj.get('groups',{}); dates,conflicts=tidy_dates(groups.get('Important dates',[])); groups['Important dates']=dates
    for k,rows in list(groups.items()):
        if k=='Important dates':continue
        seen=set();out=[]
        for row in rows:
            if not isinstance(row,(list,tuple)) or len(row)!=2:continue
            label,val=map(lambda x:clean(str(x)),row)
            if not label or not val:continue
            if k=='Application fee':
                m=re.fullmatch(r'(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d+)?)\s*(?:/\s*-?|-)?',val,re.I)
                if m:val='₹'+m[1]
            key=(label.casefold(),val.casefold())
            if key not in seen:seen.add(key);out.append([label,val])
        groups[k]=out
    tables=[]; seen=set()
    for t in obj.get('tables',[]):
        if t.get('section')=='Important dates':continue
        key=(t.get('section'),tuple(t.get('headers',[])))
        # Merge only identical tables, not separate tables sharing generic headers.
        sig=(key,tuple(tuple(r) for r in t.get('rows',[])))
        if sig not in seen:seen.add(sig);tables.append(t)
    obj['tables']=tables
    return obj,conflicts

def display_title(title):
    title=clean(str(title or ''))
    # Strip promotional suffixes only; never strip substantive words or exam stages.
    title=re.sub(r'\s*[:|–—-]?\s*\b(?:download link|link)\s*[:|–—-]?\s*(?:out|released|available|activated|active)\s*[!.]*$', '', title, flags=re.I)
    title=re.sub(r'\s*[:|–—-]?\s*\b(?:out|released|declared|download link)\s*[!.]*$', '', title, flags=re.I)
    return title.strip(' :|-–—')

def presentation_obj(obj):
    obj,conflicts=tidy_obj(obj)
    # Merge only genuinely multi-valued fields, never alternative qualifications or age bands.
    for section, label in [('Application fee','Payment method'),('Selection process','Stage mentioned')]:
        rows=obj.get('groups',{}).get(section,[]); values=[]; merged=[]; pos=None
        for k,v in rows:
            if k.casefold()==label.casefold():
                if pos is None:pos=len(merged)
                if v.casefold() not in [x.casefold() for x in values]:values.append(v)
            else:merged.append([k,v])
        if values:merged.insert(pos,[label,', '.join(values)])
        if rows:obj['groups'][section]=merged
    for t in obj.get('tables',[]):
        seen=set(); rows=[]
        for r in t.get('rows',[]):
            key=tuple(clean(str(x)).casefold() for x in r)
            if key not in seen:seen.add(key);rows.append(r)
        t['rows']=rows
    return obj,conflicts

def audit_facts(data):
    # Consistency checks, not independent confirmation of a notice.
    obj=json.loads(data['details'][4:]); obj,conflicts=tidy_obj(obj)
    if conflicts & _CORE:raise ParseReject('Conflicting core dates')
    dates=dict(obj['groups'].get('Important dates',[]))
    if data['category'] in APPLICATION_CATS and dates.get('Application last date')!=data['deadline']:
        raise ParseReject('Application deadline inconsistent')
    totals={re.sub(r',','',v) for k,v in obj['groups'].get('Vacancy details',[]) if k.casefold()=='total posts' and re.fullmatch(r'[\d,]+',v)}
    if len(totals)>1:raise ParseReject('Conflicting total vacancies')
    # Check only unequivocal amounts for the exact same fee label; leave scope-specific fees alone.
    amounts=defaultdict(set)
    for k,v in obj['groups'].get('Application fee',[]):
        if re.fullmatch(r'₹[\d,]+(?:\.\d+)?',v):amounts[k.casefold()].add(float(v[1:].replace(',','')))
    if any(len(v)>1 for v in amounts.values()):raise ParseReject('Conflicting fee amounts for same category')
    if not authority_url(data['apply_url'],data['apply_url']):raise ParseReject('Invalid official action link')
    return data

def cat_key(cat):return 'Jobs' if cat in ('Latest Jobs','Bihar Jobs') else cat

def identity(title):
    t=title.casefold().replace('&',' and ')
    t=re.sub(r'\b(?:for\s+)?\d[\d,]*\s*(?:posts?|vacancies|seats)\b',' ',t)
    t=re.sub(r'\b(?:online form|apply online|date extend(?:ed)?|last date extended|re opened|reopened|re open|recruitment|vacancy|notification|latest|new|live|released|declared|out|apply now)\b',' ',t)
    return ' '.join(re.findall(r'[^\W_]+',t,flags=re.UNICODE))

def specific_notice(url):
    try:
        u=urlsplit(url or ''); path=u.path.rstrip('/').lower()
        if not authority_url(url or '',url or '') or not path or not path.endswith('.pdf'):return ''
        return (u.hostname or '').lower().removeprefix('www.')+path
    except ValueError:return ''

def same_event(a,b):
    if cat_key(a['category'])!=cat_key(b['category']):return False
    x,y=identity(a['title']),identity(b['title'])
    if x and x==y:return True
    ya,yb=set(re.findall(r'\b20\d{2}\b',x)),set(re.findall(r'\b20\d{2}\b',y))
    if ya and yb and not ya.intersection(yb):return False
    if cat_key(a['category'])=='Jobs':
        n=specific_notice(a['notice_url']); m=specific_notice(b['notice_url'])
        if n and n==m:return True
    # Conservative: near-identical title with matching years and stage words.
    if not ya or not yb:return False
    stages=lambda t:set(re.findall(r'\b(?:pre|prelim|preliminary|main|mains|final|tier|phase|paper|interview|skill|physical)\b(?:\s+[123iv]+\b)?',t))
    if stages(x)!=stages(y):return False
    sx,sy=set(x.split()),set(y.split())
    return min(len(sx),len(sy))>=4 and len(sx&sy)/len(sx|sy)>=.84 and SequenceMatcher(None,x,y).ratio()>=.88

def duplicate_candidate(c,data):
    cats=('Latest Jobs','Bihar Jobs') if cat_key(data['category'])=='Jobs' else (data['category'],)
    return next((r for r in c.execute('SELECT * FROM posts WHERE published=1 AND demo=0 AND category IN ('+','.join('?' for _ in cats)+')',cats) if same_event(r,data) and not (r['category'] in APPLICATION_CATS and r['deadline'] and r['deadline']<india_today() and data['deadline'] and data['deadline']>=india_today())),None)

def quality_hold(db):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS quality_hold_v10(post_id INTEGER PRIMARY KEY)')
        ids=[]
        for r in c.execute('SELECT id,category,deadline,details FROM posts WHERE published=1'):
            if r[1] not in APPLICATION_CATS or not (r[3] or '').startswith('PJ3:'):continue
            try:
                obj=json.loads(r[3][4:]); rows,conflicts=tidy_dates(obj.get('groups',{}).get('Important dates',[])); d=dict(rows)
                if conflicts & _CORE or (d.get('Application last date') and d['Application last date']!=r[2]):ids.append((r[0],))
            except (ValueError,TypeError,AttributeError):ids.append((r[0],))
        c.execute('DELETE FROM quality_hold_v10');c.executemany('INSERT INTO quality_hold_v10 VALUES(?)',ids)

def refresh_duplicates(db):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS duplicate_posts_v4(post_id INTEGER PRIMARY KEY,canonical_id INTEGER NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS auto_fact_posts(url TEXT,category TEXT,post_id INTEGER,PRIMARY KEY(url,category))')
        auto={r[0] for r in c.execute('SELECT post_id FROM auto_fact_posts')}
        rows=c.execute('SELECT * FROM posts WHERE published=1 AND demo=0 ORDER BY updated DESC,id DESC').fetchall()
        # Prefer a non-expired post, then a manual post; retain every underlying record.
        rows=sorted(rows,key=lambda r:(r['category'] in APPLICATION_CATS and bool(r['deadline']) and r['deadline']<india_today(),r['id'] in auto))
        keep=defaultdict(list); hidden=[]
        for r in rows:
            peers=keep[cat_key(r['category'])]; match=next((p for p in peers if same_event(p,r)),None)
            if match and r['id'] in auto:hidden.append((r['id'],match['id']))
            elif match and r['id'] not in auto and identity(match['title'])==identity(r['title']):hidden.append((r['id'],match['id']))
            else:peers.append(r)
        c.execute('DELETE FROM duplicate_posts_v4');c.executemany('INSERT INTO duplicate_posts_v4 VALUES(?,?)',hidden)

_DATE_FIELDS=[('Notification date',r'(?:notification|advertisement)(?: issue| release| published)?(?: date)?'),('Application start date',r'(?:(?:online )?(?:apply|application|registration)(?: online)? (?:re[ -]?start|start|begin|opening|open)(?: date| on)?|start date)'),('Application last date',r'(?:(?:online )?(?:apply|application|registration|form submission)(?: online)? (?:last|closing|end)(?: date| on)?|last date|closing date)'),('Fee payment last date',r'(?:(?:fee(?: payment)?|payment|exam fee) (?:last|closing|end)(?: date| on)?|last date (?:for |of )?(?:fee|payment))'),('Correction last date',r'(?:(?:form )?(?:correction|edit(?:ing)?|modify)) (?:last|closing|end)(?: date)?'),('Correction window',r'(?:correction|edit)(?: window| date| period)?'),('Admit card date',r'(?:admit card|hall ticket|call letter)(?: available| release| download| released| issue)?(?: date| on)?'),('Exam city date',r'exam city(?: details)?(?: available| release)?(?: date)?'),('Exam date',r'(?:[a-z]+ )?exam(?:ination)? date'),('Result date',r'(?:result|merit list)(?: declared| release| declaration)?(?: date)?'),('Answer key date',r'answer key(?: release| available)?(?: date)?')]

_CORE={'Application start date','Application last date','Fee payment last date'}

# Explicit institution directory. Never crawl arbitrary links found in articles.
DIRECTORY={
'Bihar recruitment': [('BPSC','https://bpsc.bihar.gov.in/'),('BPSC application','https://bpsconline.bihar.gov.in/'),('BSSC','https://bssc.bihar.gov.in/'),('BPSSC','https://bpssc.bihar.gov.in/'),('CSBC','https://csbc.bihar.gov.in/'),('BTSC','https://btsc.bihar.gov.in/'),('State Health Society','https://shs.bihar.gov.in/'),('Bihar Vidhan Sabha','https://vidhansabha.bihar.gov.in/'),('Bihar Vidhan Parishad','https://biharvidhanparishad.gov.in/'),('Patna High Court','https://patnahighcourt.gov.in/'),('Bihar Civil Courts','https://patna.dcourts.gov.in/'),('Bihar Government departments','https://state.bihar.gov.in/'),('Bihar employment services','https://detjob.bihar.gov.in/'),('Bihar Police Building Corporation','https://bpbcc.bihar.gov.in/Home/Careers')],
'Central recruitment': [('UPSC','https://upsc.gov.in/'),('SSC','https://ssc.gov.in/'),('RRB Apply','https://rrbapply.gov.in/'),('Railway Recruitment Board','https://www.rrbcdg.gov.in/'),('Indian Railways','https://indianrailways.gov.in/'),('IBPS','https://www.ibps.in/'),('SBI Careers','https://sbi.bank.in/web/careers'),('RBI','https://opportunities.rbi.org.in/'),('India Post','https://www.indiapost.gov.in/'),('Indian Army','https://joinindianarmy.nic.in/'),('Indian Navy','https://www.joinindiannavy.gov.in/'),('Indian Air Force','https://careerairforce.gov.in/'),('CRPF','https://rect.crpf.gov.in/'),('BSF','https://rectt.bsf.gov.in/'),('CISF','https://cisfrectt.cisf.gov.in/'),('ITBP','https://recruitment.itbpolice.nic.in/'),('DRDO','https://www.drdo.gov.in/'),('ISRO','https://www.isro.gov.in/'),('ESIC','https://www.esic.gov.in/'),('AIIMS exams','https://www.aiimsexams.ac.in/'),('KVS','https://kvsangathan.nic.in/'),('NVS','https://navodaya.gov.in/'),('Supreme Court','https://www.sci.gov.in/'),('National Career Service','https://www.ncs.gov.in/'),('Employment News','https://employmentnews.gov.in/')],
'Entrance, teaching and admissions': [('CTET','https://ctet.nic.in/'),('NTA','https://www.nta.ac.in/'),('NTA exam portals','https://exams.nta.nic.in/'),('JEE Main','https://jeemain.nta.nic.in/'),('NEET UG','https://neet.nta.nic.in/'),('CUET UG','https://cuet.nta.nic.in/'),('CUET PG','https://exams.nta.nic.in/cuet-pg/'),('UGC NET','https://ugcnet.nta.nic.in/'),('CSIR NET','https://csirnet.nta.nic.in/'),('NBEMS','https://natboard.edu.in/'),('MCC counselling','https://mcc.nic.in/'),('JoSAA counselling','https://josaa.nic.in/'),('IGNOU','https://www.ignou.ac.in/'),('CBSE','https://www.cbse.gov.in/'),('BCECEB / Bihar entrance','https://bceceboard.bihar.gov.in/'),('Bihar Board','https://biharboardonline.com/'),('OFSS Bihar','https://ofssbihar.net/'),('Bihar university directory','https://bshec.bihar.gov.in/universities-colleges/universities/'),('Bihar Higher Education','https://betastate.bihar.gov.in/HED/'),('National Scholarship Portal','https://scholarships.gov.in/'),('Bihar Medhasoft','https://medhasoft.bihar.gov.in/')]
}
AUTHORITY_EXTRA={urlsplit(u).hostname.removeprefix('www.') for rows in DIRECTORY.values() for _,u in rows}|{'sbi.co.in','bank.sbi','rbi.org.in','ibpsonline.ibps.in','nta.ac.in','nbe.edu.in','cbseit.in','biharboardonline.bihar.gov.in','bsebstet.org','apply-bpssc.com','deledregistration.cbrt.co.in','agnipathvayu.cdac.in','joinindiancoastguard.cdac.in','afcat.edcil.co.in','consortiumofnlus.ac.in','iimcat.ac.in','upprpb.in','upessc.org','ppuponline.in'}
def authority_url(href,base):
    try:
        u=urlsplit(urljoin(base,href)); h=u.hostname or ''
        if u.scheme=='http' and not u.username and not u.password and u.port in (None,80):u=u._replace(scheme='https',netloc=h)
        if u.scheme!='https' or u.username or u.password or u.port not in (None,443):return ''
        if h in HOSTS or 'resultbharat' in h or 'fastjobsearchers' in h:return ''
        return u.geturl() if any(h==x or h.endswith('.'+x) for x in AUTHORITY_EXTRA|{'gov.in','nic.in','ac.in'}) else ''
    except ValueError:return ''
def allowed(url):
    try:
        u=urlsplit(url);return u.scheme=='https' and u.hostname in HOSTS and not u.username and not u.password and u.port in (None,443)
    except ValueError:return False
class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl):raise ValueError('Unexpected redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch(url,limit=3_000_000):
    if not allowed(url):raise ValueError('Unexpected source host')
    with build_opener(Redirect()).open(Request(url,headers={'User-Agent':AGENT,'Accept':'text/html,text/plain'}),timeout=15) as r:
        if urlsplit(url).path not in ('','/','/robots.txt') and urlsplit(r.geturl()).path.rstrip('/')!=urlsplit(url).path.rstrip('/'):raise ValueError('Article redirect; refused to mix pages')
        b=r.read(limit+1)
        if len(b)>limit:raise ValueError('Response too large')
        return b.decode(r.headers.get_content_charset() or 'utf-8','replace')
class Node:
    def __init__(self,tag='',attrs=()):self.tag=tag;self.attrs=dict(attrs);self.children=[]
    def text(self):return clean(' '.join(x if isinstance(x,str) else x.text() for x in self.children))
    def walk(self):
        yield self
        for x in self.children:
            if isinstance(x,Node):yield from x.walk()
class Tree(HTMLParser):
    def __init__(self,html):
        super().__init__(convert_charrefs=True);self.root=Node();self.stack=[self.root];self.feed(html)
    def handle_starttag(self,tag,attrs):
        if tag in ('li','p','tr','td','th'):
            close={'li':{'li'},'p':{'p'},'tr':{'tr','td','th'},'td':{'td','th'},'th':{'td','th'}}[tag]
            stop={'li':{'ul','ol'},'p':{'div','section','article'},'tr':{'table','tbody','thead','tfoot'},'td':{'tr','table'},'th':{'tr','table'}}[tag]
            for i in range(len(self.stack)-1,0,-1):
                if self.stack[i].tag in stop:break
                if self.stack[i].tag in close:del self.stack[i:];break
        n=Node(tag,attrs);self.stack[-1].children.append(n)
        if tag not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):self.stack.append(n)
    def handle_startendtag(self,tag,attrs):
        n=Node(tag,attrs);self.stack[-1].children.append(n)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i].tag==tag:del self.stack[i:];break
    def handle_data(self,t):self.stack[-1].children.append(t)
BAD=re.compile(r'fast\s*job\s*searchers|result\s*bharat|sarkari\s*result|telegram|whatsapp|instagram|facebook|copyright',re.I)
def safe_fact(t):return bool(t and len(t)<=180 and not BAD.search(t) and not re.search(r'https?://|www\.',t,re.I))
def skip_node(n):
    return n.tag in ('nav','aside','footer','script','style','noscript','iframe','form','header') and n.tag!='header' or bool(re.search(r'\b(?:sidebar|related-posts?|related-jobs|social-share|advertisement-banner|top-jobs|footer|navbar)\b',n.attrs.get('class','')+' '+n.attrs.get('id',''),re.I))
def walk(n):
    if skip_node(n):return
    yield n
    for x in n.children:
        if isinstance(x,Node):yield from walk(x)
def cat_for(t,path=''):
    t=t.lower()
    for rx,c in [(r'answer key|response sheet','Answer Keys'),(r'admit card|hall ticket|call letter|exam city|exam date|time table|date sheet','Admit Cards'),(r'\bresult\b|merit list|cut.?off','Results'),(r'\bsyllabus\b|model paper','Syllabus'),(r'scholarship','Scholarships'),(r'admission|entrance|counselling|ctet|stet|\btet\b|jee main|\bjeecup\b|\bcmat\b|\bnift\b|\bneet\b|\bcuet\b|\bnet\b|exam form','Admissions'),(r'yojana|scheme','Government Schemes'),(r'recruitment|vacanc|bharti|apprentice|online form|apply online|entry form|\bexam\b','Latest Jobs')]:
        if re.search(rx,t):return c
    return ''
SECTIONS={'current job':'Latest Jobs','admit card':'Admit Cards','result':'Results','syllabus':'Syllabus','answer key':'Answer Keys','admission':'Admissions','scholarship':'Scholarships','sarkari yojana':'Government Schemes'}
# V30 ResultBharat-only adapter. Keep existing fact/official-link/date validators.
RB_ROOT='https://www.resultbharat.com/'
RB_INDEXES={'index','home','result','results','admit-card','admitcard','latest-jobs','latestjobs','admission','syllabus','answer-key','answerkey','top-online-form','toponlineform','about','about-us','contact','contact-us','privacy','privacy-policy','disclaimer','terms','terms-of-use','age-calculator','agecalculator','last-date-reminder'}

def rb_extract(html,source):
    out={}
    for n in walk(Tree(html).root):
        if n.tag!='a':continue
        title=clean(n.text()); href=n.attrs.get('href','')
        try:u=urlsplit(urljoin(source[1],href))
        except ValueError:continue
        if not allowed(u.geturl()) or u.query or not re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]*\.html',u.path,re.I):continue
        stem=u.path[1:-5].lower().replace('_','-')
        if stem in RB_INDEXES or not re.search(r'20\d{2}',stem+' '+title):continue
        if len(title)<12 or BAD.search(title) or re.search(r'\bsoon\b|purn(?:e|i)[a-z]*[ -]*(?:university|univ)|purneau',title,re.I):continue
        cat=cat_for(title)
        if re.search(r'\b(?:D\.?El\.?Ed|DElEd|HTET|UPTET)\b',title,re.I) and re.search(r'apply|online form|entrance|admission',title,re.I):cat='Admissions'
        if not cat:continue
        target=RB_ROOT.rstrip('/')+u.path
        # A source page can be listed in several stages. Prefer an application listing,
        # but the primary article heading and exact official action must agree later.
        score=(cat in APPLICATION_CATS, bool(re.search(r'\b20\d{2}\b',title)),len(title))
        if target not in out or score>out[target][0]:out[target]=(score,(title[:250],cat,target))
    return [x[1] for x in out.values()]


def rb_date_line(text):
    if ':' not in text:return text
    k,v=map(str.strip,text.split(':',1))
    if re.fullmatch(r'last date (?:for|of|to) (?:apply|application|registration|apply online)',k,re.I):k='Application last date'
    elif re.fullmatch(r'last date (?:for|of|to) (?:fee pay(?:ment)?|pay(?:ment)? fee)',k,re.I):k='Fee payment last date'
    elif re.fullmatch(r'last date (?:for |of |to )?pay(?:ment)? (?:exam )?fee',k,re.I):k='Fee payment last date'
    elif re.fullmatch(r'exam held on',k,re.I):k='Exam date'
    # Only strip an explicit, syntactically valid clock suffix from a single exact date.
    # The existing portal stores calendar-day deadlines; never extend the calendar date.
    clock=re.fullmatch(r'(.+?)\s*\((?:(?:0?[1-9]|1[0-2]):[0-5]\d\s*[AP]M|(?:[01]?\d|2[0-3]):[0-5]\d)\)',v,re.I)
    if clock and date_label(k) and re.fullmatch(r'20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}[-./]\d{1,2}[-./]20\d{2}|\d{1,2} [A-Za-z]{3,9},? 20\d{2}|[A-Za-z]{3,9} \d{1,2},? 20\d{2}',clock[1].strip()) and parse_day(clock[1]):
        v=clock[1].strip()
    return k+': '+v


# V32 ResultBharat layout compatibility
def rb_heading_label(text):
    # Ignore ornamental leading/trailing icons and punctuation, not substantive words.
    return re.sub(r'^[^\w]+|[^\w]+$','',clean(text),flags=re.UNICODE).strip()

def rb_link_marker(text):
    return bool(re.fullmatch(r'(?:important|useful|official)\s+links?(?:\s+section)?',rb_heading_label(text),re.I))

def rb_normalize(html,discovered,cat,target):
    # ResultBharat articles often append a second SEO/FAQ article. Use only the
    # primary H1 and its first structured data / Important Links block.
    from html import escape as esc
    if re.search(r'<title[^>]*>\s*(?:Just a moment|Access denied|Attention required|Verify you are human)',html,re.I):raise ValueError('Source challenge; no verification changed')
    root=Tree(html).root
    started=False; done=False; in_links=False; section=''; title=''; stamp=''; chunks=[]; linkrows=[]; seen=set(); got_marker=False
    # A legacy page may use a matching H2 instead of H1. Never choose a random sidebar heading.
    heads=[n for n in walk(root) if n.tag=='h1']
    primary=heads[0] if heads else next((n for n in walk(root) if n.tag=='h2' and cat_key(cat_for(n.text()))==cat_key(cat) and relevant_heading(n.text(),discovered) and set(re.findall(r'\b20\d{2}\b',n.text())) & set(re.findall(r'\b20\d{2}\b',discovered))),None)
    # V33 institution heading compatibility
    org_heading_seen=False
    def institution_heading(text):
        t=clean(text)
        # Only a department name before factual sections, not a second article.
        if len(t)>120 or re.search(r'\d|\b(?:result|admit card|answer key|syllabus|recruitment|vacancy|apply|online form|exam|admission|notification)\b',t,re.I):return False
        pairs=[(r'\bAFCAT\b',r'(?:Career\s+)?Indian Air Force(?:\s*\(IAF\))?'),(r'\bUPSC\b|National Defence Academy',r'Union Public Service Commission(?:\s*\(UPSC\))?')]
        if any(re.search(a,title,re.I) and re.fullmatch(b,t,re.I) for a,b in pairs):return True
        m=re.search(r'\(([A-Z]{2,12})\)\s*$',t)
        return bool(m and re.search(r'\b'+re.escape(m[1])+r'\b',title,re.I) and re.search(r'\b(?:commission|board|university|force|council|department|institute|bank|railway|authority)\b',t,re.I))
    def marker_node(n):
        return n.tag in ('h2','h3','h4','h5','h6','th','td','p','strong','b','span','div') and len(n.text())<=60 and rb_link_marker(n.text())
    def set_stamp(text):
        nonlocal stamp
        if stamp:return
        m=re.search(r'\b(?:Post(?:ed)?\s+Date|Post(?:ed)?\s+On|Last\s+Updated(?:\s+On)?|Updated\s+On|Date\s+Updated)\s*[:\-–]?\s*(.{1,90})',text,re.I)
        if m:stamp=parse_day(m[1])
    def heading(n):return n.tag in ('h2','h3','h4','h5','h6')
    def put_heading(g):
        nonlocal section
        if g!=section:chunks.append('<h3>'+esc(g)+'</h3>');section=g
    def put_line(t):
        t=clean(t)
        if not t or BAD.search(t):return
        if not stamp and re.search(r'\b(?:Post Date|Last Updated|Updated On)\s*:',t,re.I):return
        if section and len(t)<=1500:chunks.append('<p>'+esc(rb_date_line(t) if section=='Important dates' else t)+'</p>')
    def row_links(cells):
        if len(cells)<2:return
        label=cells[0].text()
        if not safe_fact(label) or re.search(r'\b(?:soon|not active|closed|expired)\b',label,re.I):return
        for cell in cells[1:]:
            for a in walk(cell):
                if a.tag!='a' or re.search(r'\b(?:soon|not active|closed|expired)\b',a.text(),re.I):continue
                u=authority_url(a.attrs.get('href',''),target)
                if u and (label,u) not in seen:
                    seen.add((label,u));linkrows.append('<tr><td>'+esc(label)+'</td><td><a href="'+esc(u,quote=True)+'">'+esc(a.text()[:180])+'</a></td></tr>')
    def visit(n):
        nonlocal started,done,in_links,section,title,stamp,got_marker,org_heading_seen
        if done or skip_node(n):return
        if n is primary:
            title=clean(n.text());started=True;return
        if n.tag=='h1' and started:
            if not org_heading_seen and not section and not chunks and not got_marker and institution_heading(n.text()):
                org_heading_seen=True
                print('V33: institution heading accepted',flush=True)
                return
            done=True;return
        if not started:
            for x in n.children:
                if isinstance(x,Node):visit(x)
            return
        # Important links may be a standalone heading or a merged table cell.
        if marker_node(n):
            if got_marker:done=True;return
            got_marker=True;in_links=True;section='';return
        if heading(n):
            h=rb_heading_label(n.text())
            set_stamp(h)
            if in_links:
                if re.search(r'faq|frequently asked|hot trends|related|why apply|latest updates',h,re.I):done=True
                return
            g=section_type(h)
            if g and g!='Important links':
                # Normalize heading names to the old parser's accepted headings.
                if g=='Eligibility':g='Eligibility'
                put_heading(g)
                if g=='Vacancy details' and re.search(r'\btotal\b',h,re.I):
                    m=re.search(r'\btotal\s+(?:vacanc\w*|posts?|seats?)\s*:?\s*([\d,]+)',h,re.I)
                    if m:put_line(m[1])
            elif re.search(r'faq|hot trends|related jobs|top online form',h,re.I):section=''
            return
        if n.tag=='tr' and in_links:
            cells=[x for x in n.children if isinstance(x,Node) and x.tag in ('td','th')]
            # A containing layout row must not hide the real table rows.
            if len(cells)>=2 and not any(x.tag=='tr' for cell in cells for x in list(cell.walk())[1:]):row_links(cells);return
        if n.tag=='table' and not in_links and section and not any(x.tag=='table' or marker_node(x) for x in list(n.walk())[1:]):
            rows=rows_of(n)
            # Do not treat heading+lists layout tables as factual row grids.
            if rows and all(not any(x.tag in ('ul','ol','h1') or (heading(x) and section_type(x.text())) for x in cell.walk()) for r in rows for cell in r):
                rendered=[]
                for r in rows:
                    if any(x.tag=='a' for cell in r for x in cell.walk()):continue
                    vals=[cell.text() for cell in r]
                    if len(vals)<2:continue
                    if section=='Important dates' and len(vals)==2:
                        vals=rb_date_line(vals[0]+': '+vals[1]).split(': ',1)
                    rendered.append('<tr>'+''.join('<'+('th' if cell.tag=='th' else 'td')+'>'+esc(v)+'</'+('th' if cell.tag=='th' else 'td')+'>' for cell,v in zip(r,vals))+'</tr>')
                if rendered:chunks.append('<table>'+''.join(rendered)+'</table>')
                return
        if n.tag in ('li','p','div','span','td','time','small','strong','b') and not any(x.tag in ('li','p','div','table','tr','td','h1','h2','h3','h4','h5','h6','ol','ul') for x in list(n.walk())[1:]):
            t=n.text()
            set_stamp(t)
            if not in_links and not any(x.tag=='a' for x in n.walk()):put_line(t)
            return
        # A Post Date may be in a plain text node beside a bold label.
        if not stamp and not in_links:
            direct=clean(' '.join(x if isinstance(x,str) else x.text() for x in n.children if isinstance(x,str) or x.tag in ('b','strong','span','time')))
            set_stamp(direct)
        for x in n.children:
            if isinstance(x,Node):visit(x)
    visit(root)
    if not title or not got_marker or not linkrows:
        # Log structure only, not the source HTML or credentials.
        print('V32 LAYOUT:', 'heading='+str(bool(title)), 'links_marker='+str(got_marker), 'official_rows='+str(len(linkrows)), 'h1='+str(len(heads)),flush=True)
        raise ParseReject('ResultBharat primary heading / official link table missing')
    # Do not import a later exam stage from a mixed article under the wrong category.
    actual=cat_for(title) or cat
    if re.search(r'\b(?:D\.?El\.?Ed|DElEd|HTET|UPTET)\b',title,re.I) and re.search(r'apply|online form|entrance|admission',title,re.I):actual='Admissions'
    if cat_key(actual)!=cat_key(cat):raise ParseReject('Listing and primary article category disagree')
    # The existing validator consumes a scoped normalized DOM, never the original article HTML.
    return '<h1>'+esc(title)+'</h1><div class="post-date">'+esc(stamp)+'</div><div class="job-body"><div class="job-main">'+''.join(chunks)+'</div><div class="job-footer"><h3>'+esc(title)+'</h3><table class="job-table-link">'+''.join(linkrows)+'</table></div></div>'


# V34 SarkariResult discovery and scoped structured article adapter
SR_ROOT='https://www.sarkariresult.com/'
SR_SECTIONS={'result':'Results','admit card':'Admit Cards','latest job':'Latest Jobs','answer key':'Answer Keys','syllabus':'Syllabus','admission':'Admissions','certificate':'','outsourcing / offline jobs':'Latest Jobs','important':''}
SR_ALTS={}
def sr_has(n,c):return c in n.attrs.get('class','').split()
def sr_extract(html,source):
    root=Tree(html).root
    bodies=[n for n in root.walk() if sr_has(n,'entry-content')]
    if len(bodies)!=1:raise ParseReject('SarkariResult homepage content missing or ambiguous')
    buckets={}; counts={}
    for parent in walk(bodies[0]):
        heads=[n for n in parent.children if isinstance(n,Node) and n.tag in ('p','h2','h3') and sr_has(n,'gb-headline') and n.text().casefold() in SR_SECTIONS]
        if len(heads)!=1:continue
        key=heads[0].text().casefold();counts.setdefault(key,0)
        for li in walk(parent):
            if li.tag!='li':continue
            for a in walk(li):
                if a.tag!='a':continue
                title=clean(a.text());u=urlsplit(urljoin(SR_ROOT,a.attrs.get('href','')))
                if not allowed(u.geturl()):
                    print('V34 EXTERNAL LISTING (not fetched):',title,flush=True);continue
                if u.query or not re.fullmatch(r'/[A-Za-z0-9-]+/[A-Za-z0-9-]+/?',u.path) or len(title)<12 or BAD.search(title):continue
                counts[key]+=1
                target=SR_ROOT.rstrip('/')+u.path.rstrip('/')+'/'
                cat=SR_SECTIONS[key]
                if key=='important':cat=cat_for(title)
                if key=='certificate':cat='' # no public certificate category in this portal
                if cat=='Latest Jobs' and cat_for(title) in ('Admissions','Scholarships','Government Schemes'):cat=cat_for(title)
                if key=='outsourcing / offline jobs' and re.search(r'offline|walk.in',title,re.I):cat='' # no offline application model
                buckets.setdefault(target,[]).append((title[:250],cat,target))
    if not counts:raise ParseReject('No known homepage sections found')
    SR_ALTS.clear();SR_ALTS.update(buckets)
    print('V34 HOME:',sum(counts.values()),'listing entries;',len(buckets),'unique URLs;',counts,flush=True)
    result=[]
    for u,items in buckets.items():
        usable=[x for x in items if x[1]]
        if not usable:
            print('V34 UNSUPPORTED:',items[0][0],flush=True);continue
        result.append(usable[0])
    return result

def sr_label(t):return re.sub(r'^[^\w]+|[^\w]+$','',clean(t)).strip()
def sr_normalize(html,discovered,cat,target):
    from html import escape as esc
    root=Tree(html).root
    bodies=[n for n in root.walk() if sr_has(n,'entry-content')]
    if len(bodies)!=1:raise ParseReject('SarkariResult article content missing or ambiguous')
    body=bodies[0]
    heads=[n for n in root.walk() if n.tag=='h1' and sr_has(n,'entry-title')]
    if not heads:heads=[n for n in root.walk() if n.tag=='h1']
    if len(heads)!=1:raise ParseReject('SarkariResult primary article title missing or ambiguous')
    title=clean(heads[0].text()); actual=cat_for(title)
    if re.search(r'\brecruitment\b|\bvacancy\b|\bbharti\b',title,re.I) and not re.search(r'admit card|result|answer key',title,re.I):actual='Latest Jobs'
    options=SR_ALTS.get(target,[(discovered,cat,target)])
    matching=[(t,c) for t,c,_ in options if c and (not actual or cat_key(c)==cat_key(actual)) and relevant_heading(t,title)]
    if not matching:raise ParseReject('Listing and primary article stage/title disagree')
    discovered,cat=matching[0]
    meta=[n.attrs.get('content','') for n in root.walk() if n.tag=='meta' and n.attrs.get('property') in ('article:modified_time','og:updated_time','article:published_time')]
    modified=[n.attrs.get('content','') for n in root.walk() if n.tag=='meta' and n.attrs.get('property')=='article:modified_time']
    stamp=next((parse_day(t) for t in modified+meta if parse_day(t)),'')
    chunks=[]; linkrows=[]; section=''; in_links=False; done=False; marker=False; seen=set()
    def put(g,t):
        t=clean(t)
        if t and not BAD.search(t) and len(t)<=1500:chunks.append('<h3>'+esc(g)+'</h3><p>'+esc(rb_date_line(t) if g=='Important dates' else t)+'</p>')
    def group(t):
        t=sr_label(t)
        if re.fullmatch(r'(?:some )?(?:useful important|important useful|useful|important|official|download)\s+links?(?:\s+section)?',t,re.I):return 'Important links'
        return section_type(t) if len(t)<=110 else ''
    def setgroup(g):
        nonlocal section,in_links,marker
        if g=='Important links':in_links=True;marker=True;section=''
        elif not in_links:section=g
    def visit(n):
        nonlocal section,done,in_links,stamp
        if done or skip_node(n):return
        h=n.text() if n.tag in ('h1','h2','h3','h4','h5','h6','strong','b','p','td','th') else ''
        if n.tag in ('h1','h2','h3','h4','h5','h6'):
            if re.search(r'frequently asked|\bfaq\b|related (?:jobs|posts)|latest updates|disclaimer',h,re.I):done=True;return
            g=group(h)
            if g:setgroup(g)
            elif not in_links:section=''
            return
        if n.tag in ('strong','b','p','td','th') and h and len(h)<=80 and not any(x.tag in ('li','ul','ol','a','tr','table') for x in list(n.walk())[1:]):
            g=group(h)
            if g and (':' not in h or g=='Important links') and (not in_links or g=='Important links'):setgroup(g);return
        if n.tag=='tr':
            cells=[x for x in n.children if isinstance(x,Node) and x.tag in ('td','th')]
            if len(cells)>=2 and not any(x.tag=='tr' for c in cells for x in list(c.walk())[1:]):
                if in_links:
                    label=cells[0].text()
                    if safe_fact(label) and not re.search(r'\b(?:soon|not active|closed|expired)\b',label,re.I):
                        for c in cells[1:]:
                            for a in walk(c):
                                if a.tag!='a' or re.search(r'\b(?:soon|not active|closed|expired)\b',a.text(),re.I):continue
                                u=authority_url(a.attrs.get('href',''),target)
                                if u and (label,u) not in seen:
                                    seen.add((label,u));linkrows.append('<tr><td>'+esc(label)+'</td><td><a href="'+esc(u,quote=True)+'">'+esc(a.text()[:180])+'</a></td></tr>')
                    return
                if section and not any(x.tag in ('h1','h2','h3','h4','h5','h6','ul','ol','a') or (x.tag in ('strong','b','p','td','th') and group(x.text())) for c in cells for x in c.walk()):
                    vals=[c.text() for c in cells]
                    if all(safe_fact(t) for t in vals):
                        if len(vals)==2:put(section,vals[0]+': '+vals[1])
                        else:chunks.append('<h3>'+esc(section)+'</h3><table><tr>'+''.join('<'+c.tag+'>'+esc(v)+'</'+c.tag+'>' for c,v in zip(cells,vals))+'</tr></table>')
                    return
        if n.tag in ('li','p','td','th') and not any(x.tag in ('li','p','div','table','tr','td','th','h1','h2','h3','h4','h5','h6','ol','ul') for x in list(n.walk())[1:]):
            t=n.text()
            if not stamp:
                m=re.search(r'\b(?:Post Date|Last Updated|Updated On|Post Update)\s*[:\-]?\s*(.+)',t,re.I)
                if m:stamp=parse_day(m[1])
            if section and not in_links and not any(x.tag=='a' for x in n.walk()):put(section,t)
            return
        for x in n.children:
            if isinstance(x,Node):visit(x)
    visit(body)
    if not marker or not linkrows:raise ParseReject('SarkariResult official action table missing; marker='+str(marker)+' rows='+str(len(linkrows)))
    normalized='<h1>'+esc(title)+'</h1><div class="post-date">'+esc(stamp)+'</div><div class="job-body"><div class="job-main">'+''.join(chunks)+'</div><div class="job-footer"><h3>'+esc(title)+'</h3><table class="job-table-link">'+''.join(linkrows)+'</table></div></div>'
    return normalized,discovered,cat


def extract(html,source):
    return sr_extract(html,source)

def section_type(h):
    h=h.casefold()
    if re.search(r'top (?:sarkari |government )?jobs|related|similar|latest updates|other jobs|popular|follow us|faq|disclaimer|copyright|more jobs',h):return ''
    for rx,group in [(r'important links?\b|download links?\b|apply online links?\b|official links?\b|useful links?\b','Important links'),(r'important dates|application dates|schedule','Important dates'),(r'application fee|exam fee|payment mode','Application fee'),(r'age limit|age relaxation','Age limit'),(r'vacanc|total posts?|total seats?|seat matrix|seat details','Vacancy details'),(r'eligib|qualification','Eligibility'),(r'salary|pay scale|stipend','Pay and salary'),(r'selection process|mode of selection','Selection process'),(r'syllabus|exam pattern|test pattern|exam scheme','Exam pattern'),(r'physical standards|physical test','Physical standards'),(r'required documents|documents required|document list|list of documents','Required documents'),(r'how to apply|application process','Application process'),(r'download instructions|how to download|instructions','Application and exam instructions'),(r'summary|overview','Overview'),(r'exam details|result details|admit card details|cut.?off','Exam and result details')]:
        if re.search(rx,h):return group
    return ''
COMMON=set('minimum maximum total fee payment relaxation category documents required important dates start last examination exam schedule selection process marks duration instructions how mode physical standards result details merit list cut off seats seat matrix pay salary scale scheme overview summary download useful official important links apply online registration qualification eligibility for of the and criteria examination course wise category age limit online apply links important website download notice pdf information test pattern posts details application recruitment vacancy application online form download admit card result answer key syllabus exam important dates eligibility detail details salary pay scale age limit selection process government apply notification post posts total india bihar test pattern summary overview official links 2026 2027 2025'.split())
def words(t):return set(re.findall(r'\b[a-z][a-z0-9]{2,}\b',t.casefold()))-COMMON
def relevant_heading(h,title):
    # Only a heading naming this exact subject can resume after an unrelated block.
    ht=words(h); tt=words(title)
    return bool(ht&tt) and (len(ht&tt)>=2 or any(len(x)>=3 for x in ht&tt))
def rows_of(t):
    out=[]
    for tr in walk(t):
        if tr.tag!='tr':continue
        cells=[x for x in tr.children if isinstance(x,Node) and x.tag in ('th','td')]
        if cells:out.append(cells)
    # Expand rowspans/colspans into a rectangular grid without borrowing data from another table.
    result=[]; pending={}
    for cells in out:
        grid={}; nxt={}
        for col,(cell,left) in pending.items():
            grid[col]=cell
            if left>1:nxt[col]=(cell,left-1)
        col=0
        for cell in cells:
            while col in grid:col+=1
            try: width=max(1,min(16,int(cell.attrs.get('colspan',1)))); height=max(1,min(100,int(cell.attrs.get('rowspan',1))))
            except ValueError:width=height=1
            for j in range(width):
                grid[col+j]=cell
                if height>1:nxt[col+j]=(cell,height-1)
            col+=width
        pending=nxt
        if grid:result.append([grid.get(i,Node('td')) for i in range(max(grid)+1)])
    return result


def action_kind(label,cat):
    l=clean(label).casefold()
    if re.search(r'telegram|whatsapp|instagram|facebook|twitter|join channel|correction|\botr\b|one.time.registration|last date',l):return ''
    if re.search(r'official (?:website|portal)|open official',l):return 'official'
    if re.search(r'notification|advertisement|prospectus|information bulletin|official notice',l):return 'notice'
    if cat in APPLICATION_CATS:
        if re.search(r'admit card|result|syllabus|answer key',l):return ''
        if re.search(r'apply|application form|registration|register|applicant login|candidate login|counselling|login',l):return 'action'
    else:
        pat={'Results':r'result|merit list|score.?card|cut.?off|marks','Admit Cards':r'admit card|call letter|hall ticket|exam city|city slip|schedule|time table','Answer Keys':r'answer key|response sheet','Syllabus':r'syllabus|exam pattern'}.get(cat,r'(?!)')
        if re.search(pat,l):return 'action'
    return ''

def article_links(root,title,cat,target):
    # The live site's action table is inside div.job-footer, not the site footer.
    # Locate a unique job-body; never read related-job lists or global navigation.
    has_class=lambda n,c:c in n.attrs.get('class','').split()
    bodies=[n for n in root.walk() if has_class(n,'job-body')]
    if len(bodies)!=1:return []
    footers=[n for n in bodies[0].walk() if n.tag=='div' and has_class(n,'job-footer')]
    if len(footers)!=1:return []
    foot=footers[0]
    tables=[n for n in foot.walk() if n.tag=='table' and has_class(n,'job-table-link')]
    if len(tables)!=1:return []
    headings=[n.text() for n in foot.walk() if n.tag in ('h2','h3','h4')]
    if not headings or not relevant_heading(headings[0],title):return []
    out=[];seen=set()
    for cells in rows_of(tables[0]):
        if len(cells)<2:continue
        label=cells[0].text()
        if BAD.search(label):continue
        for cell in cells[1:]:
            for anchor in walk(cell):
                if anchor.tag!='a':continue
                text=anchor.text()
                if re.search(r'\b(?:soon|not active|closed|expired|coming soon)\b',text,re.I):continue
                u=authority_url(anchor.attrs.get('href',''),target)
                if not u:continue
                kind=action_kind(label,cat) or action_kind(text,cat)
                # OTR is useful, but never substitutes for the actual application.
                if cat in APPLICATION_CATS and re.search(r'one.time.registration|\botr\b',label,re.I):kind='auxiliary'
                if not kind:continue
                if u not in seen:out.append((kind,label,u));seen.add(u)
    return out

class ParseReject(ValueError):pass


# State-specific eligibility: never infer permission from fee or caste categories.
STATE_PATHS={'up':'Uttar Pradesh','rj':'Rajasthan','raj':'Rajasthan','mp':'Madhya Pradesh','jh':'Jharkhand','hr':'Haryana','uk':'Uttarakhand','pb':'Punjab','cg':'Chhattisgarh','hp':'Himachal Pradesh','dl':'Delhi','wb':'West Bengal','od':'Odisha','or':'Odisha','as':'Assam','ap':'Andhra Pradesh','ts':'Telangana','tg':'Telangana','tn':'Tamil Nadu','ka':'Karnataka','kl':'Kerala','mh':'Maharashtra','gj':'Gujarat','goa':'Goa','jk':'Jammu and Kashmir','la':'Ladakh','tr':'Tripura','mn':'Manipur','ml':'Meghalaya','mz':'Mizoram','nl':'Nagaland','sk':'Sikkim','ar':'Arunachal Pradesh','br':'Bihar','bihar':'Bihar'}
STATE_NAMES=set(STATE_PATHS.values())-{'Bihar'}
def recruitment_state(title,target,prior):
    path=urlsplit(target).path.strip('/').split('/')[0].lower()
    if path in STATE_PATHS:return STATE_PATHS[path]
    if prior=='Bihar':return prior
    for state in sorted(STATE_NAMES,key=len,reverse=True):
        if re.match(r'^'+re.escape(state)+r'\b',title,re.I):return state
    for rx,state in [(r'UPSSSC|UPPSC|UP Police|UPPRPB','Uttar Pradesh'),(r'RSSB|RSMSSB|RPSC','Rajasthan'),(r'JSSC|JPSC','Jharkhand'),(r'MPESB|MPPSC','Madhya Pradesh'),(r'HSSC|HPSC','Haryana'),(r'UKSSSC|UKPSC','Uttarakhand'),(r'OSSSC|OPSC|OSSC','Odisha'),(r'CGPSC|CG Vyapam','Chhattisgarh'),(r'WBPSC|WB Police','West Bengal'),(r'PSSSB','Punjab')]:
        if re.match(r'^(?:'+rx+r')\b',title,re.I):return state
    return prior

def bihar_eligibility(state,lines):
    if state not in STATE_NAMES:return ''
    # Only unqualified, explicit permission from this article's eligibility sections.
    # Restriction / mixed / conditional language prevents a green label.
    positive=False; limited=False; restricted=False; uncertain=False
    for line in lines:
        t=clean(line).lower().replace('–','-').replace('’',"'")
        if not t:continue
        if re.search(r'\b(?:domicile|residen\w*|local|other states?|outside (?:the )?state|all states?|bihar)\b',t):
            if re.search(r'\b(?:not eligible|ineligible|cannot apply|can not apply|not allowed|not permitted|only (?:local|domicile|resident)|only (?:the )?(?:candidates|applicants) (?:of|from|belonging to)|domicile (?:is )?(?:mandatory|required|compulsory)|must (?:be|possess|have)|(?:local|resident|domicile).*only (?:are )?eligible)\b',t):restricted=True
            if re.search(r'\b(?:subject to|except|unless|provided that|condition|preference|certain posts|some posts|local language)\b',t):uncertain=True
            if re.search(r'\b(?:other states?|outside (?:the )?state|non[- ]domicile).*\b(?:general|unreserved|ur)\b',t):limited=True
            pattern=r'(?:candidates|applicants) (?:from|of|belonging to) (?:all states(?: of india)?|any state(?: of india)?|other states?|bihar) (?:can|may|are eligible to|are allowed to) apply(?: online)?(?: also)?'
            alt=r'(?:other state|all state|bihar|outside state) (?:candidates|applicants) (?:can|may|are eligible to|are allowed to) apply(?: online)?(?: also)?'
            if re.fullmatch(r'(?:note\s*:\s*)?(?:'+pattern+'|'+alt+r')[.!]?',t):positive=True
            elif re.fullmatch(r'(?:note\s*:\s*)?(?:'+pattern+'|'+alt+r') (?:as|under|in) (?:the )?(?:general|unreserved|ur) category(?: only)?[.!]?',t):positive=True;limited=True
            elif not re.search(r'\b(?:reservation|relaxation|fee|general|unreserved|ur)\b',t):uncertain=True
    if restricted or uncertain:return 'check'
    if positive:return 'general' if limited else 'listed'
    return 'check'

def facts(html,discovered,cat,target):
    html,discovered,cat=sr_normalize(html,discovered,cat,target)
    root=Tree(html).root; heads=[n.text() for n in walk(root) if n.tag=='h1']
    if len(heads)!=1:raise ParseReject(f"Expected one article heading; found {len(heads)}")
    title=re.sub(r'\s+(?:https?://)?(?:[a-z0-9-]+\.)+(?:in|com|org|gov)(?:/\S*)?\s*$','',heads[0],flags=re.I).strip()
    if not safe_fact(title) or len(title)<12:raise ParseReject("Invalid article title")
    if not relevant_heading(discovered,title):raise ParseReject("Listing title does not match article title")
    listed_years=set(re.findall(r"\b20\d{2}\b",discovered)); page_years=set(re.findall(r"\b20\d{2}\b",title))
    if listed_years and page_years and not listed_years & page_years:raise ParseReject("Listing and article years disagree")
    if re.search(r'\bsoon\b|purn(?:e|i)[a-z]*[ -]*(?:university|univ)|purneau',title,re.I):raise ParseReject('Excluded or not yet released')
    # Use the article's own title; the same URL may occur under several homepage categories.
    # A recruitment title containing syllabus PDF remains a recruitment, not a syllabus post.
    if re.search(r'\brecruitment\b|\bvacancy\b|\bbharti\b',title,re.I) and re.search(r'apply|online form|recruitment|vacancy',title,re.I) and not re.search(r'\b(?:admit card|result|answer key)\b',title,re.I):cat='Latest Jobs'
    else:cat=cat_for(title) or cat
    if cat=='Bihar Jobs':cat='Latest Jobs'
    state='Bihar' if urlsplit(target).path.startswith('/br/') or re.search(r'\b(?:Bihar|BPSC|BSSC|BPSSC|CSBC|BTSC|BCECEB?|BSEB|BRABU|LNMU|PPU|VKSU)\b',title,re.I) else 'India'
    state=recruitment_state(title,target,state)
    eligibility_lines=[]
    groups={};tables=[];links=[];seen=set();dates=[];official=notice=action='';start=False;section='';section_heading='';blocked=False;updated='';advt='';fee_scope=''
    def add(g,k,v):
        k,v=clean(k),clean(v)
        if g=='Exam pattern':
            stage=re.search(r'\b(pre(?:liminary)?|main(?:s)?|tier[ -]?[iv123]+|phase[ -]?[iv123]+)\b',section_heading,re.I)
            if stage:k=stage[0].title()+' — '+k
        if not safe_fact(k) or not safe_fact(v):return
        if (g,k.casefold(),v.casefold()) in seen:return
        seen.add((g,k.casefold(),v.casefold()));groups.setdefault(g,[]).append([k,v])
    def pair(g,k,v):
        if g=='Important dates' or date_label(k):
            if date_label(k):dates.append([k,v]);return
            if g=='Important dates':return
        if g in ('Application fee','Age limit','Overview','Exam and result details','Eligibility','Pay and salary','Physical standards','Vacancy details','Required documents','Exam pattern'):
            # Keep factual label/value fields; reject prose and links.
            if len(v.split())<=22:add(g,k,v)
    def line(g,t):
        nonlocal fee_scope
        if g=='Application fee' and re.fullmatch(r'Application Fee for .{1,80}',t,re.I):
            fee_scope=t[len('Application Fee for '):];return
        if g in ('Eligibility','Overview','Application and exam instructions','Vacancy details','Age limit','Application process','Required documents') and t:eligibility_lines.append(t[:4000])
        if not t or BAD.search(t) or re.search(r'https?://|www\.',t,re.I):return
        if g in ('Application fee','Application and exam instructions') and re.search(r' aadhaar|aadhar|a\s*adhaar|आधार', ' '+t,re.I) and re.search(r'biometric|बायोमेट्रिक',t,re.I) and re.search(r'without|not (?:provid|enter|mention|giv|hav|submit)|do not|नहीं|बिना',t,re.I):
            m=re.search(r'(?:Rs\.?|₹|INR)\s*([\d,]+)(?:\s*/-)?',t,re.I) or re.search(r'([\d,]+)\s*(?:rupees|रुपये|रुपया)',t,re.I)
            if m and len(re.findall(r'(?:Rs\.?|₹|INR)\s*[\d,]+',t,re.I))<=1:add('Application fee','Additional biometric fee (without Aadhaar details)','₹'+m[1])
        if ':' in t:
            k,v=t.split(':',1)
            if len(k.split())<=8 and (date_label(k) or g in ('Application fee','Age limit','Overview','Vacancy details','Exam and result details','Physical standards')):
                pair(g,(fee_scope+' — '+k) if g=='Application fee' and fee_scope else k,v.strip(' -–'));return
        if g=='Vacancy details' and re.fullmatch(r'[\d,]+\+?',t):add(g,'Total seats' if cat=='Admissions' else 'Total posts',t)
        if g=='Eligibility':
            if re.search(r'\bdegree\b',t,re.I):
                key=section_heading if section_type(section_heading)!='Eligibility' else 'Qualification mentioned'
                q='Engineering degree' if re.search(r'engineering',t,re.I) else 'University degree'
                if re.search(r'physics',t,re.I):q+='; Physics condition applies'
                if re.search(r'mathematics',t,re.I):q+='; Mathematics condition applies'
                add(g,key,q)
            # Extract quantitative conditions without republishing editorial paragraphs.
            for m in re.finditer(r'\b(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:marks)?',t,re.I):
                if re.search(r'relaxation',t,re.I):add(g,'Marks relaxation mentioned',m[1]+'%')
                elif re.search(r'marks|qualif',t,re.I):add(g,'Qualifying marks mentioned',m[1]+'%')
            if re.search(r'appearing (?:candidates|students)|candidates.*appearing|final year|final semester',t,re.I):
                if re.search(r'can also apply|can apply|eligible to apply|may apply',t,re.I) and not re.search(r'not eligible|cannot apply|can not apply',t,re.I):add(g,'Final-year / appearing candidates','May apply subject to stated conditions')
            if re.search(r'higher secondary|\+2\b',t,re.I):add(g,'Qualification mentioned','12th')
            if re.search(r'equivalent',t,re.I):add(g,'Equivalent qualification','Accepted subject to official conditions')
            for rx,q in [(r'\b(?:graduation|graduate|bachelor)\b','Graduate'),(r'\b(?:postgraduate|post graduation|master)\b','Postgraduate'),(r'\b(?:12th|intermediate|10\+2)\b','12th'),(r'\b(?:10th|matriculation)\b','10th'),(r'\bITI\b','ITI'),(r'\bdiploma\b','Diploma'),(r'\bB\.?Ed\b','B.Ed'),(r'\bD\.?El\.?Ed\b','D.El.Ed')]:
                if re.search(rx,t,re.I):add(g,'Qualification mentioned',q)
            if re.search(r'recogni[sz]ed (?:university|institution|board)',t,re.I):add(g,'Institution','Recognized institution')
        if g=='Exam pattern':
            for rx,label,unit in [(r'(\d+)\s*(?:hours?|hrs?)\b','Duration',' hours'),(r'(\d+)\s*minutes?\b','Duration',' minutes'),(r'(\d+)\s*(?:questions?)\b','Questions',''),(r'(\d+)\s*marks\b','Marks mentioned','')]:
                for m in re.finditer(rx,t,re.I):add(g,label,m[1]+unit)
            if re.search(r'objective|multiple.choice',t,re.I):add(g,'Question type','Objective / multiple choice')
            if re.search(r'computer.based',t,re.I):add(g,'Exam mode','Computer-based test')
            if re.search(r'negative mark',t,re.I):
                m=re.search(r'\b(\d+/\d+|0\.\d+)\b',t)
                if m:add(g,'Negative marking mentioned',m[1])
        if g=='Pay and salary':
            for m in re.finditer(r'(?:pay\s+level|level)\s*[-:]?\s*\d+[A-Z]?',t,re.I):add(g,'Pay level',m[0])
            for m in re.finditer(r'(?:Rs\.?|₹|INR)\s*[\d,]+(?:\s*[-–]\s*[\d,]+)?',t,re.I):add(g,'Pay amount',m[0])
        if g=='Selection process':
            for rx,k in [(r'preliminary','Preliminary examination'),(r'\bmain(?:s)?\b','Main examination'),(r'interview','Interview'),(r'document verification','Document verification'),(r'physical test','Physical test'),(r'written (?:test|exam)','Written exam'),(r'skill test','Skill test'),(r'medical examination','Medical examination')]:
                if re.search(rx,t,re.I):add(g,'Stage mentioned',k)
        if g=='Required documents':
            for rx,label in [(r'photograph|passport.size photo','Photograph'),(r'signature','Signature'),(r'matriculation|10th','Class 10 certificate / marksheet'),(r'intermediate|12th','Class 12 certificate / marksheet'),(r'caste certificate','Caste certificate'),(r'non.creamy layer','Non-creamy layer certificate'),(r'\bEWS\b','EWS certificate'),(r'PWD|disability certificate','Disability certificate'),(r'residential|domicile','Residence certificate'),(r'aadhaar','Aadhaar'),(r'graduation','Graduation documents')]:
                if re.search(rx,t,re.I):
                    sizes=re.findall(r'\d+\s*(?:kb|mb)\b',t,re.I)
                    add(g,label,' / '.join(sizes) if sizes and label in ('Photograph','Signature') else 'As applicable')
        if g=='Application fee' and re.search(r'debit card|credit card|internet banking|upi',t,re.I):
            for x in ('Debit card','Credit card','Internet banking','UPI'):
                if x.casefold() in t.casefold():add(g,'Payment method',x)
    def visit(n):
        nonlocal start,section,section_heading,blocked,official,notice,action,updated,advt
        if skip_node(n):return
        tag=n.tag
        if tag=='h1':start=True;return
        if not start:
            for x in n.children:
                if isinstance(x,Node):visit(x)
            return
        if tag in ('h2','h3','h4','h5','h6'):
            h=n.text();g=section_type(h)
            if not g:
                if section=='Eligibility' and tag in ('h3','h4','h5','h6') and not blocked and not re.search(r'top |related|similar|latest updates|other jobs|popular|follow us|faq|disclaimer|copyright|more jobs',h,re.I):
                    section_heading=h;return
                section=''
                if re.search(r'top (?:sarkari |government )?jobs|related|similar|latest updates|other jobs|popular|follow us|faq|disclaimer|copyright|more jobs',h,re.I):blocked=True
                return
            if blocked and not relevant_heading(h,title):section='';return
            # A named heading for a different recruitment must never be used.
            if len(words(h))>=2 and not relevant_heading(h,title) and not re.fullmatch(r'(?:category wise |post wise )?(?:important dates|application fee|age limit|vacancy details|eligibility|selection process|exam pattern|required documents|official links|important links|total posts?|salary and pay scale)',h,re.I):section='';blocked=True;return
            section=g;section_heading=h;blocked=False;return
        if tag=='table':
            if not section or blocked:return
            table_rows=rows_of(n); vals=[];header=[]
            for cells in table_rows:
                texts=[x.text() for x in cells]; anchors=[(a.attrs.get('href',''),a.text()) for cell in cells for a in walk(cell) if a.tag=='a']
                if section=='Important links':
                    if not texts or not safe_fact(texts[0]):continue
                    label=texts[0];low=label.casefold()
                    for href,_ in anchors:
                        u=authority_url(href,target)
                        if not u:continue
                        if 'official website' in low:official=official or u
                        elif re.search(r'notification|advertisement|notice|prospectus|information bulletin',low):notice=notice or u
                        elif re.search(r'apply|registration|login|download|result|admit card|answer key|syllabus|counselling|\botr\b',low):
                            if cat in APPLICATION_CATS:
                                if re.search(r'apply|registration|login|counselling|\botr\b',low) and not re.search(r'admit card|result|syllabus|answer key|correction',low):action=action or u
                            elif re.search({'Results':r'result|merit list|scorecard|cut.?off','Admit Cards':r'admit card|call letter|hall ticket|exam city','Answer Keys':r'answer key|response sheet','Syllabus':r'syllabus|exam pattern'}.get(cat,r'(?!)'),low):action=action or u
                        else:continue
                        if [label,u] not in links:links.append([label,u])
                    continue
                if section in ('Eligibility','Overview','Vacancy details','Age limit','Application and exam instructions','Required documents','Application process'):eligibility_lines.append(' '.join(texts)[:4000])
                if anchors or len(texts)<2:continue
                if section=='Age limit' and len(texts)==2 and safe_fact(texts[0]) and not safe_fact(texts[1]) and not BAD.search(texts[1]):
                    # Long course-specific eligibility must not be converted into unconditional permission.
                    val=texts[1]; rng=re.search(r'\b(\d{1,2})\s*(?:to|[-–])\s*(\d{1,2})\s*years?',val,re.I)
                    dates_found=re.findall(r'\b\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9},?\s+20\d{2}\b',val,re.I)
                    bits=[]
                    if rng:bits.append(rng[1]+'–'+rng[2]+' years')
                    if len(dates_found)==2:bits.append('Birth-date bounds: '+' to '.join(dates_found))
                    if bits:add(section,texts[0],'; '.join(bits)+'; see notice for conditions')
                    continue
                if section=='Eligibility' and header and len(texts)==len(header) and not all(safe_fact(x) or not x for x in texts):
                    for label,raw in zip(header,texts):
                        if not safe_fact(label) or not raw:continue
                        courses=[]
                        for pattern,name in [(r'स्नातक|\bgraduate|bachelor','Graduation'),(r'परास्नातक|postgraduate','Postgraduation'),(r'इण्टरमीडिएट|इंटरमीडिएट|intermediate|12th','Class 12'),(r'डी[०.\s]*एल[०.\s]*एड|D\.?El\.?Ed|बी[०.\s]*टी[०.\s]*सी|\bBTC\b','D.El.Ed / BTC'),(r'बी[०.\s]*एड|\bB\.?Ed\b','B.Ed'),(r'बी[०.\s]*एल[०.\s]*एड|B\.?El\.?Ed','B.El.Ed')]:
                            if re.search(pattern,raw,re.I):courses.append(name)
                        if courses:add(section,label,'Qualifications mentioned: '+', '.join(courses)+'; see notice for alternative combinations and conditions.')
                    continue
                if not all(safe_fact(x) or not x for x in texts):continue
                if section in ('Important dates','Application fee','Overview','Exam and result details') and len(texts)==2:
                    if not re.search(r'official download link|official website|helpline',texts[0],re.I):pair(section,*texts)
                    continue
                if not header and (all(x.tag=='th' for x in cells) or any(re.search(r'category|post name|subject|marks|qualification|age limit|duration|total post|vacancy',v,re.I) for v in texts) and not any(re.search(r'\d',v) for v in texts)):
                    header=texts;continue
                if header and len(texts)==len(header):
                    if texts not in vals:vals.append(texts)
                elif len(texts)==2:pair(section,*texts)
            if header and vals:tables.append({'section':section,'headers':header,'rows':vals})
            return
        if (tag in ('li','p','div','span','small','time') and not any(x.tag in ('h1','h2','h3','h4','h5','h6','table','ul','ol','p','li','div') for x in list(walk(n))[1:])):
            t=n.text()
            if not section and not blocked:
                m=re.search(r'(?:Updated\s+On|Last\s+Updated|Post\s+Date|Posted\s+On)\s*:?\s*(.+)',t,re.I)
                if m:updated=parse_day(m[1]) or updated
                m=re.search(r'\b(?:Advt\.?|Advertisement)\s*(?:No\.?\s*)?([\d]+[/\-]20\d{2})',t,re.I)
                if m:advt=m[1]
            if section and not blocked and not any(x.tag=='a' for x in walk(n)):line(section,t)
            # List items nested in a paragraph are not parsed again.
            return
        # A bare number immediately after Total Post is handled without reading parent containers.
        for x in n.children:
            if isinstance(x,Node):visit(x)
            elif section=='Vacancy details' and not blocked and re.fullmatch(r'\s*[\d,]+\+?\s*',x):line(section,clean(x))
    bodies=[n for n in root.walk() if 'job-body' in n.attrs.get('class','').split()]
    mains=[n for n in bodies[0].walk() if 'job-main' in n.attrs.get('class','').split()] if len(bodies)==1 else []
    if len(mains)!=1:raise ParseReject('Expected one job-main content block')
    stamps=[n.text() for n in root.walk() if 'post-date' in n.attrs.get('class','').split()]
    updated=next((parse_day(x) for x in stamps if parse_day(x)), '')
    start=True
    visit(mains[0])
    recovered=article_links(root,title,cat,target)
    # Use only links from the isolated link pass, not fact extraction state.
    links=[]; used_urls=set()
    for kind,label,u in sorted(recovered,key=lambda x: {'action':0,'notice':1,'official':2}.get(x[0],3)):
        if u not in used_urls:links.append([label,u]);used_urls.add(u)
    official=next((u for kind,l,u in recovered if kind=='official'),'')
    notice=next((u for kind,l,u in recovered if kind=='notice'),'')
    candidates=[(l,u) for kind,l,u in recovered if kind=='action']
    candidates.sort(key=lambda x: (0 if re.search(r'apply|application form|download',x[0],re.I) else 1 if re.search(r'registration|counselling',x[0],re.I) else 2))
    action=candidates[0][1] if candidates else ''
    if not action:raise ParseReject('No category action link in matching article link section; recognized '+str(len(recovered))+' official links')
    dates,conflicts=tidy_dates(dates);d=dict(dates);deadline=''
    if conflicts & _CORE or (cat not in APPLICATION_CATS and conflicts):raise ParseReject('Conflicting dates: '+', '.join(sorted(conflicts)))
    if cat in APPLICATION_CATS:
        deadline=d.get('Application last date',''); begins=d.get('Application start date','')
        if not re.fullmatch(r'20\d\d-\d\d-\d\d',deadline) or not re.fullmatch(r'20\d\d-\d\d-\d\d',begins):raise ParseReject('Missing exact start/end date; parsed: '+str(d)[:140])
        if not begins<=india_today()<=deadline:raise ParseReject('Application outside active window: '+begins+' to '+deadline)
    if cat not in APPLICATION_CATS:
        if not updated:raise ParseReject('Missing article update date')
        if not (date.fromisoformat(india_today())-timedelta(days=30)).isoformat()<=updated<=india_today():raise ParseReject('Article update older than 30 days or future dated: '+updated)
        if not action:raise ParseReject('Missing official action link')
        if cat=='Admit Cards' and re.fullmatch(r'20\d\d-\d\d-\d\d',d.get('Exam date','')) and d['Exam date']<india_today():raise ParseReject('Exam date already passed')
    if dates:groups['Important dates']=dates
    if advt:add('Overview','Advertisement number',advt)
    if not groups and not tables:raise ParseReject("No structured facts found")
    if cat=='Latest Jobs' and not (groups.get('Eligibility') or any(t['section']=='Eligibility' for t in tables)):raise ParseReject('No recognized eligibility facts')
    obj={'groups':groups,'tables':tables,'links':[[label,u] for label,u in links],'starts':d.get('Application start date',''),'source_date':updated}
    if cat in APPLICATION_CATS:obj['bihar_eligibility']=bihar_eligibility(state,eligibility_lines)
    obj,_=tidy_obj(obj)
    qual=next((v for k,v in groups.get('Eligibility',[]) if v in ('Graduate','Postgraduate','10th','12th','ITI','Diploma')),'')
    return dict(title=title[:250],category=cat,state=state,qualification=qual,department='',summary='',details='PJ3:'+json.dumps(obj,ensure_ascii=False,separators=(',',':')),deadline=deadline,official_url=official,apply_url=action,notice_url=notice,published=1,demo=0)

def refresh_duplicates(db):
    # Exact canonical title/notice identity; never combine fields from two posts.
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS duplicate_posts_v4(post_id INTEGER PRIMARY KEY,canonical_id INTEGER NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS auto_fact_posts(url TEXT,category TEXT,post_id INTEGER,PRIMARY KEY(url,category))')
        rows=c.execute('SELECT * FROM posts WHERE published=1 AND demo=0 ORDER BY id').fetchall();keep=[];hidden=[]
        for r in rows:
            match=next((p for p in keep if same_event(p,r)),None)
            if match:hidden.append((r['id'],match['id']))
            else:keep.append(r)
        c.execute('DELETE FROM duplicate_posts_v4');c.executemany('INSERT INTO duplicate_posts_v4 VALUES(?,?)',hidden)
    quality_hold(db)
def select_batch(items,last,limit=30,retries=None,now=None):
    now=time.time() if now is None else now; retries=retries or {}
    order=['Latest Jobs','Admissions','Scholarships','Results','Admit Cards','Answer Keys','Syllabus','Government Schemes']
    def balanced(pool,n):
        buckets=defaultdict(list)
        for x in pool:buckets[x[1]].append(x)
        result=[]
        while len(result)<n and any(buckets.values()):
            for cat in order+sorted(set(buckets)-set(order)):
                if buckets[cat] and len(result)<n:result.append(buckets[cat].pop(0))
        return result
    eligible=[x for x in items if retries.get(x[2],(0,0))[1]<=now]
    if limit>=len(items):return balanced(eligible,limit)
    retry=sorted([x for x in eligible if x[2] in retries],key=lambda x:retries[x[2]][1])
    fresh=[x for x in eligible if x[2] not in last and x[2] not in retries]
    old=sorted([x for x in eligible if x[2] in last and x[2] not in retries],key=lambda x:last[x[2]])
    out=balanced(retry,max(1,limit//5))+balanced(fresh,max(1,limit//2))+balanced(old,max(0,limit-max(1,limit//5)-max(1,limit//2)))
    used={x[2] for x in out}
    return out+balanced([x for x in fresh+old+retry if x[2] not in used],max(0,limit-len(out)))

class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not authority_url(newurl,newurl):raise ValueError('non-authority redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def live_link(url):
    if not authority_url(url,url):return False
    try:
        with build_opener(OfficialRedirect()).open(Request(url,headers={'User-Agent':AGENT,'Accept':'text/html,application/pdf,*/*'}),timeout=8) as resp:
            if not 200<=resp.status<300 or not authority_url(resp.geturl(),resp.geturl()):return False
            if 'html' in resp.headers.get('Content-Type','').lower():
                body=resp.read(65536).decode('utf-8','replace')
                title=re.search(r'<title[^>]*>(.*?)</title>',body,re.I|re.S)
                if title and re.search(r'404|not found|access denied|application closed|registration closed|service unavailable',title[1],re.I):return False
            return True
    except Exception:return False

def init_strict(db):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS v12_verified(post_id INTEGER PRIMARY KEY,checked REAL NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS v21_retry(url TEXT PRIMARY KEY,attempts INTEGER NOT NULL,due REAL NOT NULL)')

# V29 priority rechecks
def priority_batch(db,items,last,retries,limit=30,full=False,now=None):
    now=time.time() if now is None else now
    today=date.fromisoformat(india_today())
    cutoff=(today-timedelta(days=7)).isoformat()
    pool=dict(items)
    urgent=[]
    with db() as c:
        rows=c.execute("""SELECT i.url,p.title,p.category,p.deadline,p.created,v.checked
            FROM v11_identity i JOIN posts p ON p.id=i.post_id
            LEFT JOIN v12_verified v ON v.post_id=p.id
            WHERE p.published=1 AND p.demo=0 AND p.id NOT IN (SELECT post_id FROM duplicate_posts_v4)""").fetchall()
    for url,title,cat,deadline,created,verified in rows:
        if not allowed(url) or retries.get(url,(0,0))[1]>now:continue
        if cat in APPLICATION_CATS:
            if not deadline or deadline<cutoff:continue
        elif str(created or '')[:10]<(today-timedelta(days=30)).isoformat():continue
        # Revisit known source articles, including recent expiry, to catch date extensions.
        # Still subject to robots, official-link checks, strict date and duplicate validation.
        if url not in pool:pool[url]=(title,'Latest Jobs' if cat=='Bihar Jobs' else cat,url)
        age=now-float(verified or 0)
        if now-last.get(url,0)<1800:continue
        near=cat in APPLICATION_CATS and deadline<=(today+timedelta(days=3)).isoformat()
        if age>=8*3600 or (near and age>=3600):urgent.append((float(verified or 0),last.get(url,0),url))
    if full:return select_batch(list(pool.values()),last,limit=len(pool),retries=retries,now=now)
    chosen=[pool[x[2]] for x in sorted(urgent)[:min(8,max(1,limit//3))]]
    used={x[2] for x in chosen}
    # Keep new discovery separate from known URLs missing from the current index.
    normal=select_batch([x for x in items.values() if x[2] not in used],last,limit=max(0,limit-len(chosen)),retries=retries,now=now)
    result=[]
    for i in range(max(len(chosen),len(normal))):
        if i<len(chosen):result.append(chosen[i])
        if i<len(normal):result.append(normal[i])
    print(f'V29 RECHECK: {len(chosen)} priority; {len(normal)} normal discovery',flush=True)
    return result[:limit]

# V23 cloud scan observability
def scan(db,full=False):
    if not LOCK.acquire(False):return False
    print('SCAN START: source discovery',flush=True)
    name,url,state=SOURCES[0];msg='';added=changed=0; reasons=defaultdict(int); examples=[];cache={}; diagnostic=[]
    def reject(reason,title=''):
        print('SKIP:', title, '|', reason,flush=True)
        reasons[reason]+=1
        if title and len(examples)<12:examples.append(title[:55]+': '+reason)
    def check(u):
        if u not in cache:cache[u]=live_link(u)
        return cache[u]
    def schedule_retry(target):
        with db() as c:
            r=c.execute('SELECT attempts FROM v21_retry WHERE url=?',(target,)).fetchone()
            n=min(8,(r[0] if r else 0)+1)
            c.execute('INSERT OR REPLACE INTO v21_retry VALUES(?,?,?)',(target,n,time.time()+min(6*3600,900*2**(n-1))))
    def clear_retry(target):
        with db() as c:c.execute('DELETE FROM v21_retry WHERE url=?',(target,))
    try:
        init_strict(db)
        robot=RobotFileParser();robot.set_url(urljoin(url,'/robots.txt'))
        try:robot.parse(fetch(robot.url,300000).splitlines())
        except Exception as ex:
            if getattr(ex,'code',None)!=404:raise ValueError('robots.txt unavailable: '+type(ex).__name__+' '+str(ex)[:180]) from ex
            robot.parse([])
        if not robot.can_fetch(AGENT,url):raise ValueError('Source does not permit scan')
        items={x[2]:x for x in extract(fetch(url),SOURCES[0])}
        if not items:raise ValueError('No article links found or source blocked')
        with db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS v11_checked(url TEXT PRIMARY KEY,checked REAL)')
            c.execute('CREATE TABLE IF NOT EXISTS v11_identity(url TEXT PRIMARY KEY,post_id INTEGER NOT NULL UNIQUE,signature TEXT NOT NULL)')
            last=dict(c.execute('SELECT url,checked FROM v11_checked'))
            retries={r[0]:(r[1],r[2]) for r in c.execute('SELECT url,attempts,due FROM v21_retry')}
        batch=priority_batch(db,items,last,retries,limit=30,full=full)
        print(f'SCAN DISCOVERY: {len(items)} links; {len(batch)} selected',flush=True)
        started=time.monotonic(); checked_count=0; verified_count=0
        for index,(title,cat,target) in enumerate(batch,1):
            if not full and time.monotonic()-started>=150:
                print('SCAN BUDGET: remaining articles deferred to future rotating batches',flush=True);break
            checked_count=index
            print('Checking:',title,flush=True)
            try:
                if not robot.can_fetch(AGENT,target):
                    with db() as c:c.execute('INSERT OR REPLACE INTO v11_checked VALUES(?,?)',(target,time.time()))
                    reject('robots excluded',title);continue
                time.sleep(max(2,robot.crawl_delay(AGENT) or 0, (robot.request_rate(AGENT).seconds / max(1,robot.request_rate(AGENT).requests)) if robot.request_rate(AGENT) else 0))
                try:
                    html=fetch(target)
                    data=facts(html,title,cat,target)
                    if data:audit_facts(data)
                except ParseReject as exc:
                    if len(diagnostic)<5:
                        diagnostic.append((target,title,cat,str(exc),html))
                    with db() as c:
                        c.execute('INSERT OR REPLACE INTO v11_checked VALUES(?,?)',(target,time.time()))
                        if str(exc).startswith(('Application outside active window','Exam date already passed')):
                            c.execute('DELETE FROM v12_verified WHERE post_id IN (SELECT post_id FROM v11_identity WHERE url=?)',(target,))
                    schedule_retry(target);reject(str(exc),title);continue
                if data:
                    if not check(data['apply_url']):
                        with db() as c:
                            c.execute('INSERT OR REPLACE INTO v11_checked VALUES(?,?)',(target,time.time()))
                        schedule_retry(target)
                        reject('Official action link not reachable: '+str(urlsplit(data['apply_url']).hostname),title);continue
                    for field in ('notice_url','official_url'):
                        if data[field] and not check(data[field]):data[field]=''
                    obj=json.loads(data['details'][4:]);obj['links']=[[l,u] for l,u in obj['links'] if check(u)];data['details']='PJ3:'+json.dumps(obj,ensure_ascii=False,separators=(',',':'))
                clear_retry(target)
                with db() as c:
                    c.execute('INSERT OR REPLACE INTO v11_checked VALUES(?,?)',(target,time.time()))
                    ref=c.execute('SELECT post_id,signature FROM v11_identity WHERE url=?',(target,)).fetchone()
                    row=c.execute('SELECT * FROM posts WHERE id=?',(ref[0],)).fetchone() if ref else None
                    if not data:
                        if ref:c.execute('DELETE FROM v12_verified WHERE post_id=?',(ref[0],))
                        reject('missing facts, inactive dates or conflicting fields',title);continue
                    sig=lambda p:hashlib.sha256(json.dumps([p[k] for k in data],ensure_ascii=False).encode()).hexdigest()
                    if ref and not row:reject('previously deleted',title);continue
                    if not ref:
                        peers=[p for p in c.execute('SELECT * FROM posts WHERE demo=0') if same_event(p,data)]
                        if peers:
                            if len(peers)!=1:reject('ambiguous duplicate event',title);continue
                            old=peers[0]
                            legacy=c.execute('SELECT url,signature FROM v11_identity WHERE post_id=?',(old['id'],)).fetchone()
                            if not legacy or allowed(legacy[0]) or sig(old)!=legacy[1]:reject('existing post/manual edit/duplicate',title);continue
                            ref=(old['id'],legacy[1]);row=old
                            print('REBIND EXISTING ID:',old['id'],flush=True)
                    if row:
                        if sig(row)!=ref[1] or not same_event(row,data):reject('manual edit or identity change',title);continue
                        if sig(row)!=sig(data):
                            c.execute('UPDATE posts SET '+','.join(k+'=?' for k in data)+',updated=CURRENT_TIMESTAMP WHERE id=?',[*data.values(),row['id']]);changed+=1
                        pid=row['id']
                    else:
                        if any(same_event(p,data) for p in c.execute('SELECT * FROM posts WHERE demo=0')):reject('duplicate event',title);continue
                        pid=c.execute('INSERT INTO posts('+','.join(data)+') VALUES('+','.join('?' for _ in data)+')',list(data.values())).lastrowid;added+=1;print('PUBLISHED:',title,flush=True)
                    c.execute('INSERT OR REPLACE INTO v11_identity VALUES(?,?,?)',(target,pid,sig(data)))
                    c.execute('INSERT OR REPLACE INTO auto_fact_posts VALUES(?,?,?)',(target,data['category'],pid))
                    c.execute('INSERT OR REPLACE INTO v12_verified VALUES(?,?)',(pid,time.time()))
                    verified_count+=1
            except Exception as ex:
                schedule_retry(target);reject('fetch/parser error: '+type(ex).__name__+' '+str(ex)[:80],title)
            finally:
                progress=f'V21: {index}/{len(batch)} checked; {added} published; {changed} updated; {len(items)} discovered. '+(' | Recent: '+'; '.join(examples[-5:]) if examples else '')
                with db() as c:c.execute('INSERT OR REPLACE INTO source_status VALUES(?,?,?)',(name,datetime.now(timezone.utc).isoformat(timespec='seconds'),progress))
        if checked_count and not verified_count:raise ValueError('No articles passed verification in this batch; existing live deployment preserved')
        msg=f'V34: {checked_count}/{len(batch)} checked; {added} published; {changed} updated; {len(items)} discovered. '+ '; '.join(f'{k}: {v}' for k,v in reasons.items())+(' | Examples: '+'; '.join(examples) if examples else '')
    except Exception as ex:msg='Scan skipped: '+type(ex).__name__+' '+str(ex)[:300]
    finally:
        try:
            with db() as c:c.execute('INSERT OR REPLACE INTO source_status VALUES(?,?,?)',(name,datetime.now(timezone.utc).isoformat(timespec='seconds'),msg))
            refresh_duplicates(db)
            if diagnostic and False:
                try:
                    path=Path(__file__).resolve().parent/'IMPORT-FAILURES.zip'
                    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
                        report=[]
                        for i,(u,t,c,reason,h) in enumerate(diagnostic,1):
                            z.writestr(f'page-{i}.html',h)
                            tree=Tree(h).root
                            raw=[(n.text()[:160],n.attrs.get('href','')) for n in tree.walk() if n.tag=='a']
                            report.append({'file':f'page-{i}.html','url':u,'title':t,'category':c,'reason':reason,'anchors':raw,'recognized':article_links(tree,t,c,u)})
                        z.writestr('report.json',json.dumps(report,ensure_ascii=False,indent=2))
                    print('Public HTML diagnostic:',path,flush=True)
                except Exception as ex:print('Diagnostic error:',ex,flush=True)
        finally:LOCK.release()
    print('SCAN REPORT:',msg,flush=True)
    return not msg.startswith('Scan skipped:')

def worker(db):
    time.sleep(3)
    while True:
        with db() as c:r=c.execute("SELECT value FROM settings WHERE key='auto_scan'").fetchone()
        if r and r[0]=='1':scan(db)
        time.sleep(900)


def diagnose_import():
    robot=RobotFileParser();robot.set_url(urljoin(SOURCES[0][1],'/robots.txt'))
    try:robot.parse(fetch(robot.url,300000).splitlines())
    except Exception as exc:
        if getattr(exc,'code',None)==404:robot.parse([])
        else:print('ROBOTS ERROR:',type(exc).__name__,str(exc));return
    if not robot.can_fetch(AGENT,SOURCES[0][1]):print('ROBOTS DISALLOWED');return
    items=extract(fetch(SOURCES[0][1]),SOURCES[0]);print('SARKARIRESULT DISCOVERED:',len(items),flush=True)
    for title,cat,target in items[:3]:
        if not robot.can_fetch(AGENT,target):continue
        time.sleep(max(2,robot.crawl_delay(AGENT) or 0,(robot.request_rate(AGENT).seconds/max(1,robot.request_rate(AGENT).requests)) if robot.request_rate(AGENT) else 0))
        try:
            d=facts(fetch(target),title,cat,target);audit_facts(d);print('PARSE PASS:',d['title'],'LINK REACHABLE:',live_link(d['apply_url']),flush=True)
        except Exception as exc:print('PARSE FAIL:',title,type(exc).__name__,str(exc),flush=True)


# V35 official source binding: retired private portal scanner is never called.
from official_sources import SOURCES, scan
def diagnose_import():
    print("V35: run v35_preview.py to diagnose official sources only")
