#!/usr/bin/env python3
"""Create a deterministic source archive from a clean, tagged commit; no push."""
import gzip
import hashlib
from pathlib import Path
import subprocess
from whisrs_ibus import __version__

root=Path(__file__).resolve().parents[1]
def git(*args):return subprocess.check_output(['git',*args],cwd=root)
if git('status','--porcelain').strip():raise SystemExit('Commit/review the source first; release requires a clean working tree')
tag='v'+__version__
if git('rev-parse',tag+'^{commit}').strip()!=git('rev-parse','HEAD').strip():raise SystemExit('Release tag must point at HEAD')
archive=root/'dist'/('whisrs-ibus-'+__version__+'.tar.gz')
archive.parent.mkdir(exist_ok=True)
raw=git('archive','--format=tar','--prefix=whisrs-ibus-'+__version__+'/',tag)
with archive.open('wb') as stream:
    with gzip.GzipFile(filename='',fileobj=stream,mode='wb',mtime=0) as compressed:compressed.write(raw)
checksum=hashlib.sha256(archive.read_bytes()).hexdigest()
(archive.parent/'SHA256SUMS').write_text(checksum+'  '+archive.name+'\n')
print(checksum+'  '+archive.name)
