"""HTTP/WSS gateway integration test with mock upstream; no ModSecurity container."""
import asyncio,pathlib,sys
from aiohttp import web, ClientSession
from aiohttp.test_utils import TestServer
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'waf'))
import waf
async def go():
    upstream=web.Application()
    async def hello(req): return web.json_response({'ok':True})
    async def echo(req):
        ws=web.WebSocketResponse();await ws.prepare(req)
        async for message in ws: await ws.send_str(message.data)
        return ws
    upstream.router.add_get('/api/hello',hello);upstream.router.add_get('/api/ws',echo)
    async with TestServer(upstream) as target:
        waf.UPSTREAM=str(target.make_url('/')).rstrip('/')
        async with TestServer(waf.app) as gateway:
            async with ClientSession() as c:
                url=str(gateway.make_url('/api/hello'))
                async with c.get(url) as r: assert r.status==403
                for _ in range(10):
                    async with c.get(url,headers={'X-Real-IP':'192.0.2.1'}) as r: assert r.status==200
                async with c.get(url,headers={'X-Real-IP':'192.0.2.1'}) as r: assert r.status==429
                host=gateway.make_url('/').authority
                async with c.ws_connect(gateway.make_url('/api/ws'),headers={'X-Real-IP':'192.0.2.2','Origin':'https://'+host}) as ws:
                    await ws.send_str('test')
                    assert (await ws.receive()).data=='test'
    print('PASS: HTTP proxy, missing trusted IP denied, ten accepted, 11th denied, WSS proxy roundtrip')
asyncio.run(go())
