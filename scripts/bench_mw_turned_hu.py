"""A 3-way flop that goes heads-up before your first decision on it (the first player bets, the second folds, you are
last): the bettor's range as the heads-up solve from your node gets it, read by the betting rules alone (as before
advisor.MW_TURNED_HU) and through a 3-way solve from the flop's start at Fast's and Accurate's game and iterations
(Advisor._mw_walk turned_hu: smoothed, trusted by settledness, a rare line left to the rules), against the walk
through a long Accurate solve (--ref-iters, followed fully, unsmoothed): the total variation distance between the
normalized ranges, and the combos.

  heavy python scripts/bench_mw_turned_hu.py                 # every spot, both sizes, four flops
  heavy python scripts/bench_mw_turned_hu.py --timing        # the iterations each speed's prior_budget reaches here

Every solve runs a fixed number of iterations (--fast-iters, --acc-iters, --ref-iters; MW_SETTLED may stop one sooner),
so the numbers don't depend on machine load.
"""
import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from gto.native import advisor   # noqa: E402  (first: it holds BLAS to one thread)
import gto.advisor as A   # noqa: E402

FLOPS = ["Kh7d2c", "8h7sJs", "QdAd3s", "Tc9c7c"]


def _r(pos, act, to=None):
    a = {"pos": pos, "action": act}
    if to is not None:
        a["to"] = to
    return a


# name: (players, preflop, bettor, folder, hero, pot at the flop). (A single-raised 3-way flop the 3-way library holds
# is read through its stored lines already, current street or not: not a case here.)
SPOTS = {
    "SB 3bet, CO and BTN call": (6, [_r("UTG", "fold"), _r("HJ", "fold"), _r("CO", "raise", 2.5), _r("BTN", "call"),
                                     _r("SB", "raise", 11), _r("BB", "fold"), _r("CO", "call"), _r("BTN", "call")],
                                 "SB", "CO", "BTN", 34.0),
    "BB squeeze, UTG and BTN call": (6, [_r("UTG", "raise", 2.5), _r("HJ", "fold"), _r("CO", "fold"), _r("BTN", "call"),
                                         _r("SB", "fold"), _r("BB", "raise", 13), _r("UTG", "call"), _r("BTN", "call")],
                                     "BB", "UTG", "BTN", 39.5),
    "8-max 4bet pot, UTG leads": (8, [_r("UTG", "raise", 2.5), _r("UTG1", "raise", 7.5), _r("LJ", "call"),
                                      _r("HJ", "fold"), _r("CO", "fold"), _r("BTN", "raise", 27.5), _r("SB", "fold"),
                                      _r("BB", "fold"), _r("UTG", "call"), _r("UTG1", "call"), _r("LJ", "fold")],
                                  "UTG", "UTG1", "BTN", 91.5),
}


class _Got(BaseException):   # (advise turns an Exception into an error answer)
    pass


def bettor_range(adv, spot, flop, frac, hole="2s2h"):
    """The bettor's range (and the notes) as the heads-up solve from your node is handed it."""
    n, pre, bettor, folder, hero, pot = SPOTS[spot]
    st = {"players": n, "hero": hero, "hole": hole, "board": flop, "stack": 100, "preflop": pre,
          "flop": [{"pos": bettor, "action": "bet", "amount": round(frac * pot, 1)}, {"pos": folder, "action": "fold"}]}
    saved = A.Advisor._solve_cached

    def grab(self, board, r0, r1, *a, **k):
        if "to_act" in k:
            raise _Got(np.asarray(r0, dtype=np.float64).copy())
        return saved(self, board, r0, r1, *a, **k)
    A.Advisor._solve_cached = grab
    notes = []
    adv._quick = False
    try:
        orig = A.Advisor._mw_walk

        def walk(self, *a, **k):
            ok = orig(self, *a, **k)
            if k.get("turned_hu"):
                notes.append("walked" if ok else "rules")
            return ok
        A.Advisor._mw_walk = walk
        try:
            adv.advise(st)
        except _Got as g:
            return g.args[0], notes
        finally:
            A.Advisor._mw_walk = orig
    finally:
        A.Advisor._solve_cached = saved
    raise RuntimeError(f"{spot} {flop}: no heads-up solve reached")


def mk(speed, iters, ref=False, turned=True):
    adv = advisor(speed)
    adv.prior_budget = 1e9
    adv.mw_max_iters = iters
    if ref:
        adv.prior_smoothing = 0.0
    adv._bench_turned = turned
    return adv


def run(adv, *a):
    A.MW_TURNED_HU = adv._bench_turned
    trust = A.trust_of
    if adv.prior_smoothing == 0.0:
        A.trust_of = lambda e, s: 1.0
    try:
        return bettor_range(adv, *a)
    finally:
        A.trust_of = trust
        A.MW_TURNED_HU = True


def timing(args):
    for speed in ("fast", "accurate"):
        adv = advisor(speed)
        seen = []
        orig = A.Advisor._mw_street_solve

        def spy(self, *a, **k):
            r = orig(self, *a, **k)
            if r is not None:
                seen.append((r[0].iters, r[2]))
            return r
        A.Advisor._mw_street_solve = spy
        try:
            for spot in SPOTS:
                t = time.time()
                bettor_range(adv, spot, FLOPS[0], 0.33)
                print(f"{speed} {spot} {FLOPS[0]}: {seen[-1][0]} iterations, {seen[-1][1]:.2f}% pot "
                      f"({time.time() - t:.1f} s the request)", flush=True)
        finally:
            A.Advisor._mw_street_solve = orig


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timing", action="store_true")
    ap.add_argument("--flops", type=int, default=len(FLOPS))
    ap.add_argument("--fast-iters", type=int, default=50)
    ap.add_argument("--acc-iters", type=int, default=250)
    ap.add_argument("--ref-iters", type=int, default=2000)
    ap.add_argument("--spots", default="", help="comma separated spot names' first words (default: all)")
    args = ap.parse_args()
    if args.timing:
        return timing(args)
    names = [s for s in SPOTS if not args.spots or any(s.startswith(w) for w in args.spots.split(","))]
    ref = mk("accurate", args.ref_iters, ref=True)
    cands = {"rules": mk("fast", 1, turned=False), f"fast {args.fast_iters}": mk("fast", args.fast_iters),
             f"accurate {args.acc_iters}": mk("accurate", args.acc_iters)}
    tot = {k: [] for k in cands}
    for spot in names:
        for flop in FLOPS[:args.flops]:
            for frac in (0.33, 0.75):
                # (a line the long solve takes with under RARE_LINE of the bettor's range has no reference: the
                # solve's range there is a sliver any range is consistent with; reported, left out of the means)
                _, rn = run(ref, spot, flop, frac)
                rare = rn == ["rules"]
                keep, A.RARE_LINE = A.RARE_LINE, 0.0
                try:
                    rr, _ = run(ref, spot, flop, frac)
                finally:
                    A.RARE_LINE = keep
                out = f"{spot}, {flop}, bet {frac * 100:.0f}%: reference {rr.sum():.1f} combos" + \
                    (" (rare: left out)" if rare else "")
                for k, adv in cands.items():
                    r, nt = run(adv, spot, flop, frac)
                    d = 0.5 * np.abs(r / r.sum() - rr / rr.sum()).sum()
                    if not rare:
                        tot[k].append(d)
                    out += f"; {k} {d:.3f} ({r.sum():.1f}{', ' + ','.join(nt) if nt else ''})"
                print(out, flush=True)
    print(f"mean distance from the reference's range ({len(next(iter(tot.values())))} lines): " +
          ", ".join(f"{k} {np.mean(v):.3f}" for k, v in tot.items()))


if __name__ == "__main__":
    main()
