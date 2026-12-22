import http.server,ssl,threading,os,json,datetime,tempfile,pathlib,subprocess,sys
from playwright.sync_api import sync_playwright
root=pathlib.Path(__file__).resolve().parents[1]
tmp=tempfile.TemporaryDirectory()
path=pathlib.Path(tmp.name)
subprocess.run([sys.executable,str(root/'frontend/bundle.py'),str(path/'ui')],check=True)
subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-keyout',str(path/'key.pem'),'-out',str(path/'cert.pem')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
previews=pathlib.Path(os.environ.get('CHESS_PREVIEW_DIR',str(path/'previews'))).resolve();previews.mkdir(parents=True,exist_ok=True)
os.chdir(path/'ui')
class Server(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers['content-length']))
        self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{"access_token":"fake"}')
srv=http.server.ThreadingHTTPServer(('127.0.0.1',9453),Server)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(str(path/'cert.pem'),str(path/'key.pem'))
srv.socket=ctx.wrap_socket(srv.socket,server_side=True)
threading.Thread(target=srv.serve_forever,daemon=True).start()
start='rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
gid='3eacd055-f229-40cf-98df-5d156ae2372b'
game={'id':gid,'fen':start,'moves':[],'san':[],'status':'ongoing','result':None,'version':0,'bot_elo':1000,'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'finished_at':None,'turn':'white','check':None,'legal_moves_uci':['e2e4','d2d4']}
def ws_handler(ws):
    def recv(raw):
        m=json.loads(raw); path=m['path']; data={}
        if path=='/me':data={'id':1,'username':'student','role':'player'}
        elif path in ['/games/active','/speedrun/progress']:data=[]
        elif path=='/games/bot':data=game
        elif path.endswith('/move'):
            if m['body']['version']==0:
                assert m['body']['move']=='e2e4'
                data=game|{'fen':'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2','moves':['e2e4','e7e5'],'san':['e4','e5'],'version':1,'legal_moves_uci':['g1f3']}
            else:
                assert m['body']['move']=='g1f3' and m['body']['version']==1
                data=game|{'fen':'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3','moves':['e2e4','e7e5','g1f3','b8c6'],'san':['e4','e5','Nf3','Nc6'],'version':2,'legal_moves_uci':['f1c4']}
        elif path.endswith('/resign'):data=game|{'status':'resigned','result':'0-1'}
        ws.send(json.dumps({'id':m['id'],'status':200,'data':data}))
    ws.on_message(recv)
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'),args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1366,'height':1000},ignore_https_errors=True)
    errors=[];page.on('pageerror',lambda e: errors.append(str(e)));page.on('console',lambda m: errors.append(m.text) if m.type=='error' else None)
    page.add_init_script('''window.testMoves=[];const original=Element.prototype.animate;Element.prototype.animate=function(frames,options){if(this.closest('#board'))window.testMoves.push(this.closest('.square').dataset.square);return original.call(this,frames,options);};''')
    page.route_web_socket('wss://127.0.0.1:9453/api/ws',ws_handler)
    page.goto('https://127.0.0.1:9453/')
    page.locator('#preview-board img').first.wait_for()
    assert page.locator('#preview-board img').count()==32
    page.screenshot(path=str(previews/'login.png'))
    page.locator('#username').fill('student');page.locator('#password').fill('password123');page.locator('#btn-login').click()
    page.locator('#boss-select').wait_for()
    page.screenshot(path=str(previews/'lobby.png'))
    page.get_by_role('button',name='Играть').nth(1).click()
    page.locator('#game-screen').wait_for()
    assert page.locator('#board img').count()==32
    page.locator('#board [data-square=e2]').click()
    assert 'legal' in page.locator('#board [data-square=e4]').get_attribute('class')
    page.locator('#board [data-square=e4]').click()
    page.locator('#history').get_by_text('e5',exact=True).wait_for()
    assert page.locator('#board [data-square=e4] img').count()==1
    page.wait_for_function('window.testMoves.includes("e4") && window.testMoves.includes("e5")')
    page.wait_for_function('!document.querySelector("#btn-flip").disabled')
    assert page.locator('#board [data-square=e5] img').count()==1
    assert page.locator('#board [data-square=e2] img').count()==0
    source=page.locator('#board [data-square=g1]').bounding_box()
    target=page.locator('#board [data-square=f3]').bounding_box()
    page.mouse.move(source['x']+source['width']/2,source['y']+source['height']/2)
    page.mouse.down()
    page.mouse.move(target['x']+target['width']/2,target['y']+target['height']/2,steps=8)
    page.locator('.drag-ghost').wait_for()
    page.mouse.up()
    page.locator('#history').get_by_text('Nc6',exact=True).wait_for()
    page.wait_for_function('window.testMoves.includes("c6") && !document.querySelector("#btn-flip").disabled')
    assert page.locator('#board [data-square=f3] img').count()==1
    assert page.locator('.drag-ghost').count()==0
    page.screenshot(path=str(previews/'game.png'))
    page.locator('#btn-flip').click();assert page.locator('#board .square').first.get_attribute('data-square')=='h1'
    page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(previews/'mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not errors,errors
    print('Browser smoke: login, lobby, chess SVGs, legal highlighting, move, history, flip, mobile, CSP — PASS')
    browser.close()
