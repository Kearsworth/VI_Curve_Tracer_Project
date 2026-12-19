"""hardware/eval_flow.py: diodes, LEDs and Zeners are drawn exactly as synth draws them for training,
and the flow measures them where synth trains them, from any jumper position."""
import os

import numpy as np
import pytest

import eval_flow
import synth


@pytest.mark.parametrize("comp, fault", eval_flow.NONLINEAR, ids=lambda x: str(x))
def test_nonlinear_parts_are_synths_own(comp, fault):
    # eval_flow watches synth._nonlinear_ideal's one load-line solve for the part's I(V); solving that
    # again must give synth's current, and use up the same random draws
    r1, r2 = np.random.default_rng(5), np.random.default_rng(5)
    cur, rs, a = eval_flow.draw_nonlinear(comp, fault, r1)
    a2, drive = synth.draw_drive(r2)
    vs = a2 * (np.sin(eval_flow.G) + sum(h * np.sin(k * eval_flow.G + ph) for k, h, ph in drive))
    _, i, _, _, _ = synth._nonlinear_ideal(comp, fault, r2, a2, vs)
    again, _ = cur(synth._solve_loadline(vs, synth.DEFAULT_RR + rs, cur))
    assert a == a2 and np.array_equal(i, again)
    assert r1.random() == r2.random()
    assert (rs > 0) == (fault == "degraded")


@pytest.fixture(scope="module")
def models():
    import train
    import verify
    if not os.path.exists(os.path.join(train.MODEL_DIR, "health_rf.joblib")):
        train.main(save=True, verbose=False)
    verify._CACHE.clear()


@pytest.mark.parametrize("start", [100000.0, 220.0])
def test_a_zener_probed_far_away_ends_where_synth_trains_it(models, start):
    verdict, where = eval_flow.one_nonlinear("Z", None, np.random.default_rng(3), start)
    assert where == (synth.DEFAULT_F, synth.DEFAULT_RR) and verdict == "GOOD"
