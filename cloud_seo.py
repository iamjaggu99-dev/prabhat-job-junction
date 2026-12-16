from pathlib import Path
from html import escape
import re, json, os
from datetime import datetime
from zoneinfo import ZoneInfo
ORIGIN="https://prabhat-job-junction.iamjaggu99.workers.dev"
LOGO='<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128"><rect width="128" height="128" rx="28" fill="#142f52"/><path d="M24 40h23q23 0 23 22T47 84H37v18H24zm13 13v18h10q10 0 10-9t-10-9z" fill="#fff"/><path d="M77 40h27v42q0 20-22 20H65V89h16q10 0 10-10V53H77z" fill="#fff"/><path d="M24 24h80" stroke="#55c4ad" stroke-width="7" stroke-linecap="round"/></svg>'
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

# V27 consent-first analytics
_V27_PREVIOUS_ENHANCE = enhance
_V27_JS = '\n/* V27 consent-first analytics */\n(()=>{\n  \'use strict\';\n  const id=\'G-FF4NE4SQWW\', key=\'prabhat-analytics-v1\', off=\'ga-disable-\'+id;\n  let choice=null, started=false, banner;\n  const read=()=>{try{const v=localStorage.getItem(key);return v===\'yes\'||v===\'no\'?v:null;}catch(e){return null;}};\n  const save=v=>{choice=v;try{localStorage.setItem(key,v);}catch(e){}};\n  const clearCookies=()=>{for(const part of document.cookie.split(\';\')){const name=part.trim().split(\'=\')[0];if(/^_ga(?:_[A-Za-z0-9]+)?$/.test(name)){document.cookie=name+\'=; Max-Age=0; Path=/; Secure; SameSite=Lax\';document.cookie=name+\'=; Max-Age=0; Path=/; Domain=\'+location.hostname+\'; Secure; SameSite=Lax\';}}};\n  choice=read(); window[off]=choice!==\'yes\';\n  const start=()=>{\n    if(started||choice!==\'yes\')return;\n    started=true;window[off]=false;\n    window.dataLayer=window.dataLayer||[];\n    window.gtag=function(){window.dataLayer.push(arguments);};\n    const g=window.gtag;\n    g(\'consent\',\'default\',{analytics_storage:\'denied\',ad_storage:\'denied\',ad_user_data:\'denied\',ad_personalization:\'denied\'});\n    g(\'consent\',\'update\',{analytics_storage:\'granted\'});\n    g(\'js\',new Date());\n    const canonical=document.querySelector(\'link[rel="canonical"]\');\n    let page=location.origin+location.pathname;\n    try{if(canonical){const u=new URL(canonical.href);if(u.origin===location.origin)page=u.origin+u.pathname;}}catch(e){}\n    let ref=\'\';try{if(document.referrer)ref=new URL(document.referrer).origin+\'/\';}catch(e){}\n    g(\'config\',id,{send_page_view:false,allow_google_signals:false,allow_ad_personalization_signals:false,cookie_domain:\'none\',cookie_flags:\'SameSite=Lax;Secure\',page_location:page,page_referrer:ref});\n    g(\'event\',\'page_view\',{send_to:id,page_location:page,page_referrer:ref,page_title:document.title});\n    const tag=document.createElement(\'script\');tag.async=true;tag.src=\'https://www.googletagmanager.com/gtag/js?id=\'+encodeURIComponent(id);document.head.append(tag);\n  };\n  const close=()=>{if(banner){banner.remove();banner=null;}};\n  const set=v=>{save(v);close();if(v===\'yes\'){start();}else{window[off]=true;clearCookies();if(started){location.reload();}}};\n  const button=(label,fn)=>{const el=document.createElement(\'button\');el.type=\'button\';el.textContent=label;el.addEventListener(\'click\',fn);return el;};\n  const show=()=>{if(banner)return;banner=document.createElement(\'section\');banner.className=\'pj-analytics-consent\';banner.setAttribute(\'aria-label\',\'Optional analytics preferences\');\n    const text=document.createElement(\'p\');text.textContent=\'Optional analytics: allow Google Analytics to measure visits and improve this job portal? You can reject and continue using every feature.\';\n    const link=document.createElement(\'a\');link.href=\'/privacy\';link.textContent=\'Privacy policy\';\n    const actions=document.createElement(\'div\');actions.className=\'pj-analytics-actions\';actions.append(button(\'Allow analytics\',()=>set(\'yes\')),button(\'Reject analytics\',()=>set(\'no\')));\n    banner.append(text,link,actions);document.body.append(banner);\n  };\n  const manage=button(\'Analytics preferences\',show);manage.className=\'pj-analytics-manage\';\n  (document.querySelector(\'.footer-links\')||document.querySelector(\'footer\')||document.body).append(manage);\n  if(choice===\'yes\')start();else if(choice===null)show();else clearCookies();\n  window.addEventListener(\'storage\',e=>{if(e.key!==key)return;const v=read();if(v===\'yes\'){choice=v;close();start();}else{choice=v;window[off]=true;clearCookies();if(started)location.reload();else if(v===null)show();else close();}});\n})();\n'
_V27_CSS = '\n/* V27 optional analytics */\n.pj-analytics-consent{position:fixed;z-index:1000;bottom:12px;left:12px;right:12px;max-width:650px;margin:auto;padding:16px;background:#fff;color:#172c42;border:1px solid #a9bdca;border-radius:12px;box-shadow:0 4px 24px #142f5226;font-size:14px;line-height:1.45}.pj-analytics-consent p{margin:0 0 8px}.pj-analytics-consent a{color:#14519c;text-decoration:underline}.pj-analytics-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.pj-analytics-actions button{flex:1;min-width:135px;border:1px solid #164785;border-radius:7px;background:#fff;color:#164785;font:inherit;font-weight:600;padding:10px;cursor:pointer}.pj-analytics-manage{background:transparent;color:inherit;border:0;text-decoration:underline;font:inherit;cursor:pointer;padding:0}.pj-analytics-actions button:focus-visible,.pj-analytics-manage:focus-visible{outline:2px solid #157b74;outline-offset:3px}\n'
_V27_OLD = 'No advertising or analytics scripts are included in this release. This policy will be updated before any advertising or analytics service is enabled.'
_V27_NEW = 'This website offers optional Google Analytics 4 to understand page visits, traffic sources, general device information, approximate geographic location and engagement. Analytics is loaded only if you choose Allow analytics. Google may use analytics cookies or similar identifiers and process technical connection information under its privacy policy. No advertising personalization is enabled by this integration. Rejecting analytics does not restrict access to the portal. You can change your choice at any time using Analytics preferences in the footer. We store your choice locally in your browser. We do not intentionally send application documents, passwords, or contact form contents to Analytics. See <a href="https://policies.google.com/privacy" rel="noopener noreferrer">Google Privacy Policy</a> for more information.'

def enhance(out, posts, app):
    _V27_PREVIOUS_ENHANCE(out, posts, app)
    privacy=out/'privacy.html'
    page=privacy.read_text(encoding='utf-8')
    if page.count(_V27_OLD)!=1: raise RuntimeError('V27: unexpected privacy template; deployment stopped')
    privacy.write_text(page.replace(_V27_OLD,_V27_NEW,1),encoding='utf-8')
    headers=out/'_headers'; text=headers.read_text(encoding='utf-8')
    old="img-src 'self' data: blob:;"
    if text.count(old)!=1 or 'script-src' in text or 'connect-src' in text: raise RuntimeError('V27: unexpected CSP; deployment stopped')
    new="img-src 'self' data: blob: https://www.googletagmanager.com https://*.google-analytics.com; script-src 'self' https://www.googletagmanager.com; connect-src 'self' https://www.googletagmanager.com https://*.google-analytics.com https://*.google.com;"
    headers.write_text(text.replace(old,new,1),encoding='utf-8')
    # Privacy and terms are created after the base exporter attaches its public assets.
    # Ensure every rendered page can change consent, without duplicate script tags.
    for file in out.rglob('*.html'):
        html=file.read_text(encoding='utf-8');extra=''
        if 'src="/static/public.js"' not in html:extra+='<script src="/static/public.js" defer></script>'
        if 'href="/static/public.css"' not in html:extra+='<link rel="stylesheet" href="/static/public.css">'
        if extra:
            if '</head>' not in html:raise RuntimeError('V27: missing page head')
            file.write_text(html.replace('</head>',extra+'</head>',1),encoding='utf-8')
    # Reuse existing allowed assets. No new public export paths or runner changes.
    with (out/'static/public.js').open('a',encoding='utf-8') as f:f.write(_V27_JS)
    with (out/'static/public.css').open('a',encoding='utf-8') as f:f.write(_V27_CSS)
    print('V27 ANALYTICS: consent-first GA4 integrated (G-FF4NE4SQWW)',flush=True)

# V28 responsive public interface
_V28_PREVIOUS_ENHANCE = enhance
_V28_CSS = "\n/* V28: local assets, responsive layout and accessible light/dark themes */\n:root{--pj-bg:#f1f5f9;--pj-card:#fff;--pj-text:#122842;--pj-muted:#53677d;--pj-line:#dbe5ed;--pj-soft:#edf3f8;--pj-link:#1757a0;--pj-brand:#12324f;--pj-focus:#138478;--pj-shadow:0 3px 12px #15334c0a;color-scheme:light}\n:root[data-pj-theme=dark]{--pj-bg:#101a27;--pj-card:#172637;--pj-text:#e9f0f8;--pj-muted:#b6c6d7;--pj-line:#34475c;--pj-soft:#223448;--pj-link:#a5d1ff;--pj-brand:#142d46;--pj-focus:#6cd8c8;--pj-shadow:none;color-scheme:dark}\n*{box-sizing:border-box}body{margin:0;background:var(--pj-bg);color:var(--pj-text);font-family:system-ui,-apple-system,'Segoe UI',sans-serif;line-height:1.55}a{color:var(--pj-link)}.wrap{width:100%;max-width:1440px;margin-inline:auto;padding-inline:clamp(14px,3vw,32px)}main.wrap{padding-block:18px 38px;min-width:0}.mast{background:var(--pj-card);border-bottom:1px solid var(--pj-line)}.mast-inner{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:76px}.brand{display:flex;align-items:center;gap:12px;color:var(--pj-text);text-decoration:none;min-width:0}.brand strong{font-size:clamp(1rem,2.2vw,1.5rem);line-height:1.2;letter-spacing:-.04em}.brand em{font-style:normal;color:var(--pj-link)}.brand-mark{width:48px;height:48px;flex:none}.pj-theme-toggle{flex:none;border:1px solid var(--pj-line);background:var(--pj-soft);color:var(--pj-text);border-radius:9px;padding:9px 12px;min-height:42px;font:inherit;font-size:.83rem;font-weight:650;cursor:pointer}nav{background:var(--pj-brand)}.nav{display:flex;align-items:center;gap:4px;overflow-x:auto;scrollbar-width:thin;flex-wrap:nowrap}.nav a{color:#eaf3ff;padding:13px 11px;border-radius:5px;font-size:.86rem;flex:none;text-decoration:none}.nav a:hover,.nav a[aria-current=page]{background:#ffffff20;color:#fff}.pj-skip{position:absolute;left:14px;top:-100px;background:var(--pj-card);color:var(--pj-text);padding:12px;z-index:2000}.pj-skip:focus{top:10px}\n.searchbar{background:var(--pj-card);border:1px solid var(--pj-line);border-top:4px solid #267b88;border-radius:14px;padding:clamp(14px,2.5vw,25px);margin:8px 0 16px;box-shadow:var(--pj-shadow)}.search-heading{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:16px}.search-heading h1{font-size:clamp(1.35rem,2.7vw,2rem);font-weight:780;letter-spacing:-.04em;color:var(--pj-text)}.search-heading span{font-size:.85rem;color:var(--pj-muted);font-weight:650}.filters{display:grid;grid-template-columns:minmax(180px,2fr) repeat(4,minmax(100px,1fr)) auto;gap:8px;align-items:stretch}.filters input,.filters select,.filters button{width:100%;min-width:0;min-height:46px;font:inherit;font-size:.9rem;border-radius:8px}.filters input,.filters select{background:var(--pj-soft);border:1px solid var(--pj-line);color:var(--pj-text);padding:10px}.filters input::placeholder{color:var(--pj-muted)}.filters button{background:#19599a;color:#fff;border:1px solid #19599a;padding-inline:18px;font-weight:700;cursor:pointer}.pj-filter-tools{display:flex;gap:12px;justify-content:flex-end;align-items:center;flex-wrap:wrap;margin-top:12px;font-size:.85rem;color:var(--pj-muted)}.pj-reset{font:inherit;color:var(--pj-link);background:none;border:0;text-decoration:underline;cursor:pointer;padding:6px}.public-snapshot{color:var(--pj-muted);font-size:.8rem;margin:12px 0 17px}\n.directory-heading{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap;margin:26px 0 12px}.directory-heading h2{color:var(--pj-text);font-weight:760;font-size:1.28rem}.directory-heading span{color:var(--pj-muted);font-size:.83rem}.columns,.primary-columns,.secondary-columns{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;align-items:start}.listing{background:var(--pj-card);border:1px solid var(--pj-line);border-radius:12px;box-shadow:var(--pj-shadow);min-width:0;overflow:hidden}.listing h2{display:flex;align-items:center;gap:9px;padding:12px 14px;color:white;background:#254e7a;font-size:1rem;margin:0}.listing.lane-0 h2{background:#216556}.listing.lane-1 h2{background:#34598b}.listing.lane-2 h2{background:#934c19}.listing.lane-3 h2{background:#186b75}.listing h2 small{margin-left:auto;background:#ffffff25;color:white;border-radius:6px;padding:2px 8px;font-size:.8rem}.lane-icon{display:grid;place-items:center;background:#ffffff25;color:#fff;min-width:28px;height:28px;border-radius:6px;font-weight:750}.listing li{border-bottom:1px solid var(--pj-line)}.listing li a{color:var(--pj-text);padding:13px 30px 13px 15px;min-height:0}.listing li a:hover{background:var(--pj-soft);color:var(--pj-link)}.listing .entry-title{font-size:.92rem;font-weight:660;line-height:1.5}.listing li small,.listing .lane-empty{color:var(--pj-muted)}.listing .lane-empty{padding:15px}.listing .more{color:var(--pj-link);background:var(--pj-soft);font-size:.86rem}.listing .entry-arrow{color:var(--pj-link)}.new-label{background:#d9f6e9;color:#175a40;border-radius:4px;font-weight:800;padding:2px 5px}.urgent{background:var(--pj-card);border:1px solid var(--pj-line);border-left:4px solid #ca8426;border-radius:12px;padding:16px;margin:14px 0}.urgent-head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}.urgent-head h2{color:var(--pj-text);font-size:1.14rem;margin:0}.urgent-head small{color:var(--pj-muted)}.urgent-items{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:12px}.urgent-items a{display:flex;flex-direction:column;gap:6px;text-decoration:none;background:var(--pj-soft);color:var(--pj-text);border:1px solid var(--pj-line);border-radius:9px;padding:13px}.urgent-items a small{color:#865010;font-weight:750}.urgent-items a span{color:var(--pj-link);font-size:.84rem}.posts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.posts>div{min-width:0}.post{display:block;height:100%;background:var(--pj-card);color:var(--pj-text);border:1px solid var(--pj-line);border-radius:11px;padding:15px;text-decoration:none;overflow-wrap:anywhere}.post:hover{border-color:var(--pj-link)}.post h3{color:var(--pj-text);font-size:1rem;line-height:1.45}.post p,.post-bottom{color:var(--pj-muted);font-size:.85rem}.post-bottom{display:flex;gap:8px;flex-wrap:wrap;justify-content:space-between}.post-top{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}.tag{background:var(--pj-soft);color:var(--pj-link);border-radius:5px;padding:3px 7px}.pill.open{color:#145d41;background:#d9f6e9}.pill.closed{color:#902b35;background:#ffe1e1}.pill.update{background:var(--pj-soft);color:var(--pj-link)}\n.article,.detail-article,.official-directory{background:var(--pj-card);color:var(--pj-text);border-color:var(--pj-line)}.detail-article{max-width:1080px;box-shadow:var(--pj-shadow);border-radius:14px}.article-header h1{color:var(--pj-text);font-size:clamp(1.45rem,3.3vw,2.2rem)}.article-meta,.lead,.crumb,.muted,.official-reminder{color:var(--pj-muted)}.article-actions,.actions{display:flex;flex-wrap:wrap;gap:8px}.article-actions a,.actions button{min-height:44px;display:inline-flex;align-items:center;justify-content:center;white-space:normal;text-align:center}.primary-action{background:#185a97!important;color:#fff!important}.secondary{background:var(--pj-soft);color:var(--pj-text);border:1px solid var(--pj-line)}.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(132px,1fr));gap:8px}.facts>div{background:var(--pj-soft);border:1px solid var(--pj-line);min-width:0;overflow-wrap:anywhere}.facts small{color:var(--pj-muted)}.facts strong,.kv dd{color:var(--pj-text)}.section-nav{background:var(--pj-soft);border-color:var(--pj-line)}.section-nav a{color:var(--pj-link)}.detail-section{border-color:var(--pj-line);scroll-margin-top:16px}.detail-section h2{background:var(--pj-soft);color:var(--pj-text);border-left-color:#268c94}.kv>div,.linkrow,.detail-table td,.detail-table th{border-color:var(--pj-line)}.kv dt{color:var(--pj-muted)}.detail-table th,.detail-table tbody tr:nth-child(even){background:var(--pj-soft);color:var(--pj-text)}.linkrow{color:var(--pj-link);overflow-wrap:anywhere}.linkrow span{background:var(--pj-soft);color:var(--pj-link)}.directory-link{background:var(--pj-soft);border-color:var(--pj-line);color:var(--pj-link);overflow-wrap:anywhere}.directory-link small{color:var(--pj-muted)}footer{background:#142c45;color:#dbe8f5}footer a,footer .pj-analytics-manage{color:#e8f1fb}.footer{padding-block:24px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}.footer small{color:#b9cbdb}.pj-analytics-consent{background:var(--pj-card);color:var(--pj-text);border-color:var(--pj-line)}.pj-analytics-consent a{color:var(--pj-link)}.pj-analytics-actions button{background:var(--pj-soft);color:var(--pj-text);border-color:var(--pj-line)}\n:root[data-pj-theme=dark] .urgent-items a small{color:#ffc47c}:root[data-pj-theme=dark] .bihar-alert,:root[data-pj-theme=dark] .bihar-mini{background:#243c3f;color:#b5f0d9;border-color:#406e68}:root[data-pj-theme=dark] .bihar-check{background:#493b23;color:#ffdfa5;border-color:#80653c}:root[data-pj-theme=dark] .notice{background:#493b23;color:#ffdfa5;border-color:#80653c}\n:focus-visible{outline:3px solid var(--pj-focus);outline-offset:3px} [hidden]{display:none!important}\n@media(max-width:1050px){.filters{grid-template-columns:repeat(3,minmax(0,1fr))}.filters input{grid-column:span 2}.posts{grid-template-columns:repeat(2,minmax(0,1fr))}}\n@media(max-width:760px){.columns.secondary-columns{grid-template-columns:repeat(2,minmax(0,1fr))}.columns.primary-columns{grid-template-columns:minmax(0,1fr)}.urgent-items{grid-template-columns:minmax(0,1fr)}.mast-inner{min-height:66px}.nav a{padding:11px 10px}.footer{justify-content:center;text-align:center}.footer>strong{width:100%}}\n@media(max-width:500px){.columns.secondary-columns,.posts{grid-template-columns:minmax(0,1fr)}.filters{grid-template-columns:repeat(2,minmax(0,1fr))}.filters input,.filters button{grid-column:1/-1}.brand-mark{width:38px;height:38px}.brand{gap:8px}.pj-theme-toggle{padding:7px 9px;font-size:.78rem}.detail-article{padding:14px}.facts{grid-template-columns:repeat(2,minmax(0,1fr))}.linkrow{align-items:flex-start}.linkrow span{flex:none}.directory-heading span{font-size:.76rem}}\n"
_V28_JS = "\n;(()=>{\n 'use strict';\n const root=document.documentElement, key='pj-theme-v28';\n const read=()=>{try{return localStorage.getItem(key)}catch{return null}};\n const theme=read()==='dark'?'dark':'light';\n const toggle=document.getElementById('pj-theme-toggle');\n const apply=(value)=>{root.dataset.pjTheme=value;if(toggle){toggle.textContent=value==='dark'?'Light mode':'Dark mode';toggle.setAttribute('aria-pressed',String(value==='dark'))}};\n apply(theme);\n if(toggle){toggle.hidden=false;toggle.addEventListener('click',()=>{const v=root.dataset.pjTheme==='dark'?'light':'dark';apply(v);try{localStorage.setItem(key,v)}catch{}})}\n const form=document.querySelector('form.filters'), results=document.getElementById('public-results');\n if(!form||!results)return;\n const count=document.querySelector('.search-heading span');if(count)count.setAttribute('aria-live','polite');\n const cards=Array.from(results.querySelectorAll('[data-public-card]'));\n const p=new URLSearchParams(location.search), cat=p.get('category')||'';\n document.querySelectorAll('.nav a').forEach(a=>{const u=new URL(a.href,location.href);if(u.pathname==='/'&&(u.searchParams.get('category')||'')===cat)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')});\n const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).filter(x=>x.type!=='literal').reduce((a,x)=>(a[x.type]=x.value,a),{});\n const active=cards.filter(x=>!x.dataset.publicDeadline||x.dataset.publicDeadline>=`${today.year}-${today.month}-${today.day}`);\n const lanes=['Results','Admit Cards','Latest Jobs','Bihar Jobs','Admissions','Answer Keys','Syllabus','Scholarships','Government Schemes'];\n const jobs=x=>['Latest Jobs','Bihar Jobs'].includes(x.dataset.category);\n lanes.forEach((name,i)=>{const el=document.querySelector('.lane-'+i+' h2 small');if(el)el.textContent=active.filter(x=>i===2?jobs(x):i===3?jobs(x)&&x.dataset.state==='Bihar':x.dataset.category===name).length});\n const controls=document.getElementById('pj-filter-tools');if(controls)controls.hidden=false;\n const submit=()=>form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));\n let timer;\n const q=form.elements.namedItem('q');if(q)q.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(submit,180)});\n form.querySelectorAll('select').forEach(el=>el.addEventListener('change',()=>{clearTimeout(timer);submit()}));\n const reset=document.getElementById('pj-reset');if(reset)reset.addEventListener('click',()=>{clearTimeout(timer);for(const name of ['q','category','qualification','state','status']){const el=form.elements.namedItem(name);if(el)el.value=''}submit();if(q)q.focus()});\n form.addEventListener('submit',()=>{const v=form.elements.namedItem('category').value;document.querySelectorAll('.nav a').forEach(a=>{const u=new URL(a.href,location.href);if(u.pathname==='/'&&(u.searchParams.get('category')||'')===v)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')})});\n})();\n"

def enhance(out, posts, app):
    _V28_PREVIOUS_ENHANCE(out, posts, app)
    for path in out.rglob('*.html'):
        page=path.read_text(encoding='utf-8')
        mast='</a></div></header><nav>'
        main='<main class="wrap">'
        if mast not in page or main not in page:raise RuntimeError('V28: unrecognized public layout: '+path.name)
        page=page.replace(mast,'</a><button type="button" id="pj-theme-toggle" class="pj-theme-toggle" aria-pressed="false" hidden>Dark mode</button></div></header><nav>',1)
        page=page.replace('<body>','<body><a class="pj-skip" href="#pj-main">Skip to content</a>',1).replace(main,'<main class="wrap" id="pj-main" tabindex="-1">',1)
        if path.name=='index.html':
            if '</form></section>' not in page or 'id="public-results"' not in page:raise RuntimeError('V28: search template not recognized')
            page=page.replace('</form></section>','</form><div class="pj-filter-tools" id="pj-filter-tools" hidden><span>Search updates as you type</span><button type="button" id="pj-reset" class="pj-reset">Clear filters</button></div></section>',1)
        path.write_text(page,encoding='utf-8')
    with (out/'static/public.css').open('a',encoding='utf-8') as f:f.write(_V28_CSS)
    with (out/'static/public.js').open('a',encoding='utf-8') as f:f.write(_V28_JS)
    print('V28 UI: responsive design, dark mode, live filters and counts',flush=True)
