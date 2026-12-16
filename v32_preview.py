import os, sqlite3, tempfile
from pathlib import Path
from contextlib import closing
root=Path(__file__).resolve().parent
if not (root/'SCAN_PAUSED').is_file():
    raise SystemExit('Preview requires SCAN_PAUSED; production is not modified.')
with tempfile.TemporaryDirectory(prefix='prabhat-preview-') as td:
    dbpath=Path(td)/'preview.db'
    with closing(sqlite3.connect(str(root/'state.db'))) as a, closing(sqlite3.connect(str(dbpath))) as b:
        a.backup(b)
    os.environ['PORTAL_DB']=str(dbpath)
    import app
    app.init()
    with closing(app.db()) as c:
        before=c.execute('SELECT count(*) FROM posts WHERE '+app.PUBLIC_SQL,(app.today(),)).fetchone()[0]
    ok=app.sources.scan(app.db)
    with closing(app.db()) as c:
        rows=c.execute('SELECT id,title,category,deadline FROM posts WHERE '+app.PUBLIC_SQL+' ORDER BY id',(app.today(),)).fetchall()
    print('V32 PREVIEW:',before,'before;',len(rows),'eligible after test',flush=True)
    for pid,title,cat,deadline in rows:
        print('PREVIEW POST:',pid,cat,deadline or '-',title,flush=True)
    print('Production database and website NOT changed.',flush=True)
    if not ok or not rows:raise SystemExit('PREVIEW FAILED: keep SCAN_PAUSED; review scanner log.')
