import threading, sources
import os, sqlite3, secrets, hashlib, hmac, time, re, argparse, getpass, json
from pathlib import Path
from datetime import datetime, date
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, urlencode
from html import escape
from http.cookies import SimpleCookie
ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('PORTAL_DB',str(ROOT/'portal.db')))
CATS=['Results','Admit Cards','Latest Jobs','Bihar Jobs','Admissions','Scholarships','Answer Keys','Syllabus','Government Schemes']
QUALS=['10th','12th','ITI','Diploma','Graduate','Postgraduate','Other']
SECURE=os.environ.get('PORTAL_HTTPS')=='1'

def e(x): return escape(str(x or ''),quote=True)
AGGREGATOR=re.compile(r'(?:https?://)?(?:www\.)?(?:fast[ -]*job[ -]*searchers|result[ -]*bharat|sarkari[ -]*result)(?:\.com(?:/[^\s<>]*)?)?',re.I)
EXTERNAL_TEXT_URL=re.compile(r'(?:https?://|www\.)[^\s<>]+',re.I)
def clean_public(value):
    return EXTERNAL_TEXT_URL.sub('',AGGREGATOR.sub('',str(value or ''))).strip(' -–—:')
def public_link(value):
    return sources.authority_url(value or '',value or '') if value and not AGGREGATOR.search(value) else ''
def public_record(row):
    p=dict(row)
    for k in ('title','department','summary','qualification','state'):
        p[k]=clean_public(p.get(k))
    p['title']=sources.display_title(p['title'])
    for k in ('notice_url','apply_url','official_url'):p[k]=public_link(p.get(k)) or ''
    if not (p.get('details') or '').startswith('PJ3:'):p['details']=clean_public(p.get('details'))
    return p
def public_origin():
    u=os.environ.get('PORTAL_PUBLIC_URL','').rstrip('/')
    v=urlsplit(u)
    return u if v.scheme=='https' and v.hostname and not v.path and not v.query and not v.fragment and not v.username and not v.password else ''
def today():
    try: return datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
    except Exception: return date.today().isoformat()
def db():
    c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row; return c

def init():
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY,title TEXT NOT NULL,category TEXT NOT NULL,state TEXT,qualification TEXT,department TEXT,summary TEXT,details TEXT,deadline TEXT,official_url TEXT,apply_url TEXT,notice_url TEXT,published INTEGER DEFAULT 0,demo INTEGER DEFAULT 0,created TEXT DEFAULT CURRENT_TIMESTAMP,updated TEXT DEFAULT CURRENT_TIMESTAMP); CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,csrf TEXT,expires INTEGER); CREATE INDEX IF NOT EXISTS idx_posts ON posts(published,category,deadline); CREATE TABLE IF NOT EXISTS imported(source TEXT,title TEXT,url TEXT,PRIMARY KEY(source,title,url)); CREATE TABLE IF NOT EXISTS source_status(name TEXT PRIMARY KEY,checked TEXT,message TEXT); INSERT OR IGNORE INTO settings VALUES('auto_scan','1');''')

    with db() as c: c.execute("CREATE TABLE IF NOT EXISTS contact_messages(id INTEGER PRIMARY KEY,name TEXT NOT NULL,email TEXT NOT NULL,subject TEXT NOT NULL,message TEXT NOT NULL,ip TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP,delivery TEXT DEFAULT 'saved')")
    sources.refresh_duplicates(db)
    sources.init_strict(db)

PUBLIC_SQL="""published=1 AND demo=0 AND (id NOT IN (SELECT post_id FROM auto_fact_posts) OR id IN (SELECT post_id FROM v12_verified WHERE checked>=CAST(strftime('%s','now') AS INTEGER)-86400)) AND id NOT IN (SELECT post_id FROM duplicate_posts_v4) AND id NOT IN (SELECT post_id FROM quality_hold_v10) AND CASE WHEN category IN ('Latest Jobs','Bihar Jobs','Admissions','Scholarships','Government Schemes') THEN COALESCE(deadline,'')<>'' AND date(deadline)>=? ELSE date(created)>=date('now','+5 hours','+30 minutes','-90 days') END"""

def password_hash(p,salt=None):
    salt=salt or secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600000).hex()
def set_password(p):
    if len(p)<12: raise ValueError('Use at least 12 characters.')
    with db() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',('password',password_hash(p))); c.execute('DELETE FROM sessions')
def check_password(p):
    with db() as c: r=c.execute("SELECT value FROM settings WHERE key='password'").fetchone()
    return bool(r and hmac.compare_digest(r[0],password_hash(p,r[0].split(':')[0])))
def safe_url(s):
    s=s.strip(); u=urlsplit(s)
    if s and (u.scheme not in ('https','http') or not u.hostname or u.username or u.password): raise ValueError('Use a valid http/https link.')
    return s

def status(p):
    return 'Closed' if p['deadline'] and p['deadline']<today() else ('Open' if p['deadline'] else 'Update')
def pill(p): return '<span class="pill '+status(p).lower()+'">'+status(p)+'</span>'
def link(label,url,cls=''):
    return f'<a class="{e(cls)}" href="{e(url)}">{e(label)}</a>'
def base(title,body,admin=False,desc='Jobs, results, admissions and student updates in Bihar and India.'):
    nav=''.join(link(x,'/?'+urlencode({'category':x})) for x in CATS)
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="{e(desc)}"><title>{e(title)} | Prabhat Job Junction</title><link rel="stylesheet" href="/static/style.css?v=11"><link rel="stylesheet" href="/static/bihar-v16.css"><link rel="stylesheet" href="/static/v21.css"><script src="/static/app.js" defer></script></head><body><header class="mast"><div class="wrap mast-inner"><a class="brand" href="/"><span class="brand-mark" aria-hidden="true">PJ</span><strong>PRABHAT <em>JOB JUNCTION</em></strong></a><a class="admin-link" href="/admin">Admin</a></div></header><nav><div class="wrap nav"><a href="/">Home</a>{nav}<a href="/official-portals">Official Portals</a></div></nav><main class="wrap">{body}</main><footer><div class="wrap footer"><strong>PRABHAT JOB JUNCTION</strong><div class="footer-links" aria-label="Footer links"><a href="/about">About Us</a><a href="/contact">Contact Us</a></div><small>© {today()[:4]} PRABHAT JOB JUNCTION. All rights reserved.</small><small>Powered by PRABHAT CO</small></div></footer></body></html>'''
def official_directory():
    sections=[]
    for title,rows in sources.DIRECTORY.items():
        items=''.join(f'<a class="directory-link" href="{e(u)}" target="_blank" rel="noopener noreferrer"><strong>{e(n)}</strong><small>{e(urlsplit(u).hostname)}</small><span>↗</span></a>' for n,u in rows)
        sections.append(f'<section class="official-directory"><h2>{e(title)}</h2><div class="directory-grid">{items}</div></section>')
    return base('Official Portals','<article class="article"><h1>Official portals</h1><p>Recruitment, entrance tests, admissions and education services. Open the authority website to find the relevant application.</p>'+''.join(sections)+'</article>')

def options(values,selected='',all_label=None):
    return (f'<option value="">{e(all_label)}</option>' if all_label else '')+''.join(f'<option value="{e(v)}"'+(' selected' if v==selected else '')+f'>{e(v)}</option>' for v in values)
def bihar_highlight(p,compact=False):
    if p.get('category') not in sources.APPLICATION_CATS or p.get('state') not in sources.STATE_NAMES:return ''
    try:
        obj=json.loads(p.get('details','')[4:]) if p.get('details','').startswith('PJ3:') else {}
        st=obj.get('bihar_eligibility','check')
    except (ValueError,TypeError,AttributeError):st='check'
    if st in ('listed','general'):
        heading='Bihar candidates can apply' if st=='listed' else 'Bihar candidates can apply — General/UR'
        note='As stated in the available eligibility information. Confirm domicile, age, qualifications and reservation rules in the official notice before applying.'
        if st=='general':note='Listed as General/UR. Check applicable fees, age limits and all official eligibility conditions.'
        kind='yes'
    else:
        heading='Bihar eligibility: check official notice'
        note='Eligibility for Bihar residents is not established by the available information. Check domicile and reservation conditions before applying.'
        kind='check'
    if compact:return f'<span class="bihar-mini bihar-{kind}">{e(heading)}</span>'
    return f'<section class="bihar-alert bihar-{kind}"><strong>{e(heading)}</strong><p>{e(note)}</p></section>'

def card(p):
    p=public_record(p)
    return f'<a class="post" href="/post/{p["id"]}"><div class="post-top"><span class="tag">{e(p["category"])}</span>{pill(p)}</div><h3>{e(p["title"])}</h3>{bihar_highlight(p,True)}<p>{e(p["summary"] or p["department"] or "View details")}</p><div class="post-bottom"><span>{e(p["state"] or "India")}{" · "+e(p["qualification"]) if p["qualification"] else ""}</span><span>{"Last date: "+e(p["deadline"]) if p["deadline"] else "View details"} ↗</span></div></a>'
def display_date(value):
    try: return date.fromisoformat(value).strftime('%d %b %Y')
    except (ValueError,TypeError): return value or ''

def front_columns(posts,counts=None):
    counts=counts or {}
    icons=['R','A','J','B','E','K','S','₹','G']
    now=date.fromisoformat(today())
    def column(title,cats,num):
        items=[p for p in posts if p['state']=='Bihar' and p['category'] in ('Latest Jobs','Bihar Jobs')][:10] if title=='Bihar Jobs' else [p for p in posts if p['category'] in cats][:10]
        entries=[]
        for p in items:
            stamp=(p.get('created') or '')[:10]
            try:
                source_stamp=json.loads(p['details'][4:]).get('source_date','') if p['details'].startswith('PJ3:') else ''
            except (ValueError,TypeError,AttributeError):source_stamp=''
            fresh=(now-sources.timedelta(days=2)).isoformat() <= (source_stamp or stamp) <= now.isoformat()
            meta=('Last date: '+display_date(p['deadline'])) if p['deadline'] else ('Added: '+display_date(stamp) if stamp else 'View update')
            entries.append(f'<li><a href="/post/{p["id"]}"><span class="entry-title">{e(p["title"])} {"<span class=new-label>NEW</span>" if fresh else ""}</span><span class="entry-arrow" aria-hidden="true">›</span><small>{e(meta)}</small>{bihar_highlight(p,True)}</a></li>')
        total=sum(p['state']=='Bihar' and p['category'] in ('Latest Jobs','Bihar Jobs') for p in posts) if title=='Bihar Jobs' else sum(counts.get(c,sum(p['category']==c for p in posts)) for c in cats)
        return f'<section class="listing lane-{num}"><h2><span class="lane-icon" aria-hidden="true">{icons[num]}</span><span class="lane-title">{e(title)}</span><small>{total}</small></h2><ul>{"".join(entries) or "<li class=lane-empty>No current updates.</li>"}</ul><a class="more" href="/?{urlencode({"category":cats[0]})}">All {e(title.lower())} <span>→</span></a></section>'
    lanes=[('Results',['Results']),('Admit Card',['Admit Cards']),('Latest Jobs',['Latest Jobs','Bihar Jobs']),('Bihar Jobs',['Bihar Jobs']),('Admissions',['Admissions']),('Answer Keys',['Answer Keys']),('Syllabus',['Syllabus']),('Scholarships',['Scholarships']),('Government Schemes',['Government Schemes'])]
    due=[]
    for p in posts:
        if p['category'] not in sources.APPLICATION_CATS or not p['deadline']:continue
        try: days=(date.fromisoformat(p['deadline'])-now).days
        except ValueError:continue
        if 0<=days<=7:due.append((days,p))
    due.sort(key=lambda x:x[0])
    soon=''.join(f'<a href="/post/{p["id"]}"><small>{"LAST DAY TODAY" if days==0 else str(days)+" DAYS LEFT"} · {e(display_date(p["deadline"]))}</small><strong>{e(p["title"])}</strong><span>View details →</span></a>' for days,p in due[:3])
    urgency=('<section class="urgent"><div class="urgent-head"><h2>Closing soon</h2><small>Applications closing within 7 days</small></div><div class="urgent-items">'+soon+'</div></section>') if soon else ''
    main=''.join(column(t,c,i) for i,(t,c) in enumerate(lanes[:3]))
    rest=''.join(column(t,c,i+3) for i,(t,c) in enumerate(lanes[3:]))
    return urgency+'<div class="directory-heading"><h2>Latest updates</h2><span>Results · Admit cards · Jobs</span></div><div class="columns primary-columns">'+main+'</div><div class="directory-heading"><h2>More updates</h2><span>Explore by category</span></div><div class="columns secondary-columns">'+rest+'</div>'
def home(q):
    search=q.get('q',[''])[0][:200]; cat=q.get('category',[''])[0]; qual=q.get('qualification',[''])[0]; state=q.get('state',[''])[0]; st=q.get('status',[''])[0]
    clauses=[PUBLIC_SQL]; args=[today()]
    for key,val in [('category',cat),('qualification',qual),('state',state)]:
        if key=='category' and val=='Bihar Jobs': clauses.append("category IN ('Latest Jobs','Bihar Jobs') AND state='Bihar'")
        elif key=='category' and val=='Latest Jobs': clauses.append("category IN ('Latest Jobs','Bihar Jobs')")
        elif val: clauses.append(key+'=?'); args.append(val)
    if search:
        clauses.append('(title LIKE ? OR summary LIKE ? OR department LIKE ?)'); args.extend(['%'+search+'%']*3)
    if st=='open': clauses.append("deadline<>'' AND deadline>=?"); args.append(today())
    if st=='closed': clauses.append('1=0')
    with db() as c:
        posts=c.execute('SELECT * FROM posts WHERE '+' AND '.join(clauses)+' ORDER BY updated DESC,id DESC LIMIT 500',args).fetchall()
        posts=[public_record(p) for p in posts]
        counts=dict(c.execute('SELECT category,count(*) FROM posts WHERE '+PUBLIC_SQL+' GROUP BY category',(today(),)).fetchall())
        states=[r[0] for r in c.execute("SELECT DISTINCT state FROM posts WHERE "+PUBLIC_SQL+" AND state<>'' ORDER BY state",(today(),))]
    filters=f'''<form class="filters" action="/" method="get"><input aria-label="Search" name="q" placeholder="Search jobs, results, exams…" value="{e(search)}"><select aria-label="Category" name="category">{options(CATS,cat,'All categories')}</select><select aria-label="Qualification" name="qualification">{options(QUALS,qual,'All qualifications')}</select><select aria-label="State" name="state">{options(states,state,'All states')}</select><select aria-label="Status" name="status"><option value="">Any status</option><option value="open" {'selected' if st=='open' else ''}>Open</option></select><button>Search</button></form>'''
    filtered=any([search,cat,qual,state,st])
    content=f'<section class="searchbar"><div class="search-heading"><h1>{e(cat or "Find jobs & exam updates")}</h1><span>{sum(counts.values()) if not filtered else len(posts)} updates</span></div>{filters}</section>'
    if not filtered:
        content+=front_columns(posts,counts)
    else:
        content+='<div class="section-head"><a href="/">← Clear filters</a></div><div class="posts">'+(''.join(card(p) for p in posts) or '<div class="empty">No matching posts.</div>')+'</div>'
    return base('Home',content)

def pretty_value(v):
    return re.sub(r'\b20\d{2}-\d{2}-\d{2}\b',lambda m:display_date(m[0]),v)

def rich_details(raw):
    if not raw.startswith('PJ3:'):return '<div class="prose">'+(e(raw) or 'Details will be updated.')+'</div>'
    try:
        obj=json.loads(raw[4:]); obj,_=sources.presentation_obj(obj); groups=obj['groups']; tables=obj['tables']; links=obj['links']
        if not isinstance(groups,dict) or not isinstance(tables,list) or not isinstance(links,list):raise ValueError()
        order=['Overview','Important dates','Application fee','Age limit','Vacancy details','Eligibility','Pay and salary','Selection process','Physical standards','Exam pattern','Required documents','Application process','Exam and result details','Application and exam instructions']
        panels=[]
        for label in order:
            rows=groups.get(label,[]); ts=[t for t in tables if t.get('section')==label]
            if not rows and not ts:continue
            content='<dl class="kv">'+''.join(f'<div><dt>{e(clean_public(k))}</dt><dd>{e(pretty_value(clean_public(v)))}</dd></div>' for k,v in rows)+'</dl>' if rows else ''
            for t in ts:
                content+='<div class="detail-scroll"><table class="detail-table"><thead><tr>'+''.join('<th>'+e(clean_public(x))+'</th>' for x in t['headers'])+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(clean_public(x))+'</td>' for x in r)+'</tr>' for r in t['rows'])+'</tbody></table></div>'
            panels.append(f'<section class="detail-section" id="section-{len(panels)}"><h2>{e(label)}</h2>{content}</section>')
        toc=''.join(f'<a href="#section-{i}">{e(re.search(r"<h2>(.*?)</h2>",v).group(1))}</a>' for i,v in enumerate(panels))
        return '<div class="section-nav">'+toc+'<a href="#official-links">Official links</a></div><div class="rich-grid">'+''.join(panels)+'</div>' 
    except (ValueError,TypeError,KeyError,AttributeError):return '<p>Structured details could not be displayed. Check the official notice.</p>'

def detail(p):
    p=public_record(p)
    cat=p['category']; job=cat in ('Latest Jobs','Bihar Jobs'); application=cat in sources.APPLICATION_CATS
    action={'Results':'Check result','Admit Cards':'Download admit card','Answer Keys':'View answer key','Syllabus':'View syllabus','Admissions':'Apply online','Scholarships':'Apply online','Government Schemes':'Open application'}.get(cat,'Apply online')
    text=f'{p["title"]}\n'+(f'Last date: {p["deadline"]}\n' if p['deadline'] else '')+'PRABHAT JOB JUNCTION'
    resources=[(action,p['apply_url']),('Download official notification',p['notice_url']),('Official website',p['official_url'])]
    try:
        resources+=json.loads(p['details'][4:]).get('links',[]) if p['details'].startswith('PJ3:') else []
    except (ValueError,TypeError,AttributeError):pass
    seen_urls=set(); parts=[]
    for label,u in resources:
        u=public_link(u)
        if not u or u.rstrip('/') in seen_urls:continue
        seen_urls.add(u.rstrip('/'));parts.append(f'<a class="linkrow" target="_blank" rel="noopener noreferrer" href="{e(u)}"><strong>{e(clean_public(label))}</strong><span>Open ↗</span></a>')
    urls=''.join(parts) or '<p class="muted">Official links not provided.</p>' 
    rows=[]
    for label,k in [('Department','department'),('State','state'),('Qualification','qualification'),('Last date','deadline')]:
        if p[k]:rows.append((label,display_date(p[k]) if k=='deadline' else p[k]))
    try:
        obj=json.loads((p['details'] or '')[4:]) if (p['details'] or '').startswith('PJ3:') else {}
        groups=obj.get('groups',{})
        for k,v in groups.get('Vacancy details',[]):
            if k.lower()=='total posts':rows.insert(0,('Total vacancies',clean_public(v)));break
        if application and p['deadline']:
            days=(date.fromisoformat(p['deadline'])-date.fromisoformat(today())).days
            rows.append(('Time remaining','Last day today' if days==0 else str(days)+' days left' if days>0 else 'Closed'))
    except (ValueError,TypeError,AttributeError):pass
    facts=''.join(f'<div><small>{e(label)}</small><strong>{e(value)}</strong></div>' for label,value in rows)
    primary=f'<a class="button primary-action" target="_blank" rel="noopener noreferrer" href="{e(p["apply_url"])}">{e(action)} ↗</a>' if public_link(p['apply_url']) else '<a class="button primary-action" href="#official-links">Official links ↓</a>'
    intro=p['summary'] if p['summary'] not in ('Recruitment information and application details.','Exam and education information, dates and official resources.') else ''
    return base(p['title'],f'''<p class="crumb"><a href="/">Home</a> <span>›</span> <a href="/?{urlencode({'category':cat})}">{e(cat)}</a></p><article class="article detail-article"><header class="article-header"><div class="post-top"><span class="tag">{e(cat)}</span>{pill(p)}</div><h1>{e(p['title'])}</h1><div class="article-meta">Updated {e(display_date((p.get('updated') or '')[:10]))}</div>{f'<p class="lead">{e(intro)}</p>' if intro else ''}<div class="article-actions">{primary}<a class="button secondary" href="#official-links">All official links ↓</a></div></header>{f'<div class="facts">{facts}</div>' if facts else ''}{bihar_highlight(p)}{rich_details(p['details'] or "")}<section class="detail-section official-panel" id="official-links"><h2>Important official links</h2><div class="official-body">{urls}</div></section><p class="official-reminder">Refer to the official notification for complete eligibility and conditions.</p><div class="actions"><button class="secondary" data-copy="{e(text)}">Copy post</button><button class="secondary" data-poster="{e(text)}">Download poster</button></div></article>''',desc=p['summary'] or p['title'])

def source_panel(session):
    with db() as c:
        rows={r['name']:r for r in c.execute('SELECT * FROM source_status')}; auto=c.execute("SELECT value FROM settings WHERE key='auto_scan'").fetchone()[0]=='1'
    cards=''.join(f'<div class="source"><strong>{'Update feed '+str(i+1) if AGGREGATOR.search(name) else e(name)}</strong><small>{e(clean_public(rows[name]["message"]) if name in rows else "Not scanned yet")}</small><small>{e(rows[name]["checked"] if name in rows else "")}</small></div>' for i,(name,url,state) in enumerate(sources.SOURCES))
    csrf=e(session['csrf']); running='Scanning — refresh in a minute' if sources.LOCK.locked() else 'Ready'
    return f'<section class="source-panel"><div class="section-head"><h2>Automatic update center</h2><span>{running}</span></div><p>Auto-publishes structured information pages and refreshes unchanged auto-managed posts when required facts and authority links are available. V21 scanner: prioritizes new links, rotates previously checked links and retries unavailable official portals with backoff. Required date, fee and vacancy consistency checks run before publishing.</p><div class="source-grid">{cards}</div><div class="actions"><form method="post" action="/admin/scan"><input type="hidden" name="csrf" value="{csrf}"><button>Scan now</button></form><form method="post" action="/admin/auto"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="enabled" value="{0 if auto else 1}"><button class="secondary">Automatic scan: {"ON — turn off" if auto else "OFF — turn on"}</button></form><a class="button secondary" href="/admin">Refresh status</a></div><p class="muted">Checks every 15 minutes after each scan completes, while the server is running. Source blocking and page changes can prevent imports.</p></section>'
def admin_page(session,err=''):
    with db() as c:
        posts=c.execute('SELECT * FROM posts ORDER BY updated DESC,id DESC').fetchall(); hidden={r[0] for r in c.execute('SELECT post_id FROM duplicate_posts_v4')}; visible={r[0] for r in c.execute('SELECT id FROM posts WHERE '+PUBLIC_SQL,(today(),))}; held={r[0] for r in c.execute('SELECT post_id FROM quality_hold_v10')}
    rows=''.join(f'<tr><td><strong>{e(p["title"])}</strong>{" <small>(sample)</small>" if p["demo"] else ""}<br><small>{e(p["category"])}</small></td><td>{"Date conflict — review" if p["id"] in held else "Duplicate hidden" if p["id"] in hidden else "Archived / hidden" if p["published"] and p["id"] not in visible else "Published" if p["published"] else "Draft"}</td><td>{e(p["deadline"] or "—")}</td><td><a href="/admin/edit/{p["id"]}">Edit</a> <form class="inline" method="post" action="/admin/delete/{p["id"]}" data-confirm="Delete this post?"><input type="hidden" name="csrf" value="{e(session["csrf"])}"><button class="danger small">Delete</button></form></td></tr>' for p in posts)
    return base('Admin',f'''<div class="section-head"><h1>Admin dashboard</h1><a class="button secondary" href="/admin/inbox">Contact Inbox</a><form action="/logout" method="post"><input type="hidden" name="csrf" value="{e(session['csrf'])}"><button class="secondary">Log out</button></form></div><div class="facts adminfacts"><div><small>Total posts</small><strong>{len(posts)}</strong></div><div><small>Published</small><strong>{len(visible)}</strong></div><div><small>Drafts</small><strong>{sum(not p['published'] for p in posts)}</strong></div></div>{source_panel(session)}<div class="section-head"><h2>Manage posts</h2><a class="button" href="/admin/new">+ New post</a></div><p class="muted">Verify official sources before publishing. Drafts, demo posts, closed applications, old updates and detected duplicates are hidden publicly. Updates without an active application deadline expire 90 days after import or creation. Records remain here for review.</p><div class="scroll"><table><thead><tr><th>Post</th><th>Visibility</th><th>Deadline</th><th>Actions</th></tr></thead><tbody>{rows}</tbody></table></div>''',True)
FIELDS=['title','category','state','qualification','department','summary','details','deadline','official_url','apply_url','notice_url']
def editor(session,p=None,err=''):
    p=dict(p or {}); pid=p.get('id'); form=''
    for k in FIELDS:
        v=p.get(k,'') or ''; label=k.replace('_',' ').title(); req=' required' if k in ['title','category'] else ''
        if k=='category': control=f'<select name="{k}" required>{options(CATS,v)}</select>'
        elif k=='qualification': control=f'<select name="{k}">{options(QUALS,v,"Not specified")}</select>'
        elif k in ['summary','details']: control=f'<textarea name="{k}" rows="{8 if k=="details" else 3}">{e(v)}</textarea>'
        else: control=f'<input name="{k}" type="{"date" if k=="deadline" else "url" if k.endswith("url") else "text"}" value="{e(v)}"{req}>'
        form+=f'<label>{label}{control}</label>'
    return base('Edit post',f'''<p class="crumb"><a href="/admin">← Dashboard</a></p><div class="article"><h1>{'Edit' if pid else 'New'} post</h1>{'<div class="notice">'+e(err)+'</div>' if err else ''}<form class="editor" method="post" action="/admin/save"><input type="hidden" name="csrf" value="{e(session['csrf'])}"><input type="hidden" name="id" value="{e(pid)}">{form}<label class="check"><input type="checkbox" name="published" value="1" {'checked' if p.get('published') else ''}> Publish publicly (unchecked = draft)</label><label class="check"><input type="checkbox" name="demo" value="1" {'checked' if p.get('demo') else ''}> Mark as sample / demo</label><button>Save post</button></form></div>''',True)

def login_page(error=''):
    return base('Admin login',f'<div class="article login"><h1>Admin sign in</h1><p>Manage your job portal securely.</p>{"<div class=notice>"+e(error)+"</div>" if error else ""}<form method="post" action="/login" class="editor"><label>Admin password<input type="password" name="password" required autocomplete="current-password"></label><button>Sign in</button></form></div>')


CONTACT_EMAIL=os.environ.get('PORTAL_CONTACT_EMAIL','')
def contact_page(note='',error=False):
    return base('Contact Us',f'''<article class="article info-page"><h1>Contact Us</h1><p class="lead">Have a question, correction or suggestion? Send us a message using the form below.</p>{('<p class="notice" role="status">'+e(note)+'</p>') if note else ''}<form class="editor contact-form" method="post" action="/contact"><label>Your name<input name="name" maxlength="100" autocomplete="name" required></label><label>Your email<input type="email" name="email" maxlength="254" autocomplete="email" required></label><label>Subject<input name="subject" maxlength="160" required></label><label>Message<textarea name="message" rows="6" maxlength="3000" required></textarea></label><div class="contact-trap" aria-hidden="true"><label>Leave blank<input name="website" tabindex="-1" autocomplete="off"></label></div><p class="muted">Your contact details will be used to respond to your message. Do not include passwords or sensitive documents.</p><button>Send message</button></form></article>''')
def handle_contact(handler,f):
    if f.get('website'): return handler.redirect('/contact?sent=1')
    origin=handler.headers.get('Origin','')
    if origin and urlsplit(origin).netloc.lower()!=handler.headers.get('Host','').lower() and origin.rstrip('/')!=public_origin(): return handler.send('Forbidden',403)
    name,email,subject,message=(f.get(k,'').strip() for k in ('name','email','subject','message'))
    if not all((name,email,subject,message)) or len(name)>100 or len(email)>254 or len(subject)>160 or len(message)>3000 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or any('\r' in v or '\n' in v for v in (name,email,subject)):
        return handler.send(contact_page('Please enter valid contact details and a message.',True),400)
    ip=handler.client_address[0]
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT count(*) FROM contact_messages WHERE ip=? AND created>=datetime('now','-1 hour')",(ip,)).fetchone()[0]>=5:
            return handler.send(contact_page('Too many messages. Please try again later.',True),429)
        mid=c.execute('INSERT INTO contact_messages(name,email,subject,message,ip) VALUES(?,?,?,?,?)',(name,email,subject,message,ip)).lastrowid
    # Optional authenticated TLS delivery. Inbox remains available even if delivery fails.
    host=os.environ.get('PORTAL_SMTP_HOST',''); user=os.environ.get('PORTAL_SMTP_USER',''); password=os.environ.get('PORTAL_SMTP_PASSWORD','')
    if host and user and password:
        import smtplib,ssl
        from email.message import EmailMessage
        try:
            mail=EmailMessage(); mail['From']=user; mail['To']=CONTACT_EMAIL; mail['Reply-To']=email; mail['Subject']='Portal contact: '+subject; mail.set_content('Name: '+name+'\nEmail: '+email+'\n\n'+message)
            with smtplib.SMTP_SSL(host,int(os.environ.get('PORTAL_SMTP_PORT','465')),timeout=10,context=ssl.create_default_context()) as smtp:
                smtp.login(user,password); smtp.send_message(mail)
            delivery='emailed'
        except Exception: delivery='email failed; saved in inbox'
        with db() as c:c.execute('UPDATE contact_messages SET delivery=? WHERE id=?',(delivery,mid))
    return handler.redirect('/contact?sent=1')
def contact_inbox():
    with db() as c: rows=c.execute('SELECT name,email,subject,message,created,delivery FROM contact_messages ORDER BY id DESC LIMIT 200').fetchall()
    cards=''.join(f'<section class="contact-message"><h2>{e(r["subject"])}</h2><p>{e(r["name"])} · {e(r["email"])}</p><small>{e(r["created"])} UTC · {e(r["delivery"])}</small><p class="contact-body">{e(r["message"])}</p></section>' for r in rows)
    return base('Contact Inbox','<article class="article info-page"><a href="/admin">← Dashboard</a><h1>Contact Inbox</h1><p>Private recipient: '+e(CONTACT_EMAIL)+'</p>'+(cards or '<p>No messages yet.</p>')+'</article>',True)

class Handler(BaseHTTPRequestHandler):
    def send(self,body,code=200,ctype='text/html; charset=utf-8',headers=None):
        data=body.encode() if isinstance(body,str) else body; self.send_response(code); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data))); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Referrer-Policy','strict-origin-when-cross-origin'); self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"); self.send_header('Cache-Control','no-store')
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(data)
    def redirect(self,path,cookie=None): self.send('',303,headers={'Location':path,**({'Set-Cookie':cookie} if cookie else {})})
    def token(self):
        try: c=SimpleCookie(self.headers.get('Cookie','')); return c['pj_session'].value if 'pj_session' in c else ''
        except Exception: return ''
    def session(self):
        with db() as c: return c.execute('SELECT * FROM sessions WHERE token=? AND expires>?',(hashlib.sha256(self.token().encode()).hexdigest(),int(time.time()))).fetchone()
    def postrow(self,pid,published=False):
        with db() as c: return c.execute('SELECT * FROM posts WHERE id=?'+(' AND '+PUBLIC_SQL if published else ''),(pid,today()) if published else (pid,)).fetchone()
    def do_GET(self):
        u=urlsplit(self.path); p=u.path
        if p=='/': return self.send(home(parse_qs(u.query)))
        if p=='/robots.txt':
            origin=public_origin(); return self.send('User-agent: *\nDisallow: /admin\nDisallow: /login\n'+('Sitemap: '+origin+'/sitemap.xml\n' if origin else ''),ctype='text/plain; charset=utf-8')
        if p=='/sitemap.xml':
            origin=public_origin()
            if not origin:return self.send('Set PORTAL_PUBLIC_URL to your public HTTPS origin first.',404,ctype='text/plain; charset=utf-8')
            with db() as c: ids=[r[0] for r in c.execute('SELECT id FROM posts WHERE '+PUBLIC_SQL+' AND demo=0',(today(),))]
            return self.send('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+e(origin+path)+'</loc></url>' for path in ['/','/about','/contact','/official-portals']+['/post/'+str(i) for i in ids])+'</urlset>',ctype='application/xml; charset=utf-8')
        if p in ['/static/style.css','/static/app.js','/static/bihar-v16.css','/static/v21.css']:
            return self.send((ROOT/p.lstrip('/')).read_bytes(),ctype='text/css; charset=utf-8' if p.endswith('css') else 'text/javascript; charset=utf-8')
        if p=='/official-portals': return self.send(official_directory())
        if p=='/about': return self.send(base('About Us','<article class="article info-page"><h1>About Us</h1><p class="lead">PRABHAT JOB JUNCTION is an independent information portal for job seekers and students across India.</p><h2>What we provide</h2><p>Recruitment updates, examination results, admit cards, admissions, scholarships, answer keys and syllabi in one easy-to-use place.</p><h2>Our purpose</h2><p>We aim to make public recruitment and examination information easier to discover. We are not a government agency or a recruitment authority. Please refer to the official notification for eligibility, deadlines and application requirements.</p><p>For corrections or questions, use our <a href="/contact">Contact Us</a> page.</p></article>'))
        if p=='/contact': return self.send(contact_page('Your message has been received.' if parse_qs(u.query).get('sent')==['1'] else ''))
        if re.fullmatch(r'/post/\d+',p):
            r=self.postrow(int(p.split('/')[-1]),True)
            if r: return self.send(detail(r))
        if p.startswith('/admin'):
            s=self.session()
            if not s: return self.send(login_page())
            if p=='/admin': return self.send(admin_page(s))
            if p=='/admin/inbox': return self.send(contact_inbox())
            if p=='/admin/new': return self.send(editor(s))
            if re.fullmatch(r'/admin/edit/\d+',p):
                r=self.postrow(int(p.split('/')[-1]));
                if r: return self.send(editor(s,r))
        self.send(base('Not found','<h1>Page not found</h1><a href="/">Return home</a>'),404)
    def do_POST(self):
        p=urlsplit(self.path).path
        try: n=int(self.headers.get('Content-Length','0'))
        except ValueError: return self.send('Bad request',400)
        if not 0<n<=150000: return self.send('Invalid request size',400)
        if self.headers.get('Content-Type','').split(';')[0]!='application/x-www-form-urlencoded': return self.send('Unsupported type',415)
        f={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode('utf-8','replace'),keep_blank_values=True).items()}
        if p=='/contact':
            return handle_contact(self,f)
        if p=='/login':
            ip=self.client_address[0]; now=time.time()
            with db() as c:
                c.execute('CREATE TABLE IF NOT EXISTS login_attempts(ip TEXT PRIMARY KEY,n INTEGER,t REAL)'); r=c.execute('SELECT * FROM login_attempts WHERE ip=?',(ip,)).fetchone()
                if r and r['n']>=5 and now-r['t']<300: return self.send(login_page('Too many attempts. Try again in five minutes.'),429)
                if not check_password(f.get('password','')[:1000]):
                    c.execute('INSERT OR REPLACE INTO login_attempts VALUES(?,?,?)',(ip,(r['n']+1 if r and now-r['t']<300 else 1),now)); return self.send(login_page('Incorrect password.'),401)
                c.execute('DELETE FROM login_attempts WHERE ip=?',(ip,)); token=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<?',(int(now),)); c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),secrets.token_urlsafe(32),int(now)+43200))
            return self.redirect('/admin','pj_session='+token+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200'+('; Secure' if SECURE else ''))
        s=self.session()
        if not s or not hmac.compare_digest(s['csrf'],f.get('csrf','')): return self.send('Forbidden',403)
        if p=='/admin/scan':
            threading.Thread(target=sources.scan,args=(db,),daemon=True).start(); return self.redirect('/admin')
        if p=='/admin/auto':
            with db() as c:c.execute("INSERT OR REPLACE INTO settings VALUES('auto_scan',?)",('1' if f.get('enabled')=='1' else '0',))
            return self.redirect('/admin')
        if p=='/logout':
            with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(s['token'],))
            return self.redirect('/','pj_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'+('; Secure' if SECURE else ''))
        if re.fullmatch(r'/admin/delete/\d+',p):
            with db() as c: c.execute('DELETE FROM posts WHERE id=?',(int(p.split('/')[-1]),))
            return self.redirect('/admin')
        if p=='/admin/save':
            vals={k:f.get(k,'').strip() for k in FIELDS}; vals['published']=int(f.get('published')=='1'); vals['demo']=int(f.get('demo')=='1'); pid=f.get('id','')
            try:
                if not vals['title'] or len(vals['title'])>250 or vals['category'] not in CATS: raise ValueError('Title (max 250 characters) and valid category required.')
                if vals['qualification'] and vals['qualification'] not in QUALS: raise ValueError('Invalid qualification.')
                if vals['deadline']: date.fromisoformat(vals['deadline'])
                for k in ['official_url','apply_url','notice_url']: vals[k]=safe_url(vals[k])
                if vals['published'] and not vals['demo'] and not (vals['official_url'] or vals['notice_url']): raise ValueError('A real published post requires an official website or notice link.')
                if pid and not pid.isdigit(): raise ValueError('Invalid ID.')
                with db() as c:
                    keys=list(vals); values=list(vals.values())
                    if pid: c.execute('UPDATE posts SET '+','.join(k+'=?' for k in keys)+',updated=CURRENT_TIMESTAMP WHERE id=?',values+[int(pid)])
                    else: c.execute('INSERT INTO posts('+','.join(keys)+') VALUES('+','.join('?' for k in keys)+')',values)
                sources.refresh_duplicates(db)
                return self.redirect('/admin')
            except ValueError as ex: return self.send(editor(s,{**vals,'id':pid},str(ex)),400)
        self.send('Not found',404)

def seed():
    examples=[('Sample: Bihar graduate recruitment','Bihar Jobs','Bihar','Graduate'),('Sample: Railway recruitment','Latest Jobs','India','12th'),('Sample: University admission notice','Admissions','Bihar','Graduate'),('Sample: Scholarship information','Scholarships','Bihar','Other'),('Sample: Examination result','Results','India',''),('Sample: Admit card release','Admit Cards','India',''),('Sample: Exam answer key','Answer Keys','India',''),('Sample: Exam syllabus','Syllabus','India',''),('Sample: Government scheme information','Government Schemes','Bihar','')]
    with db() as c:
        for title,cat,state,qual in examples:
            if not c.execute('SELECT 1 FROM posts WHERE title=? AND demo=1',(title,)).fetchone(): c.execute('INSERT INTO posts(title,category,state,qualification,summary,details,deadline,published,demo) VALUES(?,?,?,?,?,?,?,?,?)',(title,cat,state,qual,'Illustrative entry for testing the portal.','This is a demo entry only. No real vacancy, application or result is announced. Replace with a verified official notice.','',1,1))

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('command',nargs='?',default='serve',choices=['serve','setup','seed-demo','clear-demo','scan-now','scan-all','diagnose-import']); parser.add_argument('--host',default='127.0.0.1'); parser.add_argument('--port',type=int,default=int(os.environ.get('PORT',8000))); a=parser.parse_args(); init()
    if a.command=='setup':
        while True:
            p=os.environ.get('PORTAL_ADMIN_PASSWORD') or getpass.getpass('Create admin password (12+ characters): ')
            if len(p)>=12:break
            print('Password must contain at least 12 characters. Try again.')
            if os.environ.get('PORTAL_ADMIN_PASSWORD'):return
        set_password(p); print('Admin password configured.'); return
    if a.command=='diagnose-import':
        report=sources.diagnose_import()
        output=ROOT/'IMPORT-DIAGNOSTIC.txt';output.write_text(report,encoding='utf-8');print('Diagnostic saved:',output);return
    if a.command in ('scan-now','scan-all'):
        sources.scan(db,full=a.command=='scan-all')
        with db() as c:
            for row in c.execute('SELECT message FROM source_status'):print(row[0])
        return
    if a.command=='seed-demo': seed(); print('Sample entries added.'); return
    if a.command=='clear-demo':
        with db() as c: c.execute('DELETE FROM posts WHERE demo=1')
        print('Sample entries removed.'); return
    if os.environ.get('PORTAL_DISABLE_SCANNER')!='1': threading.Thread(target=sources.worker,args=(db,),daemon=True).start()
    print(f'Portal running: http://{a.host}:{a.port}'); ThreadingHTTPServer((a.host,a.port),Handler).serve_forever()
if __name__=='__main__': main()
