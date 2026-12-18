#!/usr/bin/env python3
"""Render checked-in Mermaid sources locally with a pinned browser bundle.

Run through make diagrams so Chrome runs outside the editor's resource group.
No external diagram-rendering service, npm installation or browser download.
"""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
VERSION='10.9.3'
BUNDLE_SHA256='5a8ec91820bd55afef049068489369910e5d6ce70c8103952f27e29d3e76e8bc'
BUNDLE_URL=f'https://cdn.jsdelivr.net/npm/mermaid@{VERSION}/dist/mermaid.min.js'


def bundle():
    path=ROOT/'.local/diagrams'/f'mermaid-{VERSION}.min.js'
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        with urllib.request.urlopen(BUNDLE_URL,timeout=30) as response:data=response.read()
        if hashlib.sha256(data).hexdigest()!=BUNDLE_SHA256:
            raise RuntimeError('Mermaid bundle checksum mismatch')
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=BUNDLE_SHA256:
        raise RuntimeError('Cached Mermaid bundle checksum mismatch')
    return path


def browser(selected=None):
    selected=selected or os.environ.get('MERMAID_BROWSER')
    if selected:
        found=shutil.which(selected)
        if not found:raise RuntimeError('MERMAID_BROWSER executable not found')
        return found
    for name in ['google-chrome','chromium','chromium-browser','brave-browser']:
        if found:=shutil.which(name):return found
    raise RuntimeError('Install Chrome/Chromium or set MERMAID_BROWSER; no browser is downloaded automatically')


def command(executable,profile,*args):
    argv=[executable,'--headless=new','--disable-gpu','--no-first-run',
          '--no-default-browser-check','--disable-extensions','--disable-background-networking',
          '--user-data-dir='+str(profile),*args]
    process=subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
    try:
        out,err=process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid,signal.SIGKILL)
        process.communicate()
        raise RuntimeError('Diagram browser timed out') from None
    if process.returncode:
        raise RuntimeError('Headless browser failed; sandbox remains enabled. Exit code '+str(process.returncode))
    return out


def render(source,executable,javascript,validate=False):
    with tempfile.TemporaryDirectory(prefix='whisrs-ibus-diagram-') as name:
        directory=Path(name)
        page=directory/'render.html'
        code=json.dumps(source.read_text()).replace('</','<\\/')
        options={'startOnLoad':False,'securityLevel':'strict','theme':'base',
          'themeVariables':{'fontFamily':'Arial, sans-serif','primaryColor':'#eaf2ff',
              'primaryTextColor':'#142c52','primaryBorderColor':'#4b78bb',
              'lineColor':'#58728d','edgeLabelBackground':'#ffffff','actorBkg':'#eaf2ff','actorBorder':'#4b78bb',
              'actorTextColor':'#142c52','signalColor':'#24456b','signalTextColor':'#142c52',
              'noteBkgColor':'#fff2d6','noteBorderColor':'#d9af58','noteTextColor':'#443a24'},
          'sequence':{'wrap':True,'actorMargin':55,'messageMargin':32,'noteMargin':14,
                      'diagramMarginX':24,'diagramMarginY':24,'useMaxWidth':False}}
        page.write_text('''<!doctype html><meta charset="utf-8"><style>body{margin:0;background:white}</style>
<script src="'''+javascript.as_uri()+'''"></script><div id="diagram"></div><pre id="payload" hidden></pre>
<script>
mermaid.initialize('''+json.dumps(options)+''');
mermaid.render('whisrsDiagram','''+code+''').then(result=>{
 const host=document.getElementById('diagram');host.innerHTML=result.svg;
 const svg=host.querySelector('svg');const box=svg.viewBox.baseVal;
 const width=Math.ceil(box.width);const height=Math.ceil(box.height);
 svg.removeAttribute('style');svg.setAttribute('width',width);svg.setAttribute('height',height);
 document.getElementById('payload').textContent=JSON.stringify({svg:new XMLSerializer().serializeToString(svg),width,height});
}).catch(error=>{document.getElementById('payload').textContent=JSON.stringify({error:String(error)});});
</script>''')
        dom=command(executable,directory/'profile','--dump-dom','--virtual-time-budget=10000',page.as_uri())
        match=re.search(r'<pre id="payload"[^>]*>(.*?)</pre>',dom,re.S)
        if not match or not match[1]:raise RuntimeError('Mermaid did not return a rendering result')
        result=json.loads(html.unescape(match[1]))
        if result.get('error'):raise RuntimeError(source.name+': '+result['error'])
        if validate:
            print('Valid Mermaid:',source.name)
            return
        width,height=result['width'],result['height']
        if not 0<width<=4096 or not 0<height<=4096:raise RuntimeError('Diagram viewport exceeds the supported bounds')
        svg=source.with_suffix('.svg')
        png=source.with_suffix('.png')
        svg.write_text(result['svg']+'\n')
        screenshot=directory/'image.html'
        screenshot.write_text('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:white;overflow:hidden}svg{display:block}</style>'+result['svg'])
        # Large 2x framebuffers can exceed the bounded browser service.
        # Preserve logical dimensions and vector SVG; cap PNG pixel scaling.
        scale=2 if width*height<=4_000_000 else 1
        command(executable,directory/'profile','--screenshot='+str(png),f'--window-size={width},{height}',
                '--force-device-scale-factor='+str(scale),'--virtual-time-budget=1500',screenshot.as_uri())
        if not png.exists():raise RuntimeError('Browser did not create the PNG image')
        print(f'Rendered {source.name}: SVG and PNG ({width} x {height} logical pixels; PNG scale {scale}x)')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--validate',type=Path,help='Parse one source without writing images')
    parser.add_argument('--browser',help='Path/name of an already-installed Chrome-compatible browser')
    args=parser.parse_args()
    if not os.environ.get('INVOCATION_ID') or 'whisrs-ibus-diagrams' not in Path('/proc/self/cgroup').read_text():
        raise SystemExit('Run make diagrams or make diagrams-validate SOURCE=path inside a separate bounded user service')
    executable=browser(args.browser)
    javascript=bundle()
    sources=[args.validate.resolve()] if args.validate else sorted((ROOT/'docs/diagrams').glob('*.mmd'))
    if not sources:raise SystemExit('No Mermaid sources found')
    for source in sources:render(source,executable,javascript,validate=bool(args.validate))


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError) as error:raise SystemExit(str(error)) from None
