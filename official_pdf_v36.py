"""Bounded NTA PDF verification for public release notices; no application guessing."""
import re, subprocess, tempfile, shutil, time
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import urlsplit, urljoin
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError

DATE=r'(?:\d{1,2}[./-]\d{1,2}[./-]20\d{2}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\s+20\d{2})'
def date_value(s):
    s=re.sub(r'(?<=\d)(?:st|nd|rd|th)\b','',s,flags=re.I)
    for fmt in ('%d.%m.%Y','%d/%m/%Y','%d-%m-%Y','%d %B %Y','%d %b %Y'):
        try:return datetime.strptime(s,fmt).date()
        except ValueError:pass
    return None

def release_kind(title):
    if re.search(r'cancel|withdraw|postpon|reschedul|correction|revised|extension|advisory|not eligible|withheld|challenge|objection',title,re.I):return ''
    if re.search(r'\b(?:release|released|display|download(?:ing)?|issuance|issued)\b',title,re.I) and re.search(r'\badmit cards?\b',title,re.I):return 'Admit Cards'
    if re.search(r'\b(?:declaration|declared|release|released|display|publication)\b',title,re.I) and re.search(r'\b(?:results?|score\s*cards?)\b',title,re.I):return 'Results'
    return ''

def words(s):return set(re.findall(r'[a-z0-9]+',s.lower()))-{'nta','reg','the','of','for','and','in','to','a','subject','public','notice','card','cards','release','released','display','download','downloading','examination','exam','result','results','declaration','declared','score','publication','issuance','issued'}

def validate(title,raw,now):
    cat=release_kind(title)
    if not cat:return None,'Not a straightforward release notice'
    raw=raw.replace('\u00a0',' '); compact=' '.join(raw.split())
    header=re.search(r'PUBLIC\s+NOTICE\s*[:\-]?\s*(?:Dated?\s*[:\-]?\s*)?('+DATE+r')\b',compact[:1800],re.I)
    if not header:return None,'No unambiguous PDF notice header date'
    d=date_value(header[1]); today=now.date()
    if not d or not today-timedelta(days=14)<=d<=today:return None,'PDF notice date outside 14-day window'
    subj=re.search(r'\bSubject\s*[:\-]\s*(.{12,400}?)(?=\n\s*\n|\n\s*(?:1\s*[.)]|National Testing Agency|The National Testing Agency|Candidates|The candidates)|\Z)',raw,re.I|re.S)
    if not subj:return None,'PDF subject not independently located'
    subject=' '.join(subj[1].split())
    if release_kind(subject)!=cat:return None,'PDF subject category mismatch'
    a,b=words(title),words(subject)
    if len(a)<2 or not a.issubset(b) or not set(re.findall(r'\b20\d{2}\b',title)).issubset(set(re.findall(r'\b20\d{2}\b',subject))):return None,'PDF subject identity mismatch'
    # A release notice can be listed as a notice, not proof the login link still works.
    return (cat,d.isoformat()),''

def pdf_text(data):
    if not data.startswith(b'%PDF-'):raise ValueError('Not PDF response')
    with tempfile.TemporaryDirectory(prefix='pj36-pdf-') as td:
        p=Path(td)/'notice.pdf';p.write_bytes(data)
        out=subprocess.run(['pdftotext','-f','1','-l','1','-layout',str(p),'-'],capture_output=True,timeout=20,check=True).stdout.decode('utf-8','replace')
        if len(re.findall(r'[A-Za-z]{3,}',out))>=35 and re.search(r'public\s+notice',out,re.I):return out,'text'
        if not shutil.which('tesseract') or not shutil.which('pdftoppm'):raise ValueError('Scanned PDF; OCR tools unavailable')
        prefix=Path(td)/'page'
        subprocess.run(['pdftoppm','-f','1','-l','1','-r','200','-png','-singlefile',str(p),str(prefix)],capture_output=True,timeout=25,check=True)
        raw=subprocess.run(['tesseract',str(prefix)+'.png','stdout','-l','eng','--psm','3'],capture_output=True,timeout=35,check=True).stdout.decode('utf-8','replace')
        return raw,'OCR'

def enrich(name,base,state,posts,reviews,now):
    if name!='NTA':return posts,reviews
    import official_sources as v35
    selected=[]; remaining=[]; seen=set(); budget=12
    rp=RobotFileParser(urljoin(base,'/robots.txt'))
    try:
        try:
            raw,enc,_=v35.get(urljoin(base,'/robots.txt'),300000)
            txt=raw.decode(enc,'replace')
            if '<html' in txt.lower() or '<!doctype' in txt.lower():raise ValueError('Unexpected robots response')
            rp.parse(txt.splitlines())
        except HTTPError as e:
            if e.code!=404:raise
            rp.parse([])
        rate=rp.request_rate(v35.AGENT); delay=max(2,rp.crawl_delay(v35.AGENT) or 0,rate.seconds/max(1,rate.requests) if rate else 0)
        if delay>30:raise ValueError('Crawl delay exceeds preview budget')
    except Exception as e:
        print('V36 PDF ACCESS FAILED:',type(e).__name__,str(e)[:150],flush=True);return posts,reviews
    for r in reviews:
        u=r['url'];title=r['title'];cat=release_kind(title)
        if u in seen or not cat or budget<=0 or v35.hostkey(u)!=v35.hostkey(base) or not urlsplit(u).path.lower().endswith('.pdf'):
            remaining.append(r);continue
        seen.add(u);budget-=1
        try:
            if not rp.can_fetch(v35.AGENT,u):raise ValueError('Robots disallows PDF')
            time.sleep(delay);data,_,final=v35.get(u,8_000_000)
            if final!=u:raise ValueError('PDF redirected; review required')
            raw,method=pdf_text(data); verified,why=validate(title,raw,now)
            if not verified:raise ValueError(why)
            cat,stamp=verified
            p=v35.candidate(name,state,base,title,cat,stamp,u,identity=u,extra=[['Status','Official release notice issued; consult the linked notice for download instructions.']])
            if not p:raise ValueError('Candidate rejected')
            posts.append(p); selected.append(u);print('V36 PDF VERIFIED:',method,stamp,title,flush=True)
        except Exception as e:
            remaining.append(dict(r,reason='V36 PDF: '+str(e)[:180]));print('V36 PDF REVIEW:',title,'|',type(e).__name__,str(e)[:160],flush=True)
    remaining=[r for r in remaining if r['url'] not in selected]
    print('V36 PDF REPORT:',len(selected),'verified releases;',12-budget,'PDFs attempted',flush=True)
    return posts,remaining
