"""Create a public-only Cloudflare Pages ZIP from the local V21 portal. Python 3.12+."""
import sys, os, re, sqlite3, tempfile, shutil, zipfile, json, importlib
from pathlib import Path
from contextlib import closing
import argparse, hashlib, subprocess, time
from urllib.parse import urlsplit, urlencode
from html import escape
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

JS = r'''"use strict";
(()=>{
 const day=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).filter(x=>x.type!=='literal').reduce((a,x)=>(a[x.type]=x.value,a),{});
 const d=day(), now=`${d.year}-${d.month}-${d.day}`;
 const active=x=>!x || x>=now;
 document.querySelectorAll('[data-public-deadline]').forEach(el=>{if(!active(el.dataset.publicDeadline))el.hidden=true;});
 const expiry=document.querySelector('meta[name="application-deadline"]');
 if(expiry && !active(expiry.content)){
   document.querySelectorAll('.article-actions,.official-panel,.actions,.facts,.section-nav').forEach(x=>x.hidden=true);
   const h=document.querySelector('.article-header'); if(h){const p=document.createElement('p');p.className='notice';p.textContent='Application closed. This update is no longer active.';h.append(p);}
   document.querySelectorAll('.pill').forEach(x=>{x.textContent='Closed';x.className='pill closed';});
 }
 const form=document.querySelector('form.filters'), results=document.getElementById('public-results'), lanes=document.getElementById('public-lanes');
 if(form && results && lanes){
   const p=new URLSearchParams(location.search), names=['q','category','qualification','state','status'];
   names.forEach(k=>{const field=form.elements.namedItem(k);if(field && p.has(k))field.value=p.get(k);});
   const filter=()=>{
     const values=Object.fromEntries(new FormData(form));const q=(values.q||'').toLowerCase().trim(),cat=values.category||'', qual=values.qualification||'',st=values.state||'',status=values.status||'';
     const filtered=!!(q||cat||qual||st||status);lanes.hidden=filtered;results.hidden=!filtered;
     let count=0;results.querySelectorAll('[data-public-card]').forEach(el=>{const c=el.dataset.category,s=el.dataset.state,deadline=el.dataset.publicDeadline;const matchCat=!cat||(cat==='Latest Jobs'?['Latest Jobs','Bihar Jobs'].includes(c):cat==='Bihar Jobs'?['Latest Jobs','Bihar Jobs'].includes(c)&&s==='Bihar':cat===c);const ok=active(deadline)&&matchCat&&(!qual||el.dataset.qualification===qual)&&(!st||st===s)&&(!status||!!deadline)&&(!q||el.textContent.toLowerCase().includes(q));el.hidden=!ok;if(ok)count++;});
     const empty=document.getElementById('public-empty');if(empty)empty.hidden=count!==0;
     const summary=document.querySelector('.search-heading span');if(summary)summary.textContent=`${count} updates`;
   };
   form.addEventListener('submit',e=>{e.preventDefault();const q=new URLSearchParams();for(const [k,v] of new FormData(form))if(v)q.set(k,v);history.replaceState(null,'','/'+(q.size?'?'+q.toString():''));filter();});filter();
 }
})();'''
CSS='[hidden]{display:none!important}.public-snapshot{font-size:.8rem;color:#53677d;margin:12px 0}.public-contact-note{max-width:720px;margin:auto}.public-results{margin-top:18px}'

def locate(folder=None):
    if folder: return Path(folder).expanduser().resolve()
    candidates=[]
    for f in (Path.home()/'Downloads').rglob('UPGRADE-FROM-V1.bat'):
        p=f.parent
        if (p/'app.py').is_file() and (p/'sources.py').is_file() and (p/'portal.db').is_file() and not any(x.startswith('backup-') for x in p.parts): candidates.append(p)
    if len(candidates)!=1: raise RuntimeError('Pass the exact portal folder as the argument. Found: '+str(candidates))
    return candidates[0]

def make(root, destination):
    # Read-only connection and consistent snapshot. Never write to the original database.
    db=Path(os.environ.get('PORTAL_DB',str(root/'portal.db'))).resolve()
    if not db.is_file(): raise RuntimeError('portal.db not found: '+str(db))
    if not (root/'static/v21.css').is_file(): raise RuntimeError('V21 installation not detected.')
    sys.path.insert(0,str(root)); app=importlib.import_module('app')
    def sanitize(page):
        page=re.sub(r'<a class="admin-link"[^>]*>.*?</a>','',page,flags=re.S)
        return page.replace('</head>','<link rel="stylesheet" href="/static/public.css"><script src="/static/public.js" defer></script></head>')
    def write(base,path,text):
        f=base/path; f.parent.mkdir(parents=True,exist_ok=True);f.write_text(text,encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='prabhat-public-') as td:
        work=Path(td);snap=work/'snapshot.db';out=work/'public';out.mkdir()
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=20)) as a,closing(sqlite3.connect(snap)) as b:a.backup(b)
        app.DB=snap
        with closing(app.db()) as c:
            posts=[app.public_record(r) for r in c.execute('SELECT * FROM posts WHERE '+app.PUBLIC_SQL+' ORDER BY updated DESC,id DESC',(app.today(),))]
        if not posts and os.environ.get('ALLOW_EMPTY_EXPORT')!='1': raise RuntimeError('No visible posts; preserve last live deployment and review scan.')
        if len(posts)>19000: raise RuntimeError('Too many files for the free Workers static asset limit.')
        applications=app.sources.APPLICATION_CATS
        deadlines={p['id']:(p['deadline'] or '') if p['category'] in applications else '' for p in posts}
        def mark_links(m):
            pid=int(m.group(2));return m.group(1)+f' data-public-deadline="{escape(deadlines.get(pid,""),quote=True)}"'
        home=app.home({})
        # Attach deadlines to existing lane links and close-soon links.
        home=re.sub(r'(<a\s+href="/post/(\d+)")',mark_links,home)
        pos=home.index('</section>',home.index('<section class="searchbar"'))+len('</section>')
        end=home.index('</main>',pos)
        cards=[]
        for p in posts:
            attributes=' '.join(f'data-{k}="{escape(str(v or ""),quote=True)}"' for k,v in {'public-card':'1','category':p['category'],'state':p['state'],'qualification':p['qualification'],'public-deadline':deadlines[p['id']]}.items())
            cards.append(f'<div {attributes}>'+app.card(p)+'</div>')
        stamp=datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%d %b %Y, %I:%M %p IST')
        snapshot=f'<p class="public-snapshot">Last published snapshot: {stamp}. Check the official notice before applying.</p>'
        home=home[:pos]+snapshot+'<div id="public-lanes">'+home[pos:end]+'</div><div id="public-results" class="public-results" hidden><div class="posts">'+''.join(cards)+'</div><p id="public-empty" hidden>No current matching posts.</p></div>'+home[end:]
        write(out,'index.html',sanitize(home))
        for p in posts:
            page=app.detail(p)
            if deadlines[p['id']]:page=page.replace('</head>',f'<meta name="application-deadline" content="{escape(deadlines[p["id"]],quote=True)}"></head>')
            write(out,f'post/{p["id"]}.html',sanitize(page))
        write(out,'official-portals.html',sanitize(app.official_directory()))
        write(out,'about.html',sanitize(app.base('About Us','<article class="article info-page"><h1>About Us</h1><p>PRABHAT JOB JUNCTION is an independent information portal for government recruitment, results, admit cards and educational updates. We are not a government agency. Consult the official authority before applying.</p></article>')))
        write(out,'contact.html',sanitize(app.base('Contact Us','<article class="article public-contact-note"><h1>Contact Us</h1><p>The online contact form is not enabled on this public static edition. Please refer to the official authority for application queries.</p></article>')))
        write(out,'404.html',sanitize(app.base('Page not found','<h1>Update not found</h1><p>This update may have expired or been removed.</p><a href="/">Return home</a>')))
        for name in ['style.css','bihar-v16.css','v21.css','app.js']:
            content=(root/'static'/name).read_text(encoding='utf-8');content=content
            write(out,'static/'+name,content)
        write(out,'static/public.js',JS);write(out,'static/public.css',CSS)
        write(out,'robots.txt','User-agent: *\nAllow: /\n')
        write(out,'_headers',"/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n  X-Frame-Options: DENY\n  Content-Security-Policy: default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'\n")
        from cloud_seo import enhance
        enhance(out,posts,app)
        # Only rendered pages and known static files. No database, Python, private records, credentials or backups.
        target=destination.with_suffix('.tmp.zip')
        with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for f in sorted(out.rglob('*')):
                if f.is_file():z.write(f,f.relative_to(out).as_posix())
        target.replace(destination)
        print(f'SUCCESS: {len(posts)} visible posts exported.');print('UPLOAD THIS ZIP ONLY:',destination)
        print('Original database and password unchanged.')
