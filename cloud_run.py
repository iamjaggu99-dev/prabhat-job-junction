import os,sys,sqlite3,hashlib,zipfile,json,re,subprocess,shutil
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
os.environ['PORTAL_DB']=str(ROOT/'state.db')
import app,exporter
from html import escape
# V29 visibility diagnostics: read-only, report reasons without changing publication rules.
def visibility_report(c,today):
    cats={'Latest Jobs','Bihar Jobs','Admissions','Scholarships','Government Schemes'}
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    def ids(table,col='post_id'):
        return {r[0] for r in c.execute(f'SELECT {col} FROM {table}')} if table in tables else set()
    auto=ids('auto_fact_posts'); dup=ids('duplicate_posts_v4'); hold=ids('quality_hold_v10'); hidden=ids('cloud_hidden','id')
    checked=dict(c.execute('SELECT post_id,checked FROM v12_verified')) if 'v12_verified' in tables else {}
    now=float(c.execute("SELECT strftime('%s','now')").fetchone()[0]); old=(__import__('datetime').date.fromisoformat(today)-__import__('datetime').timedelta(days=90)).isoformat()
    counts={}; excluded=[]
    for pid,title,cat,deadline,created,published,demo in c.execute('SELECT id,title,category,deadline,created,published,demo FROM posts ORDER BY id'):
        if demo:reason='demo'
        elif not published:reason='draft'
        elif pid in hidden:reason='manually hidden'
        elif pid in dup:reason='duplicate'
        elif pid in hold:reason='date conflict / quality hold'
        elif cat in cats and (not deadline or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',deadline) or deadline<today):reason='expired or missing deadline'
        elif cat not in cats and (not created or created[:10]<old):reason='old update'
        elif pid in auto and pid not in checked:reason='verification absent / revoked'
        elif pid in auto and checked[pid]<now-86400:reason='verification older than 24h'
        else:reason='visible candidate'
        counts[reason]=counts.get(reason,0)+1
        if reason!='visible candidate':excluded.append((pid,reason,str(title).replace('\n',' ')[:180]))
    print('V29 VISIBILITY COUNTS:',json.dumps(counts,ensure_ascii=True),flush=True)
    for pid,reason,title in excluded:print(f'V29 HIDDEN: #{pid} | {reason} | {title}',flush=True)

app.init()
mode=os.environ.get('ADMIN_ACTION','scan') or 'scan'
if mode not in {'scan','hide','restore','list','deploy'}:raise SystemExit('Invalid action')
# V31 clean reset: pause scans, allow explicit deploy/list
if mode=='scan' and (ROOT/'SCAN_PAUSED').is_file():
    print('V31 SCAN PAUSED: clean restart pending; no import or deployment.',flush=True)
    sys.exit(0)
with closing(app.db()) as c:
    c.execute('CREATE TABLE IF NOT EXISTS cloud_hidden(id INTEGER PRIMARY KEY)');c.commit()
    if mode in ('hide','restore'):
        pid=int(os.environ.get('POST_ID',''))
        if not c.execute('SELECT 1 FROM posts WHERE id=?',(pid,)).fetchone():raise SystemExit('Unknown post ID')
        if mode=='hide':c.execute('INSERT OR IGNORE INTO cloud_hidden VALUES(?)',(pid,))
        else:c.execute('DELETE FROM cloud_hidden WHERE id=?',(pid,))
        c.commit()
scan_ok=app.sources.scan(app.db) if mode=='scan' else True
# A hidden post stays hidden even when its source is refreshed. Keep importer signatures unchanged.
app.PUBLIC_SQL += ' AND id NOT IN (SELECT id FROM cloud_hidden)'
with closing(app.db()) as c:
    rows=c.execute('SELECT id,title,category,deadline FROM posts WHERE '+app.PUBLIC_SQL+' ORDER BY id DESC',(app.today(),)).fetchall()
    hidden=c.execute('SELECT p.id,p.title FROM cloud_hidden h JOIN posts p ON h.id=p.id ORDER BY p.id DESC').fetchall()
    status=c.execute('SELECT checked,message FROM source_status ORDER BY checked DESC LIMIT 1').fetchone()
    count=len(rows)
    def clean(s):return str(s or '').replace('|','\\|').replace('\n',' ').replace('<','&lt;').replace('>','&gt;')
    summary=['# Online management — PRABHAT JOB JUNCTION',f'Public updates: **{count}**',f'Action: {mode}', '', '| ID | Title | Category | Deadline |','|---:|---|---|---|']
    summary += ['| '+ ' | '.join(clean(x) for x in r)+' |' for r in rows[:500]]
    summary += ['','## Manually hidden posts']+[f'- {r[0]}: {clean(r[1])}' for r in hidden]
    if status:summary += ['','## Scanner status',clean(status[0])+' — '+clean(status[1])]
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f:f.write('\n'.join(summary)+'\n')
    print('Visible posts:',count)
    visibility_report(c,app.today())
    if status: print('SOURCE STATUS:',status[0],status[1],flush=True)
if mode=='list':sys.exit(0)
if not scan_ok:raise SystemExit('SOURCE SCAN FAILED: existing live deployment preserved; see SCAN REPORT above')
if not count:
    with closing(app.db()) as c:
        # Permit a genuinely empty site after expiry or explicit moderation. Don't replace it if
        # the only reason for zero is a failed verification of otherwise eligible records.
        remaining=c.execute("SELECT count(*) FROM posts WHERE published=1 AND demo=0 AND id NOT IN (SELECT id FROM cloud_hidden) AND CASE WHEN category IN ('Latest Jobs','Bihar Jobs','Admissions','Scholarships','Government Schemes') THEN COALESCE(deadline,'')<>'' AND date(deadline)>=? ELSE date(created)>=date('now','+5 hours','+30 minutes','-90 days') END",(app.today(),)).fetchone()[0]
    if remaining:raise SystemExit('Zero verified posts: deployment stopped to protect existing website. Review scan.')
    os.environ['ALLOW_EMPTY_EXPORT']='1' 
archive=ROOT/'public.zip';exporter.make(ROOT,archive)
public=ROOT/'public'
if public.exists():shutil.rmtree(public)
public.mkdir()
hash_=hashlib.sha256()
with zipfile.ZipFile(archive) as z:
    for name in sorted(z.namelist()):
        if not re.fullmatch(r'(?:index|about|contact|official-portals|404|privacy|terms)\.html|post/\d+\.html|static/(?:style\.css|bihar-v16\.css|v21\.css|app\.js|public\.js|public\.css|logo\.svg)|robots\.txt|sitemap\.xml|_headers',name):raise RuntimeError('Unexpected export file '+name)
        data=z.read(name);dest=public/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        if name=='index.html':data=re.sub(rb'Last published snapshot: [^<]+',b'Last published snapshot',data)
        hash_.update(name.encode()+b'\0'+hashlib.sha256(data).digest())
# Record only on deployment success in the workflow.
(ROOT/'new.sha256').write_text(hash_.hexdigest())
old=(ROOT/'deployed.sha256').read_text().strip() if (ROOT/'deployed.sha256').exists() else ''
if os.environ.get('GITHUB_OUTPUT'):
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('changed='+str(mode=='deploy' or old!=hash_.hexdigest()).lower()+'\n')
print('Export ready:',count,'posts')
