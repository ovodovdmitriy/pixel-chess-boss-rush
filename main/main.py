import os
import uuid
import json
import time
from datetime import datetime, timedelta
from typing import Optional, List

import chess
import httpx
import redis.asyncio as redis
import pika
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

# ---------- Конфигурация ----------
DATABASE_URL = os.getenv("DATABASE_URL")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
RABBITMQ_URL = os.getenv("RABBITMQ_URL")
ENGINE_URL = os.getenv("ENGINE_URL", "http://engine:8001")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
JWT_ALG = "HS256"
JWT_EXPIRE_MIN = 60

ALLOWED_ELOS = [500, 1000, 1500, 2000, 2500]

# ---------- БД ----------
engine_db = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine_db)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------- Схема БД ----------
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS games (
    id UUID PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    bot_elo INTEGER NOT NULL,
    fen TEXT NOT NULL,
    moves TEXT[] NOT NULL DEFAULT '{}',
    status VARCHAR(20) NOT NULL DEFAULT 'ongoing',
    result VARCHAR(20),
    started_at TIMESTAMP DEFAULT NOW(),
    finished_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS speedrun_progress (
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    bot_elo INTEGER NOT NULL,
    best_time_ms BIGINT,
    completed_at TIMESTAMP,
    PRIMARY KEY (user_id, bot_elo)
);

CREATE INDEX IF NOT EXISTS idx_games_user ON games(user_id);
"""


# ---------- Вспомогательные функции ----------
def utc_iso(dt: Optional[datetime]) -> Optional[str]:
    """Возвращает ISO-строку UTC с суффиксом Z, чтобы фронтенд корректно парсил время."""
    if dt is None:
        return None
    return dt.isoformat() + "Z"


# ---------- Redis ----------
redis_client = redis.from_url(REDIS_URL, decode_responses=True)


# ---------- RabbitMQ ----------
def publish_event(event_type: str, payload: dict):
    """Публикует событие в RabbitMQ (fire-and-forget)."""
    try:
        params = pika.URLParameters(RABBITMQ_URL)
        conn = pika.BlockingConnection(params)
        ch = conn.channel()
        ch.queue_declare(queue="chess_events", durable=True)
        ch.basic_publish(
            exchange="",
            routing_key="chess_events",
            body=json.dumps({"type": event_type, "payload": payload, "ts": time.time()}),
            properties=pika.BasicProperties(delivery_mode=2),
        )
        conn.close()
    except Exception as e:
        print(f"RabbitMQ publish failed: {e}")


# ---------- Auth ----------
pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def verify_password(plain, hashed):
    return pwd_ctx.verify(plain, hashed)


def hash_password(p):
    return pwd_ctx.hash(p)


def create_token(user_id: int, username: str):
    exp = datetime.utcnow() + timedelta(minutes=JWT_EXPIRE_MIN)
    return jwt.encode(
        {"sub": str(user_id), "username": username, "exp": exp},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )


async def get_current_user(token: str = Depends(oauth2_scheme)):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
        return {"id": int(payload["sub"]), "username": payload["username"]}
    except JWTError:
        raise HTTPException(401, "Invalid token")


# ---------- Pydantic models ----------
class RegisterReq(BaseModel):
    username: str
    password: str


class CreateBotGameReq(BaseModel):
    elo: int


class MoveReq(BaseModel):
    move: str


# ---------- App ----------
app = FastAPI(title="Chess Main API")


@app.on_event("startup")
def init_schema():
    """Создаёт схему БД при старте, если её нет."""
    try:
        with engine_db.begin() as conn:
            for stmt in SCHEMA_SQL.split(";"):
                stmt = stmt.strip()
                if stmt:
                    conn.execute(text(stmt))
        print("Schema initialized")
    except Exception as e:
        print(f"Schema init failed: {e}")


# ===== HEALTH =====
@app.get("/health")
def health():
    return {"status": "ok"}


# ===== AUTH =====
@app.post("/auth/register")
def register(req: RegisterReq, db: Session = Depends(get_db)):
    existing = db.execute(
        text("SELECT id FROM users WHERE username=:u"), {"u": req.username}
    ).first()
    if existing:
        raise HTTPException(400, "Username already taken")
    db.execute(
        text("INSERT INTO users (username, password_hash) VALUES (:u, :p)"),
        {"u": req.username, "p": hash_password(req.password)},
    )
    db.commit()
    return {"ok": True}


@app.post("/auth/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    row = db.execute(
        text("SELECT id, password_hash FROM users WHERE username=:u"),
        {"u": form.username},
    ).first()
    if not row or not verify_password(form.password, row[1]):
        raise HTTPException(401, "Bad credentials")
    return {
        "access_token": create_token(row[0], form.username),
        "token_type": "bearer",
    }


# ===== GAMES =====
@app.post("/games/bot")
def create_bot_game(
    req: CreateBotGameReq,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if req.elo not in ALLOWED_ELOS:
        raise HTTPException(400, f"Elo must be one of {ALLOWED_ELOS}")
    game_id = str(uuid.uuid4())
    board = chess.Board()
    db.execute(
        text("INSERT INTO games (id, user_id, bot_elo, fen) VALUES (:id, :uid, :elo, :fen)"),
        {"id": game_id, "uid": user["id"], "elo": req.elo, "fen": board.fen()},
    )
    db.commit()
    redis_client.setex(
        f"game:{game_id}",
        3600,
        json.dumps({"fen": board.fen(), "moves": [], "bot_elo": req.elo}),
    )
    publish_event("game_started", {"game_id": game_id, "user_id": user["id"], "bot_elo": req.elo})
    return {"id": game_id, "fen": board.fen(), "bot_elo": req.elo}


@app.get("/games/active")
def list_active_games(user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Список незавершённых игр пользователя."""
    rows = db.execute(
        text(
            "SELECT id, bot_elo, fen, started_at, moves "
            "FROM games WHERE user_id=:uid AND status='ongoing' "
            "ORDER BY started_at DESC"
        ),
        {"uid": user["id"]},
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "bot_elo": r[1],
            "fen": r[2],
            "started_at": utc_iso(r[3]),
            "moves_count": len(r[4]) if r[4] else 0,
        }
        for r in rows
    ]


@app.get("/games/{game_id}")
def get_game(
    game_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        text("SELECT fen, moves, status, bot_elo, started_at FROM games WHERE id=:id AND user_id=:uid"),
        {"id": game_id, "uid": user["id"]},
    ).first()
    if not row:
        raise HTTPException(404, "Game not found")
    board = chess.Board(row[0])
    return {
        "id": game_id,
        "fen": row[0],
        "moves": row[1],
        "status": row[2],
        "bot_elo": row[3],
        "started_at": utc_iso(row[4]),
        "turn": "white" if board.turn else "black",
        "legal_moves_uci": [m.uci() for m in board.legal_moves],
    }


@app.post("/games/{game_id}/move")
def make_move(
    game_id: str,
    req: MoveReq,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        text("SELECT fen, moves, bot_elo, status, started_at FROM games WHERE id=:id AND user_id=:uid"),
        {"id": game_id, "uid": user["id"]},
    ).first()
    if not row:
        raise HTTPException(404, "Game not found")
    if row[3] != "ongoing":
        raise HTTPException(400, f"Game over: {row[3]}")

    board = chess.Board(row[0])
    try:
        move = chess.Move.from_uci(req.move)
    except ValueError:
        raise HTTPException(400, "Invalid UCI")
    if move not in board.legal_moves:
        raise HTTPException(400, "Illegal move")

    board.push(move)
    new_moves = list(row[1]) + [move.uci()]
    bot_elo = row[2]

    # ход бота
    if board.turn == chess.BLACK and not board.is_game_over():
        try:
            r = httpx.post(
                f"{ENGINE_URL}/bot-move",
                json={"fen": board.fen(), "elo": bot_elo},
                timeout=15,
            )
            if r.status_code == 200:
                bm = chess.Move.from_uci(r.json()["move_uci"])
                board.push(bm)
                new_moves.append(bm.uci())
            else:
                print(f"Engine returned {r.status_code}: {r.text}")
        except Exception as e:
            print(f"Engine error: {e}")

    status = "ongoing"
    if board.is_checkmate():
        status = "checkmate"
    elif board.is_stalemate():
        status = "stalemate"
    elif board.is_insufficient_material():
        status = "draw"

    db.execute(
        text(
            "UPDATE games SET fen=:f, moves=:m, status=:s, "
            "finished_at=CASE WHEN :s!='ongoing' THEN NOW() ELSE NULL END "
            "WHERE id=:id"
        ),
        {"f": board.fen(), "m": new_moves, "s": status, "id": game_id},
    )
    db.commit()
    redis_client.setex(
        f"game:{game_id}",
        3600,
        json.dumps({"fen": board.fen(), "moves": new_moves, "bot_elo": bot_elo}),
    )
    publish_event("move_made", {"game_id": game_id, "moves": new_moves, "status": status})

    return {
        "fen": board.fen(),
        "moves": new_moves,
        "status": status,
        "turn": "white" if board.turn else "black",
        "bot_elo": bot_elo,
        "legal_moves_uci": [m.uci() for m in board.legal_moves],
    }


@app.post("/games/{game_id}/resign")
def resign_game(
    game_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        text("SELECT status FROM games WHERE id=:id AND user_id=:uid"),
        {"id": game_id, "uid": user["id"]},
    ).first()
    if not row:
        raise HTTPException(404, "Game not found")
    if row[0] != "ongoing":
        raise HTTPException(400, f"Game already over: {row[0]}")

    db.execute(
        text(
            "UPDATE games SET status='resigned', finished_at=NOW() "
            "WHERE id=:id AND user_id=:uid"
        ),
        {"id": game_id, "uid": user["id"]},
    )
    db.commit()
    redis_client.delete(f"game:{game_id}")
    publish_event("game_resigned", {"game_id": game_id, "user_id": user["id"]})
    return {"ok": True, "status": "resigned"}


# ===== SPEEDRUN =====
@app.get("/speedrun/progress")
def speedrun_progress(user=Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        text("SELECT bot_elo, best_time_ms, completed_at FROM speedrun_progress WHERE user_id=:uid"),
        {"uid": user["id"]},
    ).fetchall()
    return [
        {
            "elo": r[0],
            "best_time_ms": r[1],
            "completed_at": utc_iso(r[2]),
        }
        for r in rows
    ]


@app.post("/speedrun/complete/{game_id}")
def speedrun_complete(
    game_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        text("SELECT bot_elo, started_at, status FROM games WHERE id=:id AND user_id=:uid"),
        {"id": game_id, "uid": user["id"]},
    ).first()
    if not row or row[2] != "checkmate":
        raise HTTPException(400, "Game not won")
    elapsed_ms = int((datetime.utcnow() - row[1]).total_seconds() * 1000)
    existing = db.execute(
        text("SELECT best_time_ms FROM speedrun_progress WHERE user_id=:u AND bot_elo=:e"),
        {"u": user["id"], "e": row[0]},
    ).first()
    if not existing or elapsed_ms < existing[0]:
        db.execute(
            text(
                "INSERT INTO speedrun_progress (user_id, bot_elo, best_time_ms, completed_at) "
                "VALUES (:u, :e, :t, NOW()) "
                "ON CONFLICT (user_id, bot_elo) DO UPDATE "
                "SET best_time_ms=:t, completed_at=NOW()"
            ),
            {"u": user["id"], "e": row[0], "t": elapsed_ms},
        )
        db.commit()
        publish_event("speedrun_record", {"user_id": user["id"], "bot_elo": row[0], "time_ms": elapsed_ms})
        return {"new_record": True, "time_ms": elapsed_ms}
    return {"new_record": False, "best_time_ms": existing[0]}


# ===== PREMOVES =====
@app.post("/games/{game_id}/premoves")
def set_premoves(
    game_id: str,
    moves: List[str],
    user=Depends(get_current_user),
):
    redis_client.setex(f"premoves:{game_id}", 300, json.dumps(moves))
    return {"ok": True}


@app.get("/games/{game_id}/premoves")
def get_premoves(game_id: str, user=Depends(get_current_user)):
    data = redis_client.get(f"premoves:{game_id}")
    return {"premoves": json.loads(data) if data else []}