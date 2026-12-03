"""A 3-way flop that goes heads-up before your first decision on it (the first player bets, the second folds): the bet
is read through a 3-way solve from the flop's start (advisor.MW_TURNED_HU, Advisor._mw_walk turned_hu), where the
betting rules alone read it before; a line that solve rarely takes stays the rules'. scripts/bench_mw_turned_hu.py
has what it gains; here, what it does."""
import unittest

from gto import advisor as A
from gto import native


def _r(pos, act, to=None):
    return {"pos": pos, "action": act, **({"to": to} if to is not None else {})}


# 6-max: CO opens, BTN calls, SB 3bets to 11, CO and BTN call (34 in the pot); on the flop the SB bets, CO folds
SB3 = [_r("UTG", "fold"), _r("HJ", "fold"), _r("CO", "raise", 2.5), _r("BTN", "call"), _r("SB", "raise", 11),
       _r("BB", "fold"), _r("CO", "call"), _r("BTN", "call")]
# 8-max, the hand that asked: UTG opens, UTG1 3bets, LJ calls, BTN 4bets to 27.5, UTG and UTG1 call; UTG leads 50
FOURBET = [_r("UTG", "raise", 2.5), _r("UTG1", "raise", 7.5), _r("LJ", "call"), _r("HJ", "fold"), _r("CO", "fold"),
           _r("BTN", "raise", 27.5), _r("SB", "fold"), _r("BB", "fold"), _r("UTG", "call"), _r("UTG1", "call"),
           _r("LJ", "fold")]


def sb3(amount):
    return {"players": 6, "stack": 100, "hero": "BTN", "hole": "2s2h", "board": "Kh7d2c", "preflop": SB3,
            "flop": [{"pos": "SB", "action": "bet", "amount": amount}, _r("CO", "fold")]}


class TestTurnedHeadsUp(unittest.TestCase):
    def adv(self):
        adv = native.advisor("fast", library=False)
        adv.mw_max_iters, adv.prior_budget = 60, 1e6    # (a fixed number of iterations: not the machine's speed)
        return adv

    def test_a_common_bet_reads_the_solve(self):
        res = self.adv().advise(sb3(11.2))
        self.assertTrue(any(n.startswith("flop: 3-way, ranges narrowed through a solve from the street's start")
                            for n in res["notes"]), res["notes"])
        self.assertNotIn("flop: multiway, ranges narrowed by simple betting rules rather than a solve", res["notes"])
        self.assertIn("flop: pot became heads-up this street; solved from here", res["notes"])

    def test_off_reads_by_the_rules(self):
        keep, A.MW_TURNED_HU = A.MW_TURNED_HU, False
        try:
            res = self.adv().advise(sb3(11.2))
        finally:
            A.MW_TURNED_HU = keep
        self.assertIn("flop: multiway, ranges narrowed by simple betting rules rather than a solve", res["notes"])
        self.assertFalse(any("from the street's start" in n for n in res["notes"]), res["notes"])

    def test_a_rare_lead_stays_the_rules(self):
        # (UTG leads into the 4bettor: the solve checks 99.8% there)
        res = self.adv().advise({"players": 8, "stack": 100, "hero": "BTN", "hole": "9sTc", "board": "8hThAc",
                                 "preflop": FOURBET,
                                 "flop": [{"pos": "UTG", "action": "bet", "amount": 50}, _r("UTG1", "fold")]})
        self.assertTrue(any(n.startswith("flop: the 3-way solve from the street's start takes UTG's bet with")
                            for n in res["notes"]), res["notes"])
        self.assertIn("flop: multiway, ranges narrowed by simple betting rules rather than a solve", res["notes"])
        self.assertEqual(res["recommended"], "all-in")

    def test_quick_answers_stay_with_the_rules(self):
        res = self.adv().advise({**sb3(11.2), "quick": True})
        self.assertFalse(any("from the street's start" in n for n in res["notes"]), res["notes"])


if __name__ == "__main__":
    unittest.main()
