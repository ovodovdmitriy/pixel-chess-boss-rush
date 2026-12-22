"""Low cardinality metrics; no tokens, login names, game IDs or payloads."""
import os,time
from prometheus_client import Counter,Histogram,Gauge,start_http_server
REQUESTS=Counter('chess_http_requests_total','HTTP requests',['method','route','status'])
LATENCY=Histogram('chess_http_request_duration_seconds','HTTP latency',['route'],buckets=(.005,.01,.025,.05,.1,.25,.5,1,2.5,5,10))
MOVES=Counter('chess_move_attempts_total','Move attempts',['outcome'])
GAMES=Counter('chess_games_created_total','Created games')
AUTH=Counter('chess_auth_attempts_total','Login attempts',['outcome'])
BOT=Counter('chess_bot_move_attempts_total','Stockfish move attempts',['outcome'])
WS=Gauge('chess_websocket_connections','Current websocket sessions')

class MetricsMiddleware:
    def __init__(self,app): self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']=='websocket':
            WS.inc()
            try: return await self.app(scope,receive,send)
            finally: WS.dec()
        if scope['type']!='http': return await self.app(scope,receive,send)
        status=500; start=time.monotonic()
        async def wrapped(message):
            nonlocal status
            if message['type']=='http.response.start': status=message['status']
            await send(message)
        try: return await self.app(scope,receive,wrapped)
        finally:
            # Starlette's route template is bounded; unknown paths share a single label.
            route=getattr(scope.get('route'),'path','unmatched')
            method=scope.get('method','OTHER')
            if method not in ('GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'): method='OTHER'
            REQUESTS.labels(method,route,str(status)).inc()
            LATENCY.labels(route).observe(time.monotonic()-start)
            ok=200<=status<300
            if method=='POST' and route=='/games/{gid}/move': MOVES.labels('accepted' if ok else 'rejected').inc()
            if method=='POST' and route=='/games/bot' and ok: GAMES.inc()
            if method=='POST' and route=='/auth/login': AUTH.labels('success' if ok else 'failed').inc()
            if method=='POST' and route=='/bot-move': BOT.labels('accepted' if ok else 'rejected').inc()

def install(app):
    app.add_middleware(MetricsMiddleware)
    @app.on_event('startup')
    def start_metrics():
        address=os.getenv('CHESS_METRICS_BIND')
        if address: start_http_server(9108,addr=address)
