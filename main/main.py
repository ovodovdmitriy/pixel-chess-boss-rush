import os, json, uuid, re, time
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Literal
import chess, httpx, redis, jwt
from fastapi import FastAPI, HTTPException, Depends, WebSocket, WebSocketDisconnect
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker
from auth import hash_password, verify_password

def secret(name): return Path(os.environ.get('CHESS_SECRETS_DIR','/run/chess-secrets'),name).read_text().strip()
db_engine = create_engine(f"postgresql://chess:{secret('app_pw')}@data-proxy:5432/chess",
                          pool_pre_ping=True, pool_size=5, max_overflow=5, connect_args={'connect_timeout': 3})
Session = sessionmaker(bind=db_engine)
cache = redis.Redis(host='redis', password=secret('redis_pw'), decode_responses=True, socket_timeout=.5)
client = httpx.Client(timeout=5,trust_env=False)
app = FastAPI(title='Chess Boss Rush', docs_url=None, redoc_url=None)
oauth = OAuth2PasswordBearer(tokenUrl='/auth/login')
ELOS = (500,1000,1500,2000,2500)
NODE = os.getenv('HOSTNAME','local')

def db():
    with Session() as session: yield session

@app.exception_handler(OperationalError)
async def unavailable(request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse({'detail':'База временно недоступна. Повторите запрос.'}, status_code=503)

def user(token=Depends(oauth), s=Depends(db)):
    try:
        claims = jwt.decode(token, secret('jwt'), algorithms=['HS256'], audience='chess', options={'require':['exp','sub','aud']})
        uid = int(claims['sub'])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401,'Сессия истекла')
    row = s.execute(text('SELECT id,username,role FROM users WHERE id=:u'),{'u':uid}).mappings().first()
    if not row: raise HTTPException(401,'Пользователь не найден')
    return dict(row)

def player(u=Depends(user)):
    if u['role'] not in ('admin','player'): raise HTTPException(403,'Недостаточно прав')
    return u

def admin(u=Depends(user)):
    if u['role'] != 'admin': raise HTTPException(403,'Требуются права администратора')
    return u

class Register(BaseModel):
    username: str = Field(pattern=r'^[A-Za-z0-9_]{3,32}$')
    password: str = Field(min_length=8,max_length=128)
class NewGame(BaseModel):
    elo: Literal[500,1000,1500,2000,2500]
class Move(BaseModel):
    move: str = Field(pattern=r'^[a-h][1-8][a-h][1-8][qrbn]?$')
    version: int = Field(ge=0)
class Role(BaseModel):
    role: Literal['player','viewer','admin']

def event(s, kind, payload):
    eid = str(uuid.uuid4())
    s.execute(text('INSERT INTO outbox(id,event) VALUES(:i, CAST(:e AS jsonb))'),
              {'i':eid, 'e':json.dumps({'id':eid,'type':kind,'payload':payload})})

def board_for(moves):
    board=chess.Board()
    san=[]
    for move in moves:
        m=chess.Move.from_uci(move)
        san.append(board.san(m)); board.push(m)
    return board,san

def state(row):
    board,san=board_for(row['moves'])
    return {'id':str(row['id']), 'fen':board.fen(),'moves':row['moves'],'san':san,
            'status':row['status'],'result':row['result'],'version':row['version'],
            'bot_elo':row['bot_elo'],'started_at':row['started_at'].isoformat(),
            'finished_at':row['finished_at'].isoformat() if row['finished_at'] else None,
            'turn':'white' if board.turn else 'black',
            'check':chess.square_name(board.king(board.turn)) if board.is_check() else None,
            'legal_moves_uci':[m.uci() for m in board.legal_moves] if row['status']=='ongoing' else []}

def game(s, gid, u, lock=False):
    row=s.execute(text('SELECT * FROM games WHERE id=:i AND user_id=:u'+(' FOR UPDATE' if lock else '')),
                  {'i':str(gid),'u':u['id']}).mappings().first()
    if not row: raise HTTPException(404,'Партия не найдена')
    return dict(row)

def cached(row):
    key=f"game:{row['id']}:{row['version']}"
    try:
        found=cache.get(key)
        if found: return json.loads(found)
    except (redis.RedisError,ValueError): pass
    value=state(row)
    try: cache.setex(key,3600,json.dumps(value))
    except redis.RedisError: pass
    return value

@app.get('/hello')
def hello(): return {'message':'hello-world','node':NODE}
@app.get('/health')
def health(): return {'status':'ok','node':NODE}
@app.get('/ready')
def ready(s=Depends(db)):
    s.execute(text('SELECT 1'))
    return {'status':'ok','node':NODE}
@app.post('/auth/register',status_code=201)
def register(req:Register,s=Depends(db)):
    try:
        s.execute(text('INSERT INTO users(username,password_hash) VALUES(:u,:p)'),{'u':req.username,'p':hash_password(req.password)})
        s.commit()
    except IntegrityError: raise HTTPException(409,'Логин занят')
    return {'ok':True}
@app.post('/auth/login')
def login(form:OAuth2PasswordRequestForm=Depends(),s=Depends(db)):
    row=s.execute(text('SELECT id,password_hash FROM users WHERE username=:u'),{'u':form.username}).first()
    if not row or not verify_password(form.password,row[1]): raise HTTPException(401,'Неверный логин или пароль')
    return {'access_token':jwt.encode({'sub':str(row[0]),'aud':'chess','exp':datetime.now(timezone.utc)+timedelta(hours=2)},secret('jwt'),algorithm='HS256'),'token_type':'bearer'}
@app.get('/me')
def me(u=Depends(user)): return u
@app.get('/admin/users')
def users(u=Depends(admin),s=Depends(db)):
    return [dict(r) for r in s.execute(text('SELECT id,username,role FROM users ORDER BY id')).mappings()]
@app.patch('/admin/users/{uid}')
def set_role(uid:int,req:Role,u=Depends(admin),s=Depends(db)):
    if uid==u['id']: raise HTTPException(400,'Нельзя сменить собственную роль')
    if not s.execute(text('UPDATE users SET role=:r WHERE id=:i RETURNING id'),{'r':req.role,'i':uid}).first(): raise HTTPException(404,'Пользователь не найден')
    event(s,'role_changed',{'actor':u['id'],'user':uid,'role':req.role}); s.commit()
    return {'ok':True}
@app.post('/games/bot',status_code=201)
def create(req:NewGame,u=Depends(player),s=Depends(db)):
    gid=str(uuid.uuid4())
    row=s.execute(text('INSERT INTO games(id,user_id,bot_elo,fen) VALUES(:i,:u,:e,:f) RETURNING *'),
                  {'i':gid,'u':u['id'],'e':req.elo,'f':chess.STARTING_FEN}).mappings().one()
    event(s,'game_started',{'game_id':gid,'user_id':u['id']}); s.commit()
    return cached(dict(row))
@app.get('/games/active')
def active(u=Depends(user),s=Depends(db)):
    return [{'id':str(r['id']),'bot_elo':r['bot_elo'],'moves_count':len(r['moves']),'started_at':r['started_at'].isoformat()}
            for r in s.execute(text("SELECT * FROM games WHERE user_id=:u AND status='ongoing' ORDER BY started_at DESC LIMIT 100"),{'u':u['id']}).mappings()]
@app.get('/games/{gid}')
def get(gid:uuid.UUID,u=Depends(user),s=Depends(db)): return cached(game(s,gid,u))
@app.post('/games/{gid}/move')
def move(gid:uuid.UUID,req:Move,u=Depends(player),s=Depends(db)):
    row=game(s,gid,u,True)
    if row['version']!=req.version: raise HTTPException(409,'Позиция уже изменилась')
    if row['status']!='ongoing': raise HTTPException(409,'Партия завершена')
    board,_=board_for(row['moves'])
    m=chess.Move.from_uci(req.move)
    if board.turn!=chess.WHITE or m not in board.legal_moves: raise HTTPException(400,'Недопустимый ход')
    board.push(m)
    if not board.is_game_over(claim_draw=True):
        try:
            response=client.post('http://engine:8001/bot-move',json={'fen':board.fen(),'elo':row['bot_elo']})
            response.raise_for_status()
            bot=chess.Move.from_uci(response.json()['move_uci'])
            if bot not in board.legal_moves: raise ValueError('illegal bot move')
            board.push(bot)
        except (httpx.HTTPError,ValueError,KeyError):
            raise HTTPException(503,'Движок недоступен. Ход не сохранён.')
    outcome=board.outcome(claim_draw=True)
    status='ongoing' if not outcome else ('checkmate' if board.is_checkmate() else 'stalemate' if board.is_stalemate() else 'draw')
    result=outcome.result() if outcome else None
    row=dict(s.execute(text("""UPDATE games SET fen=:f,moves=:m,status=:s,result=:r,version=version+1,
      finished_at=CASE WHEN :r IS NULL THEN NULL ELSE now() END WHERE id=:i RETURNING *"""),
      {'f':board.fen(),'m':[m.uci() for m in board.move_stack],'s':status,'r':result,'i':str(gid)}).mappings().one())
    if result=='1-0':
        elapsed=int((row['finished_at']-row['started_at']).total_seconds()*1000)
        s.execute(text("""INSERT INTO speedrun_progress VALUES(:u,:e,:t,now()) ON CONFLICT(user_id,bot_elo)
        DO UPDATE SET best_time_ms=EXCLUDED.best_time_ms,completed_at=now()
        WHERE speedrun_progress.best_time_ms>EXCLUDED.best_time_ms"""),{'u':u['id'],'e':row['bot_elo'],'t':elapsed})
    event(s,'move_made',{'game_id':str(gid),'version':row['version'],'result':result}); s.commit()
    return cached(row)
@app.post('/games/{gid}/resign')
def resign(gid:uuid.UUID,u=Depends(player),s=Depends(db)):
    row=game(s,gid,u,True)
    if row['status']!='ongoing': raise HTTPException(409,'Партия завершена')
    row=dict(s.execute(text("UPDATE games SET status='resigned',result='0-1',finished_at=now(),version=version+1 WHERE id=:i RETURNING *"),{'i':str(gid)}).mappings().one())
    event(s,'game_resigned',{'game_id':str(gid)}); s.commit()
    return cached(row)
@app.delete('/games/{gid}')
def delete(gid:uuid.UUID,u=Depends(player),s=Depends(db)):
    game(s,gid,u,True)
    s.execute(text('DELETE FROM games WHERE id=:i'),{'i':str(gid)})
    event(s,'game_deleted',{'game_id':str(gid)}); s.commit()
    return {'ok':True}
@app.get('/speedrun/progress')
def records(u=Depends(user),s=Depends(db)):
    return [dict(r) for r in s.execute(text('SELECT bot_elo AS elo,best_time_ms,completed_at FROM speedrun_progress WHERE user_id=:u ORDER BY bot_elo'),{'u':u['id']}).mappings()]

# Одно WSS-соединение для интерактивной игры: только явно перечисленные REST-операции.
RPC = {'GET':r'/me|/games/active|/games/[0-9a-f-]{36}|/speedrun/progress|/admin/users',
       'POST':r'/games/bot|/games/[0-9a-f-]{36}/(move|resign)',
       'DELETE':r'/games/[0-9a-f-]{36}', 'PATCH':r'/admin/users/[0-9]+'}
@app.websocket('/ws')
async def ws(socket:WebSocket):
    origin=socket.headers.get('origin','')
    if origin != 'https://'+socket.headers.get('host',''):
        await socket.close(code=1008); return
    await socket.accept()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,raise_app_exceptions=False),base_url='http://internal') as internal:
        try:
            while True:
                raw=await socket.receive_text()
                if len(raw)>8192: await socket.close(code=1009); return
                try:
                    msg=json.loads(raw); method=msg['method']; path=msg['path']
                    if not isinstance(msg['id'],int): raise ValueError()
                    if not re.fullmatch(RPC.get(method,r'(?!)'),path): raise ValueError()
                    if not isinstance(msg['token'],str) or len(msg['token'])>2048 or not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',msg['token']): raise ValueError()
                    response=await internal.request(method,path,headers={'Authorization':'Bearer '+msg['token']},json=msg.get('body'))
                    await socket.send_json({'id':msg['id'],'status':response.status_code,'data':response.json() if response.headers.get('content-type','').startswith('application/json') else {'detail':'Ошибка сервера'}})
                except (KeyError,ValueError,TypeError,AttributeError):
                    await socket.send_json({'id':msg.get('id') if isinstance(locals().get('msg'),dict) else None,'status':400,'data':{'detail':'Неверный запрос'}})
        except WebSocketDisconnect: pass

from observability import install
install(app)
