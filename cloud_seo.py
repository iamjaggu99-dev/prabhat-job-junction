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
