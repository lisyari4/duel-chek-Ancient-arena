import unittest
from math import floor
from ancient_arena.betting import calculate_bet

class BettingTests(unittest.TestCase):
    def test_round_one_pool_and_free_bets(self):
        r = calculate_bet(round_number=1, active_teams=8, current_gold=10000,
            other_bets_a=1000, other_bets_b=2000, proposed_stake=100,
            target_side="A", free_duelists_per_side=1)
        self.assertEqual(r.initial_pool, 1288)
        pool = 1288 + 1000 + 2000 + 100
        fa = floor(pool * .05); pool += fa
        fb = floor(pool * .05); pool += fb
        self.assertEqual(r.free_bets_a, fa)
        self.assertEqual(r.free_bets_b, fb)
        self.assertEqual(r.final_pool, pool)
        self.assertEqual(r.side_total_a, 1000 + 100 + fa)
        self.assertEqual(r.side_total_b, 2000 + fb)
        self.assertEqual(r.payout_if_win, floor(pool * 100 / (1000 + 100 + fa)))

    def test_server_caps_bet_at_half_current_gold(self):
        r = calculate_bet(round_number=2, active_teams=8, current_gold=1000,
            other_bets_a=0, other_bets_b=0, proposed_stake=900,
            target_side="B", free_duelists_per_side=1)
        self.assertEqual(r.actual_stake, 500)
        self.assertEqual(r.max_allowed_stake, 500)

    def test_invalid_last_duel(self):
        with self.assertRaises(ValueError):
            calculate_bet(round_number=120, active_teams=2, current_gold=1000,
                other_bets_a=0, other_bets_b=0, proposed_stake=100,
                target_side="A", is_last_duel=True)

    def test_player_duelist_cannot_bet(self):
        with self.assertRaises(ValueError):
            calculate_bet(round_number=2, active_teams=8, current_gold=1000,
                other_bets_a=0, other_bets_b=0, proposed_stake=100,
                target_side="A", is_duelist=True)

    def test_ev_is_manual_probability_only(self):
        r = calculate_bet(round_number=1, active_teams=8, current_gold=10000,
            other_bets_a=1000, other_bets_b=2000, proposed_stake=100,
            target_side="A", estimated_probability_percent=50)
        self.assertAlmostEqual(r.expected_net, .5 * r.payout_if_win - 100)

if __name__ == "__main__":
    unittest.main()
