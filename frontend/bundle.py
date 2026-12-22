from pathlib import Path
import base64, json, hashlib, sys
root=Path(__file__).parent/'static'
html=(root/'index.html').read_text()
css=(root/'style.css').read_text()
pieces={}
for f in (root/'pieces').glob('*.svg'):
    name=f.stem
    pieces[name[1] if name[0]=='w' else name[1].lower()]='data:image/svg+xml;base64,'+base64.b64encode(f.read_bytes()).decode()
assert len(pieces)==12
script='const PIECES='+json.dumps(pieces,separators=(',',':'))+';\n'+(root/'app.js').read_text()
def digest(s): return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
csp=f"default-src 'none'; script-src 'sha256-{digest(script)}'; style-src 'sha256-{digest(css)}'; img-src data:; connect-src 'self' wss:; base-uri 'none'; form-action 'none'"
html=html.replace('<!-- CSP -->',f'<meta http-equiv="Content-Security-Policy" content="{csp}">').replace('/* STYLE */',css).replace('/* PIECES */\n/* SCRIPT */',script)
out=Path(sys.argv[1] if len(sys.argv)>1 else '/out')
out.mkdir(parents=True,exist_ok=True)
(out/'index.html').write_text(html)
