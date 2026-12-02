"""
features.py — สกัดฟีเจอร์ที่ตีความได้จาก signature มาตรฐาน
==========================================================
รับ signature (N, 2) ที่ calibrate แล้ว คืนเวกเตอร์ฟีเจอร์เชิงเรขาคณิต/ไฟฟ้า
ฟีเจอร์เหล่านี้แมปกับฟิสิกส์ ทำให้โมเดล (เช่น Random Forest) อธิบายได้ว่าตัดสินจากอะไร
(feature importance) — จุดขายสำคัญเวลานำเสนอ
"""

import ast
import hashlib
import os

import numpy as np

FEATURE_NAMES = [
    'signed_area', 'abs_area', 'slope0', 'phaseVI', 'aspect',
    'knee_V', 'symmetry', 'rms_radius', 'n_segments',
    'peakV', 'peakI', 'spread_ratio',
    'off_slope', 'on_res',          # soft-fault features (2026-11-27)
]


def _signed_area(v, i):
    # พื้นที่วงแบบมีเครื่องหมาย (shoelace) : ขนาด=รีแอกแตนซ์, เครื่องหมาย=ทิศหมุน (C vs L)
    return 0.5 * np.sum(v * np.roll(i, -1) - np.roll(v, -1) * i)


def _slope0(v, i):
    # ความชัน dI/dV ใกล้จุดกำเนิด -> conductance ของตัวต้านทาน
    m = np.abs(v) < 0.2 * (np.max(np.abs(v)) + 1e-12)
    if m.sum() < 2:
        m = np.ones_like(v, bool)
    A = np.vstack([v[m], np.ones(m.sum())]).T
    return np.linalg.lstsq(A, i[m], rcond=None)[0][0]


def _phase_VI(v, i):
    # เฟสต่างระหว่าง V กับ I (องศา) จาก fundamental : 0=R, +90=C, -90=L
    V = np.fft.rfft(v - v.mean())
    I = np.fft.rfft(i - i.mean())
    return np.degrees(np.angle(I[1]) - np.angle(V[1]))


def _aspect(v, i):
    # อัตราแกนรอง/แกนหลัก : ~0 = เส้น (R), ->1 = วงรีอ้วน
    pts = np.column_stack([v - v.mean(), i - i.mean()])
    w = np.linalg.svd(pts, compute_uv=False)
    return (w[1] / w[0]) if w[0] > 1e-12 else 0.0


def _knee_V(v, i, frac=0.25, run_deg=20.0):
    # แรงดันที่กระแสเริ่มขึ้นเกินเศษส่วนของ peak -> หัวเข่าไดโอด; เครื่องหมาย = ขั้วที่นำ (feature เดียวที่บอก
    # LED ดีจาก LED กลับขั้ว: phaseVI / symmetry / slope0 เท่ากันทั้งคู่). นับเฉพาะช่วงที่เกินต่อเนื่อง ≥ run_deg
    # องศา (หรือช่วงที่ยาวที่สุดถ้าไม่มีช่วงไหนยาวถึง): 2026-12-02 เดิมเอาจุดแรกที่เกิน — spike ADC จุดเดียวในครึ่งบวก
    # ทำให้ LED กลับขั้วได้ knee_V บวกเหมือน LED ดี (พลาด 13/600 ทุกชิ้นเครื่องหมายผิด; ปิด spike เหลือ 4)
    ipk = np.max(np.abs(i)) + 1e-12
    hit = np.abs(i) > frac * ipk
    if not hit.any():
        return 0.0
    d = np.diff(np.r_[0, hit.astype(np.int8), 0])
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    lens = ends - starts
    need = min(max(1, int(round(len(i) * run_deg / 360.0))), lens.max())
    return v[starts[np.flatnonzero(lens >= need)[0]]]


def _symmetry(v, i):
    # ความสมมาตรรอบจุดกำเนิด : สูง=R/C/L, ต่ำ=ไดโอด (เรกติไฟ)
    a, b = np.r_[v, i], np.r_[-v[::-1], -i[::-1]]
    if np.std(a) < 1e-12:                       # ไม่มีสัญญาณเลย: corrcoef เป็น NaN (รีวิว Codex 2026-12-02)
        return 0.0
    return np.corrcoef(a, b)[0, 1]


def _n_segments(v, i, tol=15.0):
    # จำนวนการหักทิศตามวง -> ~2 สำหรับไดโอด (หัวเข่า)
    d = np.diff(np.column_stack([v, i]), axis=0)
    ang = np.arctan2(d[:, 1], d[:, 0])
    dang = np.abs(np.diff(np.unwrap(ang)))
    return float(np.sum(np.degrees(dang) > tol))


def _conducting_side(v, i):
    # ฝั่งที่นำกระแสมากกว่า (+1 = V บวก, -1 = V ลบ) -> ไดโอดกลับขั้วก็ยังหาเจอ
    pos, neg = i[v > 0], i[v < 0]
    ip = np.max(np.abs(pos)) if pos.size else 0.0
    im = np.max(np.abs(neg)) if neg.size else 0.0
    return 1.0 if ip >= im else -1.0


def _line_slope(x, y):
    if x.size < 3 or np.ptp(x) < 1e-9:
        return 0.0
    return float(np.polyfit(x, y, 1)[0])


def _trimmed_slope(x, y, k_mad=3.0):
    # ความชัน OLS พร้อมคัด outlier > 3*MAD ออก 1 รอบ (ทน spike ของ ADC โดยไม่ตัดแกน I)
    if x.size < 3 or np.ptp(x) < 1e-9:
        return 0.0
    b, a = np.polyfit(x, y, 1)
    r = np.abs(y - (a + b * x))
    mad = float(np.median(r)) * 1.4826
    keep = r <= max(k_mad * mad, 1e-6)
    if keep.sum() >= 5 and np.ptp(x[keep]) >= 1e-9:
        return float(np.polyfit(x[keep], y[keep], 1)[0])
    return float(b)


def _off_slope(v, i):
    # ความชัน dI/dV ช่วงปิดกั้นระหว่างหัวเข่า forward กับ reverse (ของดี ~0, รั่ว = Rr/Rp)
    # หาขอบหัวเข่าทั้งสองฝั่งจากตัวลายเซ็นเองบนแกนแรงดัน (ทน DC offset และไม่ตัดแกน I จึงไม่เอนเอียง)
    v_lo, v_hi = np.percentile(v, [2, 98])
    vmid = 0.5 * (v_lo + v_hi)
    pos, neg = i[v > vmid], i[v < vmid]
    rp = float(np.ptp(pos)) if pos.size >= 2 else 0.0
    rn = float(np.ptp(neg)) if neg.size >= 2 else 0.0
    # สองฝั่งแกว่งเท่ากัน (R / C / L): เลือก +1 เสมอ ไม่ให้ทศนิยมตัวท้ายหรือ offset พลิกฝั่ง (รีวิว Codex 2026-12-02:
    # C ที่บวก offset กระแสคงที่พลิกฝั่ง ความชันกระโดด -1.38 -> -0.13)
    s = 1.0 if rp >= 0.95 * rn else -1.0

    u, w = -s * v, -s * i
    u_lo, u_hi = np.percentile(u, [2, 98])
    span = u_hi - u_lo
    if span < 1e-6:
        return 0.0

    # แบ่ง 20 ช่องตาม u ใช้ค่าเฉลี่ยต่อช่อง (เรียบทั้งไดโอดและวงรี C/L) แล้วเดินออกจากแกนกลางจนหลุดเส้นตรง
    n_bins = 20
    edges = np.linspace(u_lo, u_hi, n_bins + 1)
    bi = np.clip(np.searchsorted(edges, u, side='right') - 1, 0, n_bins - 1)
    cnt = np.bincount(bi, minlength=n_bins)
    ok = cnt >= 2
    if ok.sum() < 6:
        m = (u >= u_lo + 0.25 * span) & (u <= u_lo + 0.75 * span)
        return _trimmed_slope(v[m], i[m]) if m.sum() >= 5 else _trimmed_slope(v, i)

    bu = np.bincount(bi, weights=u, minlength=n_bins)[ok] / cnt[ok]
    bw = np.bincount(bi, weights=w, minlength=n_bins)[ok] / cnt[ok]
    core = (bu >= u_lo + 0.25 * span) & (bu <= u_lo + 0.70 * span)
    if core.sum() < 3 or np.ptp(bu[core]) < 1e-9:
        core = np.ones(len(bu), bool)
    if np.ptp(bu[core]) < 1e-9:
        return 0.0
    slope0, inter0 = np.polyfit(bu[core], bw[core], 1)
    wpk = float(np.percentile(w, 98) - np.percentile(w, 2)) + 1e-12
    resid = np.abs(bw - (inter0 + slope0 * bu))
    mid_idx = int(np.argmin(np.abs(bu - (u_lo + 0.48 * span))))

    left = mid_idx
    while left > 0 and resid[left - 1] < 0.025 * wpk:
        left -= 1
    right = mid_idx
    while right < len(bu) - 1 and resid[right + 1] < 0.025 * wpk:
        right += 1

    u_start = bu[min(left + 1, mid_idx)]
    u_end = bu[max(right - 1, mid_idx)]
    if u_end - u_start < 0.15 * span:
        u_start, u_end = u_lo + 0.25 * span, u_lo + 0.75 * span
    m = (u >= u_start) & (u <= u_end)
    if m.sum() < 5:
        m = np.ones_like(v, bool)
    return _trimmed_slope(v[m], i[m])


def _on_res(v, i):
    # ความต้านทานพลวัต dV/dI ฝั่งที่นำ หลังหัวเข่า (|I| > ครึ่ง peak) -> ไดโอด/LED เสื่อม (Rs สูง)
    # ของดี ~ n·VT/I/Rr (เล็กมาก), เสื่อม = Rs/Rr
    s = _conducting_side(v, i)
    ipk = np.max(np.abs(i)) + 1e-12
    m = ((s * v) > 0) & (np.abs(i) > 0.5 * ipk)
    return abs(_line_slope(i[m], v[m]))


def extract(sig):
    """สกัดเวกเตอร์ฟีเจอร์ (14 มิติ) จาก signature (N,2)"""
    v, i = sig[:, 0], sig[:, 1]
    a = _signed_area(v, i)
    return np.array([
        a,
        abs(a),
        _slope0(v, i),
        _phase_VI(v, i),
        _aspect(v, i),
        _knee_V(v, i),
        _symmetry(v, i),
        np.sqrt(np.mean(v**2 + i**2)),
        _n_segments(v, i),
        np.max(np.abs(v)),
        np.max(np.abs(i)),
        np.std(i) / (np.std(v) + 1e-12),
        _off_slope(v, i),
        _on_res(v, i),
    ], dtype=np.float64)


def extract_batch(sigs):
    return np.array([extract(s) for s in sigs])


def extractor_id():
    """ลายนิ้วมือของโค้ด calibrate.py + features.py (ไม่นับคอมเมนต์ / docstring): train.py เก็บไว้กับโมเดล
    และ verify.py ไม่ยอมใช้โมเดลที่เทรนกับ extractor ตัวอื่น (golden rule). รีวิว Codex 2026-12-02: เปลี่ยน
    off_slope แต่ยังใช้โมเดลเดิม ซีเนอร์รั่วจาก REVIEW (p 0.67) กลายเป็น GOOD (p 0.22) โดยไม่มีอะไรเตือน"""
    h = hashlib.sha256()
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("calibrate.py", "features.py"):
        with open(os.path.join(here, name), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if (isinstance(body, list) and body and isinstance(body[0], ast.Expr)
                    and isinstance(getattr(body[0], "value", None), ast.Constant)
                    and isinstance(body[0].value.value, str)):
                node.body = body[1:] or [ast.Pass()]
        h.update(ast.dump(tree).encode())
    return h.hexdigest()[:16]
