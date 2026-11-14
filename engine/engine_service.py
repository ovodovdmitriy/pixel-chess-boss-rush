import os
import traceback

import chess
import chess.engine
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Chess Engine Service")

STOCKFISH_PATH = os.getenv("STOCKFISH_PATH", "/usr/games/stockfish")
ALLOWED_ELOS = [500, 1000, 1500, 2000, 2500]

# Минимальный Elo, который поддерживает Stockfish в UCI_Elo.
# Для более слабых уровней будем использовать Skill Level.
STOCKFISH_MIN_ELO = 1320


class BotMoveRequest(BaseModel):
    fen: str
    elo: int = Field(..., ge=500, le=2500)


class BotMoveResponse(BaseModel):
    move_uci: str
    move_san: str
    fen_after: str


@app.get("/health")
def health():
    return {"status": "ok", "stockfish_path": STOCKFISH_PATH}


def elo_to_skill(elo: int) -> int:
    """Грубое отображение Elo (500–2500) в Skill Level (0–20)."""
    # 500 -> 0, 2500 -> 20
    skill = int((elo - 500) / (2500 - 500) * 20)
    return max(0, min(20, skill))


@app.post("/bot-move", response_model=BotMoveResponse)
def get_bot_move(req: BotMoveRequest):
    if req.elo not in ALLOWED_ELOS:
        raise HTTPException(400, f"Elo must be one of {ALLOWED_ELOS}")

    try:
        board = chess.Board(req.fen)
    except ValueError:
        raise HTTPException(400, "Invalid FEN")

    if board.is_game_over():
        raise HTTPException(400, "Game is already over")

    # --- Запуск движка ---
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, f"Failed to start engine: {e}")

    try:
        # --- Настройка силы ---
        try:
            if req.elo >= STOCKFISH_MIN_ELO:
                engine.configure({
                    "UCI_LimitStrength": True,
                    "UCI_Elo": req.elo,
                })
            else:
                # Для 500 и 1000 используем Skill Level + ограничение силы
                engine.configure({
                    "UCI_LimitStrength": True,
                    "UCI_Elo": STOCKFISH_MIN_ELO,
                    "Skill Level": elo_to_skill(req.elo),
                })
        except Exception as e:
            traceback.print_exc()
            raise HTTPException(500, f"Failed to configure engine: {e}")

        # --- Ход ---
        try:
            limit = chess.engine.Limit(time=0.5 if req.elo <= 1500 else 1.0)
            result = engine.play(board, limit)
            move = result.move
            san = board.san(move)
            board.push(move)
            return BotMoveResponse(
                move_uci=move.uci(),
                move_san=san,
                fen_after=board.fen(),
            )
        except Exception as e:
            traceback.print_exc()
            raise HTTPException(500, f"Engine play error: {e}")
    finally:
        try:
            engine.quit()
        except Exception:
            pass