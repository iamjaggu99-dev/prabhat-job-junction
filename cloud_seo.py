from pathlib import Path
from html import escape
import re, json, os
from datetime import datetime
from zoneinfo import ZoneInfo
ORIGIN="https://prabhat-job-junction.iamjaggu99.workers.dev"
LOGO='''<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128"><rect width="128" height="128" rx="28" fill="#142f52"/><path d="M24 39h40v12H36v14h22v12H36v24H24z" fill="#fff"/><path d="M76 39h28v43q0 20-23 20H64V89h16q11 0 11-11V52H76z" fill="#fff"/><path d="M24 24h80" stroke="#55c4ad" stroke-width="7" stroke-linecap="round"/></svg>'''
PRIVACY='''<article class="article info-page"><h1>Privacy Policy</h1><p>PRABHAT JOB JUNCTION is an independent public information site powered by PRABHAT CO.</p><h2>Information we collect</h2><p>The public site does not require registration, collect job application documents, or provide an active contact form. The hosting provider may process connection information such as IP addresses, request logs and device or browser information to deliver and protect the website.</p><h2>External links</h2><p>Applications and downloads take place on external official portals. Those websites apply their own privacy policies. Do not send passwords, identity documents or payment information to this information portal.</p><h2>Cookies and advertising</h2><p>No advertising or analytics scripts are included in this release. This policy will be updated before any advertising or analytics service is enabled.</p><h2>Questions</h2><p>See the Contact Us page for current contact availability.</p></article>'''
TERMS='''<article class="article info-page"><h1>Terms and Conditions</h1><p>This is an independent information portal, not a government agency, recruiting authority or examination body.</p><h2>Use of information</h2><p>Recruitment, eligibility, fees, dates and examination details may change. Consult the official notification and portal before applying. We do not guarantee that applications will be accepted or that every update is complete.</p><h2>External services</h2><p>Official applications, payments and downloads are handled by the relevant external authority. We do not collect application fees on this site.</p><h2>Corrections and availability</h2><p>Information may be corrected, updated or removed. The service may be interrupted or delayed. Use of the site does not create an employment or admission relationship.</p><h2>Rights</h2><p>Original site design and editorial material belong to their respective owners. Official notices and third-party materials remain subject to their respective rights.</p></article>'''
def enhance(out,posts,app):
    def write(name,value): (out/name).write_text(value,encoding='utf-8')
    write('privacy.html',app.base('Privacy Policy',PRIVACY));write('terms.html',app.base('Terms and Conditions',TERMS))
    write('static/logo.svg',LOGO)
    links=['/','/about','/contact','/official-portals','/privacy','/terms']+['/post/'+str(p['id']) for p in posts]
    write('sitemap.xml','<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+escape(ORIGIN+p)+'</loc></url>' for p in links)+'</urlset>')
    write('robots.txt','User-agent: *\nAllow: /\nSitemap: '+ORIGIN+'/sitemap.xml\n')
    for f in out.rglob('*.html'):
        name=f.relative_to(out).as_posix(); path='/' if name=='index.html' else '/'+name[:-5]; page=f.read_text(encoding='utf-8')
        page=re.sub(r'<a class="admin-link"[^>]*>.*?</a>','',page,flags=re.S)
        page=page.replace('<span class="brand-mark" aria-hidden="true">PJ</span>','<img class="brand-mark" src="/static/logo.svg" alt="" width="54" height="54">')
        page=page.replace('<a href="/contact">Contact Us</a>','<a href="/contact">Contact Us</a><a href="/privacy">Privacy Policy</a><a href="/terms">Terms &amp; Conditions</a>')
        verification=os.environ.get('GOOGLE_SITE_VERIFICATION','')
        if re.fullmatch(r'[A-Za-z0-9_-]{5,200}',verification):page=page.replace('</head>','<meta name="google-site-verification" content="'+verification+'"></head>')
        page=page.replace('</head>',f'<link rel="icon" type="image/svg+xml" href="/static/logo.svg"><link rel="canonical" href="{ORIGIN+path}"><meta property="og:url" content="{ORIGIN+path}"><meta property="og:site_name" content="PRABHAT JOB JUNCTION"><meta property="og:type" content="website">'+('<meta name="robots" content="noindex">' if name=='404.html' else '')+'</head>')
        page=re.sub(r'<span class="brand-mark"[^>]*>PJ</span>','<img class="brand-mark" src="/static/logo.svg" alt="" width="54" height="54">',page)
        f.write_text(page,encoding='utf-8')
    # Public static layout: no third-party tracking, no unapproved advertising script.
    with (out/'static/public.css').open('a',encoding='utf-8') as f:f.write('\n.brand-mark{object-fit:contain;padding:0!important}.footer-links{display:flex;flex-wrap:wrap;justify-content:center;gap:12px}.footer-links a{white-space:normal}\n')
    # Expired pages already served from the previous snapshot must lose application actions immediately.
    with (out/'static/public.js').open('a',encoding='utf-8') as f:f.write('''\n(()=>{const m=document.querySelector('meta[name="application-deadline"]');if(!m)return;const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());const v=Object.fromEntries(today.map(x=>[x.type,x.value]));if(m.content<`${v.year}-${v.month}-${v.day}`){document.querySelectorAll('.detail-article a[target="_blank"]').forEach(a=>a.removeAttribute('href'));const r=document.createElement('meta');r.name='robots';r.content='noindex';document.head.append(r);}})();\n''')

# V26 SEO: extend the existing exporter; no scanner or database writes.
import hashlib as _seo_hashlib
from datetime import date as _seo_date
from html import unescape as _seo_unescape
from xml.etree import ElementTree as _seo_xml

_V26_ORIGINAL_ENHANCE = enhance
_V26_MANIFEST = Path(__file__).with_name('jobposting_verified.json')
_V26_JOBS = {'Latest Jobs', 'Bihar Jobs'}
_V26_SITE = 'PRABHAT JOB JUNCTION'


def seo_fingerprint(p):
    # A change to the recruitment facts or official URLs invalidates old manual approval.
    keys = ('id','title','category','state','qualification','department','summary','details','deadline','official_url','apply_url','notice_url')
    return _seo_hashlib.sha256(json.dumps([p.get(k) for k in keys],ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


def _seo_text(value, limit=200):
    return ' '.join(str(value or '').split())[:limit]


def _seo_date_value(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): return None
    try: return _seo_date.fromisoformat(value)
    except ValueError: return None


def _seo_meta(name,value,property=False):
    return '<meta '+('property' if property else 'name')+'="'+escape(name,quote=True)+'" content="'+escape(value,quote=True)+'">'


def _seo_jsonld(value):
    # Prevent closing the script element even if a source contains HTML-like text.
    raw=json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    return '<script type="application/ld+json">'+raw+'</script>'


def _seo_reviewed_job(p, entry, app):
    if p.get('category') not in _V26_JOBS or not isinstance(entry,dict): return None
    if entry.get('single_job_verified') is not True or entry.get('facts_sha256') != seo_fingerprint(p): return None
    posted=_seo_date_value(entry.get('datePosted')); deadline=_seo_date_value(p.get('deadline')); today=_seo_date_value(app.today())
    if not posted or not deadline or not today or not posted<=today<=deadline: return None
    # Require the exact official notice and a usable official application URL.
    notice=app.public_link(p.get('notice_url')); apply=app.public_link(p.get('apply_url'))
    if not notice or not apply or entry.get('official_notice')!=notice: return None
    fields={k:_seo_text(entry.get(k),limit) for k,limit in [('title',140),('hiringOrganization',200),('addressRegion',100),('addressLocality',100)]}
    if not all(fields[k] for k in ('title','hiringOrganization','addressRegion')) or fields['hiringOrganization'].casefold() in {_V26_SITE.casefold(),'prabhat co'}: return None
    desc=entry.get('description')
    if not isinstance(desc,str) or len(desc.strip())<100 or len(desc)>24000: return None
    # Reviewer supplies a full, plain-text description checked against the official notice.
    # Render exactly the same facts visibly and in JSON-LD. No guessed salary, city, or posting date.
    paragraphs=[x.strip() for x in desc.splitlines() if x.strip()]
    description=''.join('<p>'+escape(x)+'</p>' for x in paragraphs)
    address={'@type':'PostalAddress','addressCountry':'IN','addressRegion':fields['addressRegion']}
    if fields['addressLocality']:address['addressLocality']=fields['addressLocality']
    job={'@type':'JobPosting','title':fields['title'],'description':description,'datePosted':posted.isoformat(),
         'validThrough':deadline.isoformat()+'T23:59:59+05:30','hiringOrganization':{'@type':'Organization','name':fields['hiringOrganization']},
         'jobLocation':{'@type':'Place','address':address},'url':ORIGIN+'/post/'+str(p['id'])}
    location=', '.join(x for x in (fields['addressLocality'],fields['addressRegion'],'India') if x)
    panel='<section class="detail-section"><h2>'+escape(fields['title'])+'</h2><p><strong>Hiring organization:</strong> '+escape(fields['hiringOrganization'])+'</p><p><strong>Job location:</strong> '+escape(location)+'</p><p><strong>Original posting date:</strong> '+posted.isoformat()+'</p><p><strong>Application deadline:</strong> '+deadline.isoformat()+'</p>'+description+'<p><a href="'+escape(notice,quote=True)+'" target="_blank" rel="noopener noreferrer">Official notification</a></p></section>'
    return job,panel


def enhance(out,posts,app):
    _V26_ORIGINAL_ENHANCE(out,posts,app)
    by_id={str(p['id']):p for p in posts}
    try:
        reviews=json.loads(_V26_MANIFEST.read_text(encoding='utf-8-sig')) if _V26_MANIFEST.exists() else {}
        if not isinstance(reviews,dict):raise ValueError('expected object keyed by post ID')
    except (OSError,ValueError) as ex:
        print('V26 JOB REVIEW FILE INVALID: JobPosting disabled:',type(ex).__name__,flush=True);reviews={}
    count=0; candidates=0
    for f in sorted(out.rglob('*.html')):
        name=f.relative_to(out).as_posix();page=f.read_text(encoding='utf-8')
        if name=='404.html':
            # 404 must not advertise itself as a canonical indexable URL.
            page=re.sub(r'<link rel="canonical"[^>]*>','',page,count=1)
            f.write_text(page,encoding='utf-8');continue
        path='/' if name=='index.html' else '/'+name[:-5]
        url=ORIGIN+path
        match=re.fullmatch(r'post/(\d+)\.html',name)
        p=by_id.get(match[1]) if match else None
        title_match=re.search(r'<title>(.*?)</title>',page,re.S)
        title=_seo_unescape(title_match[1]) if title_match else _V26_SITE
        existing=re.search(r'<meta name="description" content="([^"]*)">',page)
        desc=_seo_unescape(existing[1]) if existing else title
        graph=[]
        if name=='index.html':
            title='Prabhat Job Junction | Bihar & India Jobs, Results, Admit Cards'
            desc='Find current Bihar and India job updates, results, admit cards, admissions, scholarships and official application links on Prabhat Job Junction.'
            graph=[{'@type':'WebSite','@id':ORIGIN+'/#website','name':_V26_SITE,'url':ORIGIN+'/'}, {'@type':'Organization','@id':ORIGIN+'/#publisher','name':_V26_SITE,'url':ORIGIN+'/'}]
        elif p:
            # Use only facts already present on the public page.
            parts=[_seo_text(p['title'],180),_seo_text(p.get('category'),60)]
            if p.get('qualification'):parts.append('Qualification: '+_seo_text(p['qualification'],60))
            if p.get('deadline') and p.get('category') in app.sources.APPLICATION_CATS:parts.append('Last date: '+p['deadline'])
            desc=' · '.join(parts)+'. Check official details and links.'
            graph=[{'@type':'WebPage','@id':url+'#page','url':url,'name':_seo_text(p['title'],250),'description':_seo_text(desc,260),'isPartOf':{'@id':ORIGIN+'/#website'}},
                   {'@type':'BreadcrumbList','itemListElement':[{'@type':'ListItem','position':1,'name':'Home','item':ORIGIN+'/'},{'@type':'ListItem','position':2,'name':_seo_text(p['title'],250),'item':url}]}]
            if p['category'] in _V26_JOBS:
                candidates+=1
                result=_seo_reviewed_job(p,reviews.get(str(p['id'])),app)
                if result:
                    job,panel=result
                    if '</article>' in page:
                        page=page.replace('</article>',panel+'</article>',1);graph.append(job);count+=1
                else:print('V26 JOB REVIEW REQUIRED:',p['id'],seo_fingerprint(p),flush=True)
        else:graph=[{'@type':'WebPage','url':url,'name':title,'isPartOf':{'@id':ORIGIN+'/#website'}}]
        desc=_seo_text(desc,260)
        page=re.sub(r'<title>.*?</title>',lambda _: '<title>'+escape(title)+'</title>',page,count=1,flags=re.S)
        page=re.sub(r'<meta name="description" content="[^"]*">','',page,count=1)
        extra=_seo_meta('description',desc)+_seo_meta('og:title',title,True)+_seo_meta('og:description',desc,True)+_seo_meta('twitter:card','summary')+_seo_meta('twitter:title',title)+_seo_meta('twitter:description',desc)+_seo_jsonld({'@context':'https://schema.org','@graph':graph})
        page=page.replace('</head>',extra+'</head>',1)
        f.write_text(page,encoding='utf-8')
    # Keep the existing /post/ID canonical routes (also used by the V25 admin).
    paths=['/','/about','/contact','/official-portals','/privacy','/terms']+['/post/'+str(p['id']) for p in posts]
    ns='http://www.sitemaps.org/schemas/sitemap/0.9'
    _seo_xml.register_namespace('',ns)
    root=_seo_xml.Element('{'+ns+'}urlset')
    for path in dict.fromkeys(paths):
        item=_seo_xml.SubElement(root,'{'+ns+'}url');_seo_xml.SubElement(item,'{'+ns+'}loc').text=ORIGIN+path
    _seo_xml.indent(root,space='  ')
    _seo_xml.ElementTree(root).write(out/'sitemap.xml',encoding='utf-8',xml_declaration=True)
    print(f'V26 SEO: {len(posts)} detail pages; {count}/{candidates} job pages with reviewed JobPosting; {len(set(paths))} sitemap URLs',flush=True)
