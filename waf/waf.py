"""Exact rolling 60-second HTTP rate limiter and bounded WSS gateway."""
import asyncio, time, ipaddress
from collections import deque
import os
from prometheus_client import Counter, Histogram, start_http_server
WAF_REQUESTS=Counter("chess_waf_requests_total","WAF HTTP responses",["status"])
WAF_DURATION=Histogram("chess_waf_duration_seconds","WAF HTTP duration")
WAF_LIMIT=Counter("chess_waf_rate_limited_total","Requests blocked by rolling limiter")
from aiohttp import web, ClientSession, ClientTimeout, WSMsgType, ClientError
class RateLimiter:
    def __init__(self, limit=10, window=60, max_ips=10000):
        self.limit=limit; self.window=window; self.max_ips=max_ips; self.buckets={}
    def allow(self, ip, now=None):
        now=time.monotonic() if now is None else now
        if ip not in self.buckets:
            if len(self.buckets)>=self.max_ips:
                for k,v in list(self.buckets.items()):
                    if not v or v[-1]<=now-self.window: del self.buckets[k]
                if len(self.buckets)>=self.max_ips: return False
            self.buckets[ip]=deque()
        q=self.buckets[ip]
        while q and q[0]<=now-self.window: q.popleft()
        if len(q)>=self.limit: return False
        q.append(now); return True
limiter=RateLimiter()
UPSTREAM='http://modsecurity:8080'
HOP={'connection','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','upgrade','content-length','host','sec-websocket-key','sec-websocket-version','sec-websocket-extensions','sec-websocket-protocol'}
def headers(request):
    return {k:v for k,v in request.headers.items() if k.lower() not in HOP} | {'Host':request.host}
async def proxy(request):
    try: ip=str(ipaddress.ip_address(request.headers['X-Real-IP']))
    except (ValueError,KeyError): return web.Response(status=403,text='Untrusted ingress')
    if not limiter.allow(ip):
        WAF_LIMIT.inc(); print('security_event rule=rate_limit status=429',flush=True)
        return web.Response(status=429,text='10 requests per 60 seconds',headers={'Retry-After':'60'})
    session=request.app['client']
    url=UPSTREAM+request.rel_url.raw_path_qs
    if request.headers.get('Upgrade','').lower()=='websocket':
        if request.path!='/api/ws': return web.Response(status=403)
        if request.headers.get('Origin')!='https://'+request.host: return web.Response(status=403)
        try:
            async with session.ws_connect(url,headers=headers(request),max_msg_size=8192,heartbeat=30) as upstream:
                downstream=web.WebSocketResponse(max_msg_size=8192,heartbeat=30)
                await downstream.prepare(request)
                frame_times=deque()
                async def forward(src,dst,limit=False):
                    async for msg in src:
                        if msg.type==WSMsgType.TEXT:
                            if limit:
                                now=time.monotonic()
                                while frame_times and frame_times[0]<=now-60: frame_times.popleft()
                                if len(frame_times)>=120:
                                    await src.close(code=1008,message=b'Frame rate exceeded'); break
                                frame_times.append(now)
                            await dst.send_str(msg.data)
                        elif msg.type==WSMsgType.BINARY:
                            await src.close(code=1003); break
                tasks=[asyncio.create_task(forward(downstream,upstream,True)),asyncio.create_task(forward(upstream,downstream))]
                _,pending=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
                for t in pending: t.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
                await downstream.close()
                return downstream
        except Exception as e:
            print('WSS upstream:',type(e).__name__,flush=True)
            return web.Response(status=503,text='WebSocket unavailable')
    try:
        async with session.request(request.method,url,headers=headers(request),data=await request.read(),allow_redirects=False) as res:
            return web.Response(status=res.status,body=await res.read(),
                                headers={k:v for k,v in res.headers.items() if k.lower() not in HOP})
    except (asyncio.TimeoutError,OSError,ClientError): return web.Response(status=503,text='Service unavailable')
async def setup(app):
    app['client']=ClientSession(timeout=ClientTimeout(total=25),auto_decompress=False)
    yield
    await app['client'].close()
@web.middleware
async def observe(request, handler):
    start=time.monotonic(); status=500
    try:
        response=await handler(request); status=response.status; return response
    except web.HTTPException as exc:
        status=exc.status; raise
    finally:
        WAF_REQUESTS.labels(str(status)).inc(); WAF_DURATION.observe(time.monotonic()-start)
        if status>=500: print(f'service_failure status={status}',flush=True)
app=web.Application(client_max_size=32*1024,middlewares=[observe])
app.cleanup_ctx.append(setup)
app.router.add_route('*','/{tail:.*}',proxy)
if __name__=='__main__':
    start_http_server(9108)
    web.run_app(app,host='0.0.0.0',port=8080,access_log=None)
