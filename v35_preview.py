"""Test official scanner without changing production database or hosting."""
import os, sqlite3, tempfile, sys, shutil
from pathlib import Path
from contextlib import closing
root=Path(__file__).resolve().parent
if not (root/'SCAN_PAUSED').is_file():raise SystemExit('Preview requires SCAN_PAUSED')
# Child process owns all SQLite handles; parent cleans up after it exits (Windows safe).
if len(sys.argv)==1:
    import subprocess
    with tempfile.TemporaryDirectory(prefix='prabhat-v35-',ignore_cleanup_errors=True) as td:
        db=Path(td)/'preview.db'
        with closing(sqlite3.connect((root/'state.db').as_uri()+'?mode=ro',uri=True)) as a, closing(sqlite3.connect(db)) as b:a.backup(b)
        rc=subprocess.call([sys.executable,str(Path(__file__).resolve()),str(db)],cwd=root)
    print('Production database and website NOT changed.',flush=True)
    raise SystemExit(rc)
else:
    os.environ['PORTAL_DB']=sys.argv[1]
    import app, official_sources
    app.init()
    ok=official_sources.scan(app.db,preview=True)
    with closing(app.db()) as c:
        rows=c.execute('SELECT id,title,category,deadline FROM posts WHERE '+app.PUBLIC_SQL+' ORDER BY id',(app.today(),)).fetchall()
    for pid,title,cat,deadline in rows:print('PREVIEW POST:',pid,cat,deadline or '-',title,flush=True)
    print('V35 PREVIEW:',len(rows),'eligible posts',flush=True)
    if not ok or not rows:raise SystemExit('PREVIEW: no verified public posts; keep production paused')
