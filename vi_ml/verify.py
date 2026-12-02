"""
verify.py — โมดูลใช้งานจริง (inference)
========================================
โหลดโมเดลที่เทรนแล้ว รับข้อมูลดิบจาก tracer หนึ่งชิ้น แล้วคืนคำตัดสิน

verify(raw) -> dict:
    {
      'type'        : ชนิดอุปกรณ์ที่โมเดลเดา ('R'/'C'/'L'/'D'/'LED'/'Z'),
      'verdict'     : 'GOOD' หรือ 'FAULTY',
      'confidence'  : ความมั่นใจของคำตัดสิน ดี/เสีย (0..1),
      'anomaly'     : True/False จากตัวตรวจจับความผิดปกติ (ฝึกด้วยของดี),
      'anomaly_score': คะแนนความผิดปกติ (สูง = ผิดปกติมาก),
    }
"""

import os
import joblib
import numpy as np

import calibrate
import features

MODEL_DIR = os.path.join(os.path.dirname(__file__), 'models')

# p_faulty in [lo, hi): the model is close to guessing, so autorange.judge answers REVIEW
# (check this part by hand) instead of its verdict. Chosen 2026-11-30 on eval_synth.py's 7,200
# unseen samples: 1.9 % of parts land here and hold 35 % of the model's errors (accuracy on
# the rest 98.4 -> 99.0 %); none of the 52 real captures does (all < 0.3 or > 0.9).
# 0.4-0.6 holds only 18 % of the errors; 0.2-0.8 holds 50 % but sends 3.6 % of good parts.
# After the 2026-12-02 synth audit and its review (ranging as the tester does it, datasheet Zener,
# fixed off_slope/knee_V): 0.7 % of parts, 12 of 21 errors, 99.9 % right on the rest (after the audit
# alone: 0.7 %, 12 of 30, 99.7 %); the real captures still stay outside the band.
REVIEW_BAND = (0.3, 0.7)

_CACHE = {}


def _load():
    if not _CACHE:
        meta = joblib.load(os.path.join(MODEL_DIR, 'meta.joblib'))
        if meta.get('extractor') != features.extractor_id():
            raise RuntimeError("the models in vi_ml/models were trained with a different calibrate.py / "
                               "features.py: retrain with `python3 vi_ml/train.py`")
        _CACHE['health'] = joblib.load(os.path.join(MODEL_DIR, 'health_rf.joblib'))
        _CACHE['type'] = joblib.load(os.path.join(MODEL_DIR, 'type_rf.joblib'))
        _CACHE['anomaly'] = joblib.load(os.path.join(MODEL_DIR, 'anomaly_if.joblib'))
    return _CACHE


def verify(raw):
    m = _load()
    sig = calibrate.calibrate(raw)          # ขั้นตอนแปลงเดียวกับตอนเทรนเป๊ะ
    x = features.extract(sig).reshape(1, -1)

    health = int(m['health'].predict(x)[0])            # 0=ดี, 1=เสีย
    proba = m['health'].predict_proba(x)[0]
    comp = str(m['type'].predict(x)[0])
    a_score = float(-m['anomaly'].decision_function(x)[0])
    a_flag = bool(m['anomaly'].predict(x)[0] == -1)

    return dict(
        type=comp,
        verdict='FAULTY' if health == 1 else 'GOOD',
        confidence=float(proba[health]),
        anomaly=a_flag,
        anomaly_score=a_score,
    )


def p_faulty(result):
    """The model's probability that the part is faulty, from a verify() result."""
    return result['confidence'] if result['verdict'] == 'FAULTY' else 1 - result['confidence']


def in_review_band(result):
    lo, hi = REVIEW_BAND
    return lo <= p_faulty(result) < hi


if __name__ == '__main__':
    from synth import generate_sample, COMPONENTS
    rng = np.random.default_rng(99)
    print(f"{'จริง':>16s} | {'ทำนายชนิด':>9s} | {'คำตัดสิน':>8s} | conf | anomaly")
    print("-" * 60)
    for comp in COMPONENTS:
        for health in ['good', 'faulty']:
            raw = generate_sample(comp, health, rng)
            r = verify(raw)
            tag = f"{comp}/{health}"
            ok = '✓' if (r['verdict'] == 'FAULTY') == (health == 'faulty') else '✗'
            print(f"{tag:>16s} | {r['type']:>9s} | {r['verdict']:>8s} |"
                  f" {r['confidence']:.2f} | {str(r['anomaly']):>5s}  {ok}")
