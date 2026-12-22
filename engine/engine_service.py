import os, threading, random
import chess, chess.engine
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Literal
app=FastAPI(title='Chess Engine')
lock=threading.Lock()
engine=None
class BotMoveRequest(BaseModel):
    fen:str
    elo:Literal[500,1000,1500,2000,2500]
@app.get('/health')
def health(): return {'status':'ok'}
@app.post('/bot-move')
def move(req:BotMoveRequest):
    global engine
    try: board=chess.Board(req.fen)
    except ValueError: raise HTTPException(400,'Invalid FEN')
    if not board.is_valid() or board.is_game_over(): raise HTTPException(400,'Invalid position')
    with lock:
        try:
            if engine is None:
                engine=chess.engine.SimpleEngine.popen_uci(os.getenv('STOCKFISH_PATH','/usr/games/stockfish'),timeout=3)
                engine.configure({'Threads':1,'Hash':16})
            # Low ratings are approximate, not calibrated human Elo.
            if req.elo==500 and random.random()<.30:
                m=random.choice(list(board.legal_moves))
            else:
                minimum=engine.options['UCI_Elo'].min
                maximum=engine.options['UCI_Elo'].max
                limited=req.elo>=minimum
                engine.configure({'UCI_LimitStrength':limited,'UCI_Elo':min(max(req.elo,minimum),maximum),
                                  'Skill Level':0 if req.elo==500 else 3 if req.elo==1000 else 20})
                m=engine.play(board,chess.engine.Limit(time=.12 if req.elo<=1500 else .30)).move
            return {'move_uci':m.uci(),'move_san':board.san(m)}
        except Exception:
            if engine:
                try: engine.close()
                except Exception: pass
            engine=None
            raise HTTPException(503,'Engine unavailable')
@app.on_event('shutdown')
def shutdown():
    if engine: engine.quit()

from observability import install
install(app)
