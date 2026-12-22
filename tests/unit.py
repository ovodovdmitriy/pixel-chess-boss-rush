"""Local unit tests; no Docker, PostgreSQL, Redis or RabbitMQ required."""
import pathlib, sys, tempfile, os, unittest, datetime, uuid
from unittest.mock import patch, Mock
root=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'main'),str(root/'waf')]
tmp=tempfile.TemporaryDirectory()
os.environ['CHESS_SECRETS_DIR']=tmp.name
for n in ('app_pw','redis_pw','jwt'): (pathlib.Path(tmp.name)/n).write_text('unit-test-only-not-a-real-secret')
import chess, main, auth, waf
from fastapi import HTTPException
class Tests(unittest.TestCase):
    def test_password(self):
        p=auth.hash_password('a safe test password')
        self.assertNotEqual(p,auth.hash_password('a safe test password'))
        self.assertTrue(auth.verify_password('a safe test password',p))
        self.assertFalse(auth.verify_password('wrong password',p))
    def test_history_checkmate(self):
        board,san=main.board_for(['f2f3','e7e5','g2g4','d8h4'])
        self.assertTrue(board.is_checkmate())
        self.assertEqual(board.result(),'0-1')
        self.assertEqual(san[-1],'Qh4#')
    def test_threefold(self):
        board,_=main.board_for(['g1f3','g8f6','f3g1','f6g8']*2)
        self.assertTrue(board.can_claim_threefold_repetition())
    def test_board_castle(self):
        board,san=main.board_for(['e2e4','e7e5','g1f3','g8f6','f1c4','f8c5','e1g1'])
        self.assertEqual(san[-1],'O-O')
        self.assertEqual(board.piece_at(chess.F1),chess.Piece(chess.ROOK,chess.WHITE))
    def test_en_passant(self):
        board,san=main.board_for(['e2e4','a7a6','e4e5','d7d5','e5d6'])
        self.assertIsNone(board.piece_at(chess.D5))
        self.assertEqual(board.piece_at(chess.D6),chess.Piece(chess.PAWN,chess.WHITE))
    def test_rate(self):
        limiter=waf.RateLimiter()
        for i in range(10): self.assertTrue(limiter.allow('A',i))
        self.assertFalse(limiter.allow('A',59.9))
        self.assertTrue(limiter.allow('B',59.9))
        self.assertTrue(limiter.allow('A',60))
        self.assertFalse(limiter.allow('A',60.5))
    def test_bounded_rate(self):
        limiter=waf.RateLimiter(max_ips=1)
        self.assertTrue(limiter.allow('A',0))
        self.assertFalse(limiter.allow('B',1))
        self.assertTrue(limiter.allow('B',60))
    def test_roles(self):
        with self.assertRaises(HTTPException) as ctx: main.player({'role':'viewer'})
        self.assertEqual(ctx.exception.status_code,403)
        with self.assertRaises(HTTPException): main.admin({'role':'player'})
    def row(self):
        return {'id':uuid.uuid4(),'user_id':1,'moves':[],'fen':chess.STARTING_FEN,'bot_elo':1000,'status':'ongoing','result':None,'version':0,'started_at':datetime.datetime.now(datetime.timezone.utc),'finished_at':None}
    def test_state(self):
        st=main.state(self.row())
        self.assertEqual(len(st['legal_moves_uci']),20)
        self.assertEqual(st['turn'],'white')
    def test_stale_move(self):
        row=self.row();s=Mock()
        with patch.object(main,'game',return_value=row),self.assertRaises(HTTPException) as ctx:
            main.move(row['id'],main.Move(move='e2e4',version=1),{'id':1},s)
        self.assertEqual(ctx.exception.status_code,409);s.commit.assert_not_called()
    def test_illegal_move(self):
        row=self.row();s=Mock()
        with patch.object(main,'game',return_value=row),self.assertRaises(HTTPException) as ctx:
            main.move(row['id'],main.Move(move='e2e5',version=0),{'id':1},s)
        self.assertEqual(ctx.exception.status_code,400);s.commit.assert_not_called()
    def test_engine_failure_does_not_commit(self):
        import httpx
        row=self.row();s=Mock()
        with patch.object(main,'game',return_value=row),patch.object(main.client,'post',side_effect=httpx.ConnectError('test')),self.assertRaises(HTTPException) as ctx:
            main.move(row['id'],main.Move(move='e2e4',version=0),{'id':1},s)
        self.assertEqual(ctx.exception.status_code,503);s.commit.assert_not_called();s.execute.assert_not_called()
    def test_legal_pair(self):
        row=self.row();s=Mock()
        def execute(query,params):
            result=Mock(); result.mappings.return_value.one.return_value=row|{'moves':params['m'],'fen':params['f'],'version':1}
            return result
        s.execute.side_effect=execute
        response=Mock();response.json.return_value={'move_uci':'e7e5'}
        with patch.object(main,'game',return_value=row),patch.object(main.client,'post',return_value=response),patch.object(main,'event'),patch.object(main,'cached',side_effect=main.state):
            st=main.move(row['id'],main.Move(move='e2e4',version=0),{'id':1},s)
        self.assertEqual(st['moves'],['e2e4','e7e5']);self.assertEqual(st['version'],1);self.assertEqual(st['turn'],'white');s.commit.assert_called_once()
if __name__=='__main__': unittest.main(verbosity=2)
