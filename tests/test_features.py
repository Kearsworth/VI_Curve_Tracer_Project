"""Invariants for feature extraction, incl. the C-vs-L direction property."""
import numpy as np
import pytest
import synth, calibrate, features

def test_fourteen_finite_features():
    raw = synth.generate_sample("R", "good", np.random.default_rng(0))
    f = features.extract(calibrate.calibrate(raw))
    assert f.shape == (14,)
    assert len(features.FEATURE_NAMES) == 14
    assert np.isfinite(f).all()

def test_capacitor_and_inductor_have_opposite_rotation():
    # signed_area sign encodes rotation direction; C and L must be opposite and consistent.
    rng = np.random.default_rng(3)
    def areas(comp):
        return np.array([
            features._signed_area(*calibrate.calibrate(synth.generate_sample(comp, "good", rng)).T)
            for _ in range(20)
        ])
    ca, la = areas("C"), areas("L")
    assert np.all(np.sign(ca) == np.sign(ca[0]))   # C consistent
    assert np.all(np.sign(la) == np.sign(la[0]))   # L consistent
    assert np.sign(ca.mean()) != np.sign(la.mean())  # opposite to each other


def test_off_slope_isolates_zener_leak_and_ignores_dc_offset():
    # Good Zener (even with large DC offsets) stays near Rr/Rp ~ 0; leaky Zener tracks Rr/Rp.
    g = np.linspace(0, 2 * np.pi, synth.NG, endpoint=False)
    A, Rr = 4.65, 1000.0
    Vs = A * np.sin(g)
    Is = synth._Is_for_vf(0.68, 1.8)
    for rp, expect in [(1e6, 0.0), (5000.0, 0.20), (10000.0, 0.10)]:
        cur = lambda vd: (lambda I, dI: (I + vd / rp, dI + 1.0 / rp))(*synth._zener(vd, Is, 1.8, 3.0, 2.3 * synth.VT))
        vd = synth._solve_loadline(Vs, Rr, cur)
        i_id, _ = cur(vd)
        v_id = Vs - i_id * Rr
        sig = np.column_stack([v_id / A, (i_id * Rr) / A])
        sl_clean = features._off_slope(sig[:, 0], sig[:, 1])
        sl_shifted = features._off_slope(sig[:, 0] - 0.08, sig[:, 1] + 0.09)
        assert abs(sl_clean - expect) < 0.015, (rp, sl_clean, expect)
        assert abs(sl_shifted - sl_clean) < 1e-6, (rp, sl_clean, sl_shifted)


def test_all_components_and_degenerate_off_slope_finite():
    rng = np.random.default_rng(11)
    for comp in synth.COMPONENTS:
        for health in ("good", "faulty"):
            f = features.extract(calibrate.calibrate(synth.generate_sample(comp, health, rng)))
            assert f.shape == (14,) and np.isfinite(f).all()
    for sig in [np.zeros((360, 2)), np.ones((360, 2))]:
        assert np.isfinite(features._off_slope(sig[:, 0], sig[:, 1]))


def test_off_slope_side_does_not_flip_on_a_symmetric_part():
    # review 2026-12-02 (Codex): a constant current offset broke the tie between the two half-swings
    # of a capacitor's ellipse, the side flipped and off_slope jumped -1.38 -> -0.13
    g = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    v, i = np.round(0.9 * np.sin(g), 3), np.round(0.9 * np.cos(g), 3)
    base = features._off_slope(v, i)
    for di in (1e-4, -1e-4, 3e-3):
        assert features._off_slope(v, i + di) == pytest.approx(base, abs=1e-6), di


def test_symmetry_is_finite_without_signal():
    assert features._symmetry(np.zeros(360), np.zeros(360)) == 0.0


def test_models_from_another_extractor_are_refused(monkeypatch, tmp_path):
    # the same calibrate + features must run at training and at inference (golden rule).
    # Its own meta.joblib in tmp_path: vi_ml/models is git-ignored, so CI has none at this point.
    import joblib
    import verify
    joblib.dump({"extractor": "an-older-extractor"}, tmp_path / "meta.joblib")
    monkeypatch.setattr(verify, "MODEL_DIR", str(tmp_path))
    verify._CACHE.clear()
    with pytest.raises(RuntimeError, match="retrain"):
        verify._load()
    verify._CACHE.clear()
