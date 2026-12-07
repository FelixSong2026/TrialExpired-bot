import unittest
from types import SimpleNamespace

import chess
import chess.engine

from bot import choose_move, player_matches_account


class FakeEngine:
    def __init__(self):
        self.options = []
        self.limit = None

    def configure(self, options):
        self.options.append(options)

    def play(self, board, limit):
        self.limit = limit
        return SimpleNamespace(move=next(iter(board.legal_moves)))


class ChooseMoveTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "engine": {"max_move_time_seconds": 0.5},
            "trial": {
                "max_full_moves": 20,
                "expired_skill_level": 0,
                "expired_depth": 1,
            },
        }

    def test_move_20_uses_max_skill_with_half_second_limit(self):
        board = chess.Board()
        board.fullmove_number = 20
        engine = FakeEngine()

        move = choose_move(engine, board, self.config)

        self.assertIn(move, board.legal_moves)
        self.assertEqual(engine.options[-1], {"Skill Level": 20})
        self.assertEqual(engine.limit.time, 0.5)
        self.assertIsNone(engine.limit.depth)

    def test_move_21_uses_expired_skill_depth_one_and_half_second_limit(self):
        board = chess.Board()
        board.fullmove_number = 21
        engine = FakeEngine()

        move = choose_move(engine, board, self.config)

        self.assertIn(move, board.legal_moves)
        self.assertEqual(engine.options[-1], {"Skill Level": 0})
        self.assertEqual(engine.limit.depth, 1)
        self.assertEqual(engine.limit.time, 0.5)


class PlayerMatchesAccountTests(unittest.TestCase):
    def test_matches_player_without_id(self):
        self.assertTrue(
            player_matches_account({"name": "TrialExpired-Bot"}, "trialexpired-bot")
        )

    def test_returns_false_when_player_has_no_account_identity(self):
        self.assertFalse(player_matches_account({"title": "BOT"}, "trialexpired-bot"))


if __name__ == "__main__":
    unittest.main()
