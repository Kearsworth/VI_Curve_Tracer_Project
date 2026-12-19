"""
synth.py — ตัวสร้างข้อมูลสังเคราะห์ (synthetic data generator)
================================================================
สร้าง "ข้อมูลดิบเสมือน" ที่จำลองว่าเครื่อง V-I curve tracer ส่งมาให้ สำหรับอุปกรณ์
พื้นฐาน 6 ชนิด ทั้งสภาพดีและเสีย ใช้เป็นชุดข้อมูลสำหรับเทรนและทดสอบโมเดล ML

อุปกรณ์ 6 ชนิด:
  R   = ตัวต้านทาน
  C   = ตัวเก็บประจุ
  L   = ตัวเหนี่ยวนำ
  D   = ไดโอด (ซิลิคอน + Schottky)
  LED = ไดโอดเปล่งแสง (สีแดง..ขาว/น้ำเงิน)
  Z   = ซีเนอร์ไดโอด

เอาต์พุตของ generate_sample() คือ dict ที่เลียนแบบสิ่งที่ tracer ส่งมา:
  {'v': ..., 'i': ..., 'phase': ..., 'A': ..., 'Rr': ...}
โดย v,i,phase เป็นอาเรย์ของตัวอย่างดิบ (หลายรอบ มี noise) และ A,Rr คือ
ค่าตั้งเครื่อง (แอมพลิจูดขับ, ตัวต้านทานช่วง) ที่ tracer แนบมาด้วย
(คีย์ component/health/fault/F/value เป็น label/ข้อมูลประกอบของ synth เท่านั้น)

เปลี่ยน 2026-11-27 — จาก "ค่าเดียวต่อชนิด" เป็น "ทุกค่า" (เป้าโปรเจกต์: บอกได้ว่าอุปกรณ์เสีย
ไม่ว่าค่าจะเท่าไร):
  1) ค่าอุปกรณ์สุ่มแบบ log-uniform ทั้งช่วง (R 100 Ω–300 kΩ, C 1 nF–1000 µF, L 10 mH–10 H)
     แล้วจำลอง "auto-range" แบบที่เครื่องจริงต้องทำ: เลือกความถี่ขับ F และ Rr ให้ |Z|/Rr
     อยู่ราว 1 (วงรีเปิดให้เห็น) — หลัง normalize ใน calibrate.py (V/A, I·Rr/A) ค่าสัมบูรณ์
     หายไป เหลือแค่ |Z|/Rr กับสัดส่วนความสูญเสีย (ESR/X, Rleak/X, Q) ที่กำหนดรูป
  2) fault นิยามเทียบกับ "สเกลของตัวมันเอง" (เช่น ESR = 0.1–0.75×X_C) ไม่ใช่โอห์มตายตัว
     และตั้งแต่ 2026-12-02 ต้องมองเห็นได้ที่ความถี่ที่เครื่องวัดจริง (visible_at): ชิ้นที่ loss ท่วมจน
     ดูเป็น R ดี หรือ Q ยังเท่า L ดี ถูกสุ่มใหม่ เพราะไม่มีรูปทรงไหนบอกได้ว่าเสีย
  3) แบบจำลองการวัดของบอร์ด Case 1 จริง: วัดที่ node A / node B แยกกัน (V = A−B, I = B/Rr),
     noise/offset/quantization ต่อ node, crosstalk ADC, skew ระหว่างช่อง, 40–60 จุดต่อรอบ
     และ spike ของ ADC (ค่ามาจากการวัด 2026-11-26, docs/CASE1_WIRING.md) — สุ่มเป็นช่วงให้ครอบ
     สภาพบอร์ดจริง; ตั้งแต่ 2026-12-02 noise / jitter / spike / จำนวนรอบขึ้นกับความถี่แบบ firmware
     (เฉลี่ย M = 1000/F คู่ต่อจุด, cycles_for) และ A / skew ตามบอร์ด C5/C6 = 1 nF
  4) Zener: fault 'vz_shift' -> 'leak' เพราะเมื่อ Vz สุ่มทั้งช่วง การเลื่อน Vz คือ "ค่าเพี้ยน"
     ซึ่งแยกจากของดีค่าอื่นไม่ได้ด้วยรูปทรง (CLAUDE.md design decision #5)
"""

import numpy as np

VT = 0.02585           # thermal voltage ที่อุณหภูมิห้อง (โวลต์)
NG = 720               # ความละเอียดของกริดเฟส "อุดมคติ" (จุดต่อรอบ)

COMPONENTS = ['R', 'C', 'L', 'D', 'LED', 'Z']

# เมนู fault ของแต่ละชนิด (เฉพาะ fault ที่ "เปลี่ยนรูปทรง" ของ signature จึงตรวจจับ
# ได้จากภาพลายเซ็นโดยตรง — การเพี้ยนค่าต้องใช้ reference เทียบ ไม่รวมในนี้)
FAULTS = {
    'R':   ['open', 'short'],
    'C':   ['open', 'short', 'esr', 'leak'],
    'L':   ['open', 'short', 'dcr', 'shorted_turns'],
    'D':   ['open', 'short', 'reversed', 'degraded'],
    'LED': ['open', 'short', 'reversed', 'degraded'],
    'Z':   ['open', 'short', 'reversed', 'leak'],
}

# ----------------------------------------------------------------------------
# เงื่อนไขทดสอบที่เครื่องเลือกได้ (auto-range)
# ----------------------------------------------------------------------------
# หลัง normalize รูป signature ของ R/C/L ขึ้นกับ |Z|/Rr ที่เงื่อนไขที่เลือกเท่านั้น สองรายการนี้
# จึงกำหนดแค่ว่า "ค่าไหนอยู่ในช่วงวัดได้" — เฟิร์มแวร์ขยับความถี่ออกจากพหุคูณของ 50 Hz ได้
# โดยไม่ต้องเทรนใหม่
# = ความถี่ที่ firmware case1_frontend_mf ทำได้จริง: 1000/M Hz (M = 1, 3, 11, 33, 101, 333, 1000), เลี่ยง
# พหุคูณของ 50 Hz; hardware/autorange.py เลือกจากรายการเดียวกันนี้ด้วย auto_range() ตัวเดียวกัน
TEST_DECIM = (1, 3, 11, 33, 101, 333, 1000)
TEST_FREQS_HZ = tuple(1000.0 / m for m in TEST_DECIM)   # สูง -> ต่ำ (ชอบความถี่สูง: จับเร็ว)
RR_OPTIONS = (220.0, 1000.0, 10000.0, 100000.0)   # บอร์ดมี 220/1k/10k/100k (สายเลือก Rr) — ค่าระบุ
RANGE_BAND = (0.5, 2.0)                           # ยอมรับ |Z|/Rr ในช่วงนี้
DEFAULT_F, DEFAULT_RR = 1000.0, 1000.0            # สารกึ่งตัวนำ + การมองครั้งแรก

VALUE_RANGE = {'R': (100.0, 300e3), 'C': (1e-9, 1e-3), 'L': (10e-3, 10.0)}

# ----------------------------------------------------------------------------
# แบบจำลองการวัด (บอร์ด Case 1 จริง, วัด 2026-11-26)
# ----------------------------------------------------------------------------
HW = dict(
    A_range=(4.3, 5.0),          # แอมพลิจูดที่ node A (V peak): firmware ขับ 4.62-4.66 V (วัด 2026-11-27..12-02);
                                 # เดิม 4-6 V ทำให้ LED น้ำเงินที่ A ~4 V แทบไม่นำไฟ ดูเหมือน LED เสื่อม (2026-12-02)
    node_lsb_v=0.0091,           # 1 count ADC ที่ node A/B (0.806 mV / gain divider 0.0882)
    noise_counts=(3.0, 14.0),    # σ noise ขาวต่อ node ต่อจุดที่ 1 kHz (M = 1): วัดได้ 7-9.5 count (C5/C6 = 1 nF)
    noise_floor_counts=(1.0, 2.5),   # ส่วนที่การเฉลี่ยไม่ลด: firmware เฉลี่ย M = 1000/F คู่ต่อจุด -> σ = √(w²/M + floor²);
                                 # sweep 2026-12-01 (1 nF) ได้ 9 / 5.6 / 3.3 / 2.3 / 2.0 / 1.8 / 1.7 count ที่ M = 1 / 3 / 11
                                 # / 33 / 101 / 333 / 1000 ≈ √(9²/M + 1.7²); เดิม 3-14 ทุกความถี่ = หนักกว่าจริงถึง 8 เท่าที่ 1 Hz
    offset_frac=(0.005, 0.05),   # σ offset DC ค้างหลัง zero-cal ต่อ node (สัดส่วนของ A, log-uniform ต่อชุด): capture จริง R/C
                                 # 38 ชุด |DC| node A ค่ากลาง 43 / p90 174 / สูงสุด 314 mV, node B 13 / 65 / 309 mV (2026-12-02);
                                 # เดิม σ 0.006·A = 28 mV ทำให้ C 100 nF ที่ offset 0.2 V หลุดช่วงที่โมเดลเคยเห็น (on_res)
    crosstalk=(0.0, 0.005),      # node B รับสัญญาณ node A มาเป็นสัดส่วนนี้: firmware DMA วัดได้ 0.07–0.2 %
                                 # (polling รุ่นเก่า ~4 %; ค่าเดิม 0–3 % กลบ soft fault ของ C — 2026-11-28)
    crosstalk_phase_deg=(0.0, 15.0),
    skew_deg=0.5,                # σ ความเหลื่อมของช่อง B เทียบ A (มุมเพี้ยนบน R): C5/C6 = 1 nF วัดได้ ≤ 0.23° ทุกความถี่
                                 # 1 Hz-1 kHz (R 988, sweep 2026-12-01) และ 0.3-0.45° บน 1 kΩ (2026-12-02); เดิม 0.75° (100 pF:
                                 # 0.3-0.6° ที่ 1 kHz, 1.1° ที่ 333 Hz); polling 50 Hz รุ่นเก่า ~2.5°
    phase_offset_deg=1.0,        # ป้ายเฟสเหลื่อมจากคลื่นจริง ±ค่านี้: reader.py หมุนป้ายให้ node A = +A·sin(phase) แล้ว
                                 # (เดิม ±5° ก่อนมีการหมุนนี้)
    amp_err=0.02,                # σ ความคลาดของ A ที่วัดได้
    samples_per_cycle=(40, 60),  # firmware ส่ง 50 จุดต่อรอบ; รอบต่อชุด = cycles_for(F) แบบ hardware/autorange.py
    locked_prob=0.8,             # บอร์ดจริงสุ่มตัวอย่างล็อกกับเฟส: 50 จุด/รอบ ตกที่เฟสเดิมทุกรอบ (วัด 2026-11-27:
                                 # 1 kHz เติม 50 จาก 360 bin, 50 Hz เติม 58) -> ส่วนใหญ่ไม่มี drift
    rate_drift=0.002,            # ที่เหลือ: อัตราสุ่มไม่ลงตัวกับรอบ -> เฟสไหลช้า ๆ เติม bin
    jitter_us=0.8,               # σ ความคลาดเวลาสุ่มตัวอย่างแต่ละจุด (timestamp jitter ~1.4 µs): 0.3° ที่ 1 kHz, ~0 ที่ 1 Hz
    spike_rate=(0.0, 0.01),      # สัดส่วนตัวอย่าง ADC ที่กระโดด (วัดจริง ~0.5% ของจุดเกิน 5σ ที่ 1 kHz)
    spike_counts=(40.0, 110.0),  # ขนาด spike (วัดจริงสูงสุด ~70–100 count); จุดหนึ่งเฉลี่ย M ตัวอย่าง จึงเหลือ /M
    # คลื่นไม่ใช่ไซน์บริสุทธิ์ (2026-12-02): บนบอร์ดจริง harmonic 2-6 ของกระแสอ่านได้ 0.2-1.4 % ของ fundamental ทั้งบน
    # C 100 nF และ R 1k (node A 0.1-0.8 %) แต่ synth เดิมมีแค่ noise (0.12-0.19 %) -> C จริงหลุดช่วงที่โมเดลเคยเห็น
    # (on_res 0.094 vs synth ≤ 0.04) จนตกช่วง REVIEW. มาจากสองที่:
    drive_harmonics=(0.0, 0.006),    # DAC 8 บิต 100 ขั้นต่อรอบ: harmonic 2-5 ของไดรฟ์ (สัดส่วนของ A, เฟสสุ่ม) ผ่าน DUT
                                     # จริง (C ขยาย harmonic k เท่าเมื่อ |Z| ใหญ่กว่า Rr)
    adc_inl_counts=(0.0, 4.0),       # ADC ESP32 ไม่เป็นเชิงเส้น (INL): ต่อช่อง 3 เทอมไซน์เรียบ ขนาดเทอมละนี้ (count)
    adc_inl_period=(600.0, 3000.0),  # คาบของแต่ละเทอมเป็น code ADC (node A ใช้ ~1000 code จาก 4096)
)

# ----------------------------------------------------------------------------
# fault ต้อง "มองเห็นได้" ตรงที่เครื่องวัดจริง (ความถี่ F ที่ auto-range เลือกให้ชิ้นที่เสียแล้ว)
# ----------------------------------------------------------------------------
# 2026-12-02: ESR / Rleak / Q เคยสุ่มเทียบกับ X ที่ความถี่ของ "ของดี" แต่ของเสียมี |Z| ต่างไป auto-range
# จึงเลือกความถี่อื่น: C 17-814 µF ที่ ESR 110-207 Ω ถูกวัดที่ 1 kHz ซึ่ง X_C เหลือไม่กี่โอห์ม = ตัวต้านทานดี
# ทุกประการ, L DCR สูงที่ 1-91 Hz ก็เช่นกัน, shorted turns ที่ 1 kHz ได้ Q 6.6-9 เท่า L ดี. ชิ้นพวกนี้คือ
# ทั้งหมดที่โมเดลพลาดใน high-ESR C (23/23) และ DCR L (10/10): ป้ายผิด ไม่ใช่โมเดลอ่อน. ตอนนี้วัดที่ F แล้ว
# ถ้าไม่เข้าเกณฑ์ข้างล่างก็สุ่มใหม่ ชิ้นที่ loss ท่วมจนดูเป็น R จึงไม่อยู่ในชุดข้อมูล (เครื่องที่ไม่รู้ว่าชิ้นนี้
# ควรเป็น C ก็แยกไม่ได้: มันรายงานค่า R — docs/DESIGN.md)
GOOD_C_DF_MAX = 0.08       # C ดี: tan δ ที่ F ≤ 8 %: เซรามิก 100 nF ของเราอ่านได้ 4.4-5.1 % (รวม ~0.4° ของบอร์ด) และ class II
                           # แรงดันต่ำสูงกว่านั้นได้; เดิม 6 % ทำให้ตัวจริงตกช่วง REVIEW เมื่อ skew ใน synth ลดลง (2026-12-02)
FAULT_C_DF_MIN = 0.12      # ESR / รั่ว: tan δ ที่ F ≥ 12 % (C 100 nF + 150 Ω จริง ~14 % ยังเสีย; leak เดิมเริ่ม 8 % ทับของดี)
GOOD_L_Q_MIN = 8.0         # L ดี: Q ที่ F ≥ 8
FAULT_L_Q_MAX = 3.0        # DCR สูง / รอบลัด: Q ที่ F ≤ 3
REACTIVE_MIN_DEG = 15.0    # C/L ที่มุม |Z| ห่าง 0° ไม่ถึงนี้ ดูเหมือนตัวต้านทาน: แยกจาก R ดีไม่ได้


def cycles_for(F):
    """รอบต่อชุดที่ hardware/autorange.py ใช้ที่ความถี่ F (~3 วินาที, 4-32 รอบ; tests ตรวจว่าตรงกัน)"""
    return int(min(32, max(4, round(3 * F))))


def _loguniform(rng, lo, hi):
    return float(np.exp(rng.uniform(np.log(lo), np.log(hi))))


# ----------------------------------------------------------------------------
# ฟังก์ชันกระแสของอุปกรณ์ไม่เชิงเส้น: คืน (I, dI/dVd) เพื่อใช้แก้ด้วย Newton
# ----------------------------------------------------------------------------
def _diode(Vd, Is, n):
    x = np.clip(Vd / (n * VT), -60, 60)
    e = np.exp(x)
    return Is * (e - 1.0), Is / (n * VT) * e

ZENER_IZT = 20e-3      # 1N5221B-1N5236B ระบุ Vz ที่ IZT = 20 mA
# IR สูงสุดที่ VR = 1 V ตาม datasheet 1N5221B-1N5228B (Vz ระบุ, µA): ของดีรั่วรวมไม่เกินนี้
ZENER_IR_MAX_UA = ((2.4, 100.0), (2.7, 75.0), (3.0, 50.0), (3.3, 25.0), (3.6, 15.0), (3.9, 10.0))


def zener_ir_max(Vz):
    """IR สูงสุดที่ 1 V (A) ตาม datasheet: interpolate แบบ log ระหว่างจุดในตาราง (เดิมใช้สูตร
    100 µA × 0.15^((Vz-2.4)/1.2) ซึ่งต่ำกว่าตาราง 17-23 % ที่ 2.7-3.0 V: รีวิว Gemini 2026-12-02)"""
    v, ua = zip(*ZENER_IR_MAX_UA)
    return float(np.exp(np.interp(Vz, v, np.log(ua)))) * 1e-6


def _zener(Vd, Is, n, Vz, nvt_z, Izt=ZENER_IZT):
    """ไดโอดตรง + ทางย้อนแบบ exponential ที่ให้ |I| = Izt พอดีที่ Vd = -Vz และ I(0) = 0.
    nvt_z = ความนุ่มของเข่า (V): ซีเนอร์แรงดันต่ำนุ่ม (ทะลุแบบ tunnelling) — datasheet ZZK สูงสุด 1200-1900 Ω
    ที่ 0.25 mA = nVT 0.3-0.5 V. 2026-12-02 (รีวิว Gemini): เดิมกระแสย้อน = 1 nA ที่ -Vz ทำให้จุด 1 mA ลึกกว่า Vz
    0.54-0.89 V — ซีเนอร์ 2.4-2.7 V จริงอยู่นอกชุดเทรน; และเดิม I(0) = +1 nA (ไม่ passive)"""
    If, dIf = _diode(Vd, Is, n)
    er = np.exp(np.clip(-(Vd + Vz) / nvt_z, -60, 60))
    e0 = np.exp(max(-Vz / nvt_z, -60.0))
    Ir = -Izt * (er - e0)
    dIr = Izt / nvt_z * er
    return If + Ir, dIf + dIr

def _solve_loadline(Vs, Rtot, cur_fn, iters=60):
    """แก้สมการ load line: Vs = I*Rtot + Vd หา Vd ทุกจุด (เวกเตอร์)

    f(Vd) = Vs - Vd - Rtot*I(Vd) ลดลงทางเดียว (I ของไดโอด/ซีเนอร์เพิ่มตาม Vd) จึงมีรากเดียวใน
    [-|Vs|, |Vs|]: แบ่งครึ่งช่วง 60 รอบ (ละเอียด ~1e-17 V) ไม่มีทางหลุด. 2026-12-02: Newton เดิม
    (ก้าวละไม่เกิน 2 V, 60 รอบ) ไม่ลู่เข้ากับ Schottky n ต่ำ (Vf 0.25-0.38, n 1.0-1.2): กระแสออกมาถึง 6 A
    ทั้งที่วงจรจ่ายได้ไม่เกิน ~6 mA — signature ของ Schottky ราว 15 % ในชุดเทรนเป็นขยะ"""
    lim = np.abs(Vs) + 1e-9
    lo, hi = -lim, lim.copy()
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        I, _ = cur_fn(mid)
        pos = Vs - mid - Rtot * I > 0               # ยังมีแรงดันเหลือ: รากอยู่สูงกว่า mid
        lo = np.where(pos, mid, lo)
        hi = np.where(pos, hi, mid)
    return 0.5 * (lo + hi)

def _Is_for_vf(Vf, n, i_ref=1e-3):
    """คำนวณ Is ให้หัวเข่าอยู่ที่แรงดัน Vf โดยประมาณ (ที่กระแสอ้างอิง i_ref)"""
    return i_ref * np.exp(-Vf / (n * VT))


# ----------------------------------------------------------------------------
# อุปกรณ์เชิงเส้น + auto-range
# ----------------------------------------------------------------------------
def _z_linear(comp, p, f):
    """อิมพีแดนซ์เชิงซ้อนของ R/C/L (พร้อมความสูญเสีย) ที่ความถี่ f"""
    w = 2 * np.pi * f
    if comp == 'R':
        return complex(p['R'], 0.0)
    if comp == 'C':
        z = 1.0 / (1j * w * p['C']) + p.get('esr', 0.0)
        if p.get('rleak'):
            z = 1.0 / (1.0 / z + 1.0 / p['rleak'])
        return z
    return 1j * w * p['L'] + p.get('rs', 0.0)


def auto_range(zfun):
    """
    เลือก (F, Rr) แบบที่เครื่องควรทำ: ไล่จากความถี่สูงไปต่ำ เอาคู่แรกที่ |Z|/Rr อยู่ใน RANGE_BAND
    ถ้าไม่มีคู่ไหนเข้าช่วง (ค่าอยู่นอกช่วงวัด) เอาคู่ที่ใกล้ 1 ที่สุด
    """
    best, best_score = (DEFAULT_F, DEFAULT_RR), np.inf
    for f in TEST_FREQS_HZ:
        zf = abs(zfun(f))
        for rr in RR_OPTIONS:
            r = zf / rr
            if RANGE_BAND[0] <= r <= RANGE_BAND[1]:
                return f, rr
            score = abs(np.log(r)) if 0 < r < np.inf else np.inf
            if score < best_score:
                best, best_score = (f, rr), score
    return best


SHORT_RATIO = 0.1          # |Z|/Rr ที่ Rr เล็กสุดต่ำกว่านี้: ช็อต หรือ C ใหญ่เกินสำหรับความถี่นั้น


def z_model(z, f):
    """|Z| ที่ความถี่ใดก็ได้จากการวัดครั้งเดียว z (โอห์มเชิงซ้อน) ที่ f: R ถ้าเกือบเป็นความต้านทานล้วน
    ไม่งั้น R + C หรือ R + L อนุกรม (ย้ายมาจาก hardware/autorange.py 2026-12-02)"""
    w = 2 * np.pi * f
    r, x = z.real, z.imag
    if abs(x) < 0.1 * abs(z):
        return lambda ff: complex(abs(z), 0.0)
    if x < 0:
        c = -1 / (w * x)
        return lambda ff: complex(r, -1 / (2 * np.pi * ff * c))
    l = x / w
    return lambda ff: complex(r, 2 * np.pi * ff * l)


def tester_range(measure, rr_start=DEFAULT_RR, log=lambda msg: None, replans=2):
    """(F, Rr) ที่เครื่องเลือกให้ชิ้นเชิงเส้น: ตรรกะเดียวที่ hardware/autorange.main รันบนบอร์ด
    measure(F, Rr) -> Z ที่วัดได้ที่นั่น (synth: Z จริง; บอร์ด: capture + lock-in, ย้ายสาย Rr ตามที่ขอ)
      1) วัดนำที่ 1 kHz ด้วย Rr ที่ต่ออยู่ แล้วคาด Z ที่ความถี่อื่นด้วย z_model -> auto_range
      2) ที่ Rr เล็กสุดยังดูช็อต: ดูที่ 1 Hz ว่าเป็น C ใหญ่ไหม
      3) วัดแล้ว |Z|/Rr ยังไม่เข้า RANGE_BAND และเป็น C/L: วางแผนใหม่จากค่าที่เพิ่งวัด (แม่นกว่าค่าที่คาดจาก
         1 kHz) ไม่เกินสองรอบ
    2026-12-02 (รีวิว Gemini): synth เคยเลือก F จาก Z จริงทุกความถี่ แต่เครื่องวัดแค่ 1 kHz — C high-ESR ที่ดูเป็น R
    ที่ 1 kHz ถูกวัดที่ 1 kHz จริง (= R ดี) และ C ≥ 3 µF ที่ Rr 1k ได้สัญญาณแค่ 1-5 % มุมเพี้ยนจนเลือกความถี่ผิด"""
    z = measure(1000.0, rr_start)
    F, Rr = auto_range(z_model(z, 1000.0))
    log(f"plan: {F:.4g} Hz with Rr {Rr:g}")
    z = measure(F, Rr)
    f_low = TEST_FREQS_HZ[-1]
    if Rr == RR_OPTIONS[0] and F > f_low and abs(z) / Rr < SHORT_RATIO:
        log(f"looks like a short at Rr {Rr:g}: checking {f_low:g} Hz for a big capacitor")
        z_low = measure(f_low, Rr)
        if abs(z_low) > 5 * abs(z) and z_low.imag < 0:
            F, Rr = auto_range(z_model(z_low, f_low))
            log(f"opens up at {f_low:g} Hz: plan {F:.4g} Hz, Rr {Rr:g}")
            z = measure(F, Rr)
        else:
            log(f"still {abs(z_low):.3g} ohm at {f_low:g} Hz: not a big capacitor (a short, or a low R)")
    for _ in range(replans):
        r = abs(z) / Rr
        if RANGE_BAND[0] <= r <= RANGE_BAND[1] or abs(z.imag) < 0.1 * abs(z):
            break
        F2, Rr2 = auto_range(z_model(z, F))
        if (F2, Rr2) == (F, Rr):
            break
        log(f"|Z|/Rr {r:.2f} at {F:.4g} Hz: re-plan from this reading -> {F2:.4g} Hz, Rr {Rr2:g}")
        F, Rr = F2, Rr2
        z = measure(F, Rr)
    return F, Rr


def visible_at(comp, fault, z):
    """ชิ้นนี้ (อิมพีแดนซ์ z ที่ความถี่ที่วัด) เข้าเกณฑ์ป้ายของมันไหม: ของดีดูดี, ของเสียเห็นว่าเสีย"""
    if comp == 'R':
        return True
    if z.real < 0 or abs(np.degrees(np.angle(z))) < REACTIVE_MIN_DEG:   # ดูเป็นตัวต้านทาน (หรือไม่ใช่ของ passive)
        return False
    if comp == 'C':
        if z.imag >= 0:
            return False
        df = z.real / -z.imag                                    # tan δ (series หรือ parallel ให้ค่าเดียวกัน)
        return df <= GOOD_C_DF_MAX if fault is None else df >= FAULT_C_DF_MIN
    if z.imag <= 0:
        return False
    q = z.imag / z.real if z.real > 0 else np.inf
    return q >= GOOD_L_Q_MIN if fault is None else q <= FAULT_L_Q_MAX


def _draw_linear(comp, fault, rng):
    """พารามิเตอร์ของชิ้นเชิงเส้นหนึ่งชิ้น (p, ค่าระบุ): loss / fault สุ่มเทียบกับสเกลของตัวมันเอง"""
    lo, hi = VALUE_RANGE[comp]
    value = _loguniform(rng, lo, hi)
    p = {comp: value}

    # สเกลของตัวมันเอง: เงื่อนไขที่เครื่องจะเลือกให้ "ของดีค่านี้"
    f0, _ = tester_range(lambda f, rr: _z_linear(comp, {comp: value}, f))
    if comp == 'C':
        x0 = 1.0 / (2 * np.pi * f0 * value)
        p['esr'] = x0 * _loguniform(rng, 1e-3, GOOD_C_DF_MAX)  # ของดี: DF ≤ 8 %
        if fault == 'esr':
            p['esr'] = x0 * rng.uniform(0.12, 0.75)
        elif fault == 'leak':
            p['rleak'] = x0 * rng.uniform(1.25, 8.3)           # tan δ 12-80 % (เดิม 8-80 %)
    elif comp == 'L':
        q = _loguniform(rng, 8.0, 100.0)                        # ของดี: Q สูง
        if fault == 'dcr':
            q = rng.uniform(0.4, 2.1)
        elif fault == 'shorted_turns':
            p['L'] = value * rng.uniform(0.2, 0.4)              # รอบลัด: L ลด + สูญเสียเพิ่ม
            q = rng.uniform(1.0, 3.0)
        p['rs'] = 2 * np.pi * f0 * p['L'] / q
    return p, value


def _linear_at(comp, p, F, Rr, A, g, drive=()):
    """(v, i) อุดมคติของชิ้นเชิงเส้น p ที่ความถี่ F กับ Rr (เฟเซอร์ + harmonic ของไดรฟ์ที่ k·F)"""
    Zd = _z_linear(comp, p, F)
    Iph = A / (Rr + Zd)                                         # เฟเซอร์กระแส
    i = np.imag(Iph * np.exp(1j * g))
    v = np.imag(Iph * Zd * np.exp(1j * g))
    for k, h, ph in drive:                                      # harmonic ของไดรฟ์ เห็น Z ที่ k·F
        Zk = _z_linear(comp, p, k * F)
        Ik = A * h * np.exp(1j * ph) / (Rr + Zk)
        i = i + np.imag(Ik * np.exp(1j * k * g))
        v = v + np.imag(Ik * Zk * np.exp(1j * k * g))
    return v, i


def _linear_ideal(comp, fault, rng, A, g, tries=200, drive=()):
    for _ in range(tries):
        p, value = _draw_linear(comp, fault, rng)
        # เครื่องไม่รู้ค่าระบุ: วัดนำแล้วเลือกช่วงจากสิ่งที่เห็นจริง (ตัวที่อาจเสียแล้ว) แบบเดียวกับบอร์ด
        F, Rr = tester_range(lambda f, rr: _z_linear(comp, p, f))
        if visible_at(comp, fault, _z_linear(comp, p, F)):
            break
    else:
        raise RuntimeError(f"no {comp} {fault or 'good'} visible at its measuring frequency in {tries} tries")
    v, i = _linear_at(comp, p, F, Rr, A, g, drive)
    return v, i, Rr, F, value


def _nonlinear_ideal(comp, fault, rng, A, Vs):
    Rr = DEFAULT_RR
    if comp == 'D':
        if rng.random() < 0.25:                                 # Schottky
            Vf, n = rng.uniform(0.25, 0.45), rng.uniform(1.0, 1.4)
        else:                                                   # ซิลิคอน
            Vf, n = rng.uniform(0.55, 0.75), rng.uniform(1.5, 2.0)
    elif comp == 'LED':
        Vf, n = rng.uniform(1.6, 3.2), rng.uniform(2.0, 3.0)    # แดง .. น้ำเงิน/ขาว
    else:
        Vf, n = rng.uniform(0.6, 0.75), rng.uniform(1.5, 2.0)
    Is = _Is_for_vf(Vf, n)
    Rs = rng.uniform(200, 800) if fault == 'degraded' else 0.0  # เสื่อม = ความต้านทานอนุกรมสูง

    value = Vf
    if comp == 'Z':
        Vz = rng.uniform(2.4, min(3.9, A / 1.3))                # Vz ตาม datasheet (ที่ 20 mA); A > ~1.3 Vz จึงเห็นเข่า
        value = Vz
        # กระแสย้อนที่ 1 V = หางของเข่า + R ขนาน (Rp). datasheet 1N5221B-1N5228B ยอม IR รวมสูงสุดที่ 1 V =
        # zener_ir_max(Vz) (100 µA ที่ 2.4 V .. 10 µA ที่ 3.9 V): ของดีรวมแล้วไม่เกินนั้น — เข่าที่นุ่มจนหางเกินสเปก
        # ก็ไม่ใช่ของดี จึงสุ่มใหม่. ของเสีย ('leak') = Rp ที่ทำให้รั่ว ≥ 3 เท่าของสเปก และ ≥ 100 µA (Rp ≤ 10 kΩ:
        # node B ≥ 0.1 V = 11 count จึงมองเห็นบนบอร์ดนี้; รั่วที่อ่อนกว่าต่างจากของดีแค่ ~3 count ใต้ noise ~9 count)
        ir_max = zener_ir_max(Vz)
        tail = lambda nvt: ZENER_IZT * (np.exp(-(Vz - 1.0) / nvt) - np.exp(-Vz / nvt))   # หางของเข่าที่ 1 V
        for _ in range(100):
            nvt_z = _loguniform(rng, 0.04, 0.25)                # คม (nz 1.5) .. นุ่มสุดที่ยังผ่าน IR ของตัว 2.4 V
            if tail(nvt_z) <= 0.8 * ir_max:
                break
        if fault == 'leak':
            Rp = _loguniform(rng, 1500.0, min(1.0 / (3 * ir_max), 10e3))
        else:
            Rp = _loguniform(rng, 1.0 / (ir_max - tail(nvt_z)), 1e7)
        base = lambda vd: (lambda I, dI: (I + vd / Rp, dI + 1.0 / Rp))(*_zener(vd, Is, n, Vz, nvt_z))
    else:
        base = lambda vd: _diode(vd, Is, n)

    if fault == 'reversed':
        cur = lambda vd: (lambda I, dI: (-I, dI))(*base(-vd))   # กลับขั้ว: I(vd) = -base(-vd)
    else:
        cur = base

    Vd = _solve_loadline(Vs, Rr + Rs, cur)
    I, _ = cur(Vd)
    v = Vs - I * Rr                                             # แรงดันคร่อม DUT (รวม Rs ภายใน)
    return v, I, Rr, DEFAULT_F, value


# ----------------------------------------------------------------------------
# สร้าง signature อุดมคติ (v, i) บนกริดเฟส NG จุด — หน่วยฟิสิกส์จริง
# ----------------------------------------------------------------------------
def generate_ideal(component, health, rng, A=5.0, drive=()):
    """คืน (v, i, fault, Rr, F, value) บนกริด NG จุด ที่แอมพลิจูดขับ A; drive = harmonic ของไดรฟ์ (k, สัดส่วน, เฟส)"""
    g = np.linspace(0, 2 * np.pi, NG, endpoint=False)
    Vs = A * (np.sin(g) + sum(h * np.sin(k * g + ph) for k, h, ph in drive))
    fault = rng.choice(FAULTS[component]) if health == 'faulty' else None

    # --- open / short เหมือนกันทุกชนิด (auto-range ไปสุดช่วงแล้วยังเป็นเส้นตรง) ---
    if fault == 'open':
        return Vs.copy(), np.zeros_like(Vs), fault, RR_OPTIONS[-1], DEFAULT_F, np.nan
    if fault == 'short':
        return np.zeros_like(Vs), Vs / RR_OPTIONS[0], fault, RR_OPTIONS[0], DEFAULT_F, np.nan

    if component in ('R', 'C', 'L'):
        v, i, Rr, F, value = _linear_ideal(component, fault, rng, A, g, drive=drive)
    else:
        v, i, Rr, F, value = _nonlinear_ideal(component, fault, rng, A, Vs)
    return v, i, fault, Rr, F, value


# ----------------------------------------------------------------------------
# จำลอง "การเก็บข้อมูลดิบ" ผ่าน front end Case 1 (node A / node B -> ADC)
# ----------------------------------------------------------------------------
def generate_sample(component, health, rng, n_raw=None, n_cycles=None):
    A, drive = draw_drive(rng)
    v_ideal, i_ideal, fault, Rr, F, value = generate_ideal(component, health, rng, A, drive)
    raw = board_capture(v_ideal, i_ideal, Rr, F, A, rng, n_raw, n_cycles)
    raw.update(component=component, health=health, fault=fault, F=F, value=value)
    return raw


def draw_drive(rng):
    """แอมพลิจูดขับ A และ harmonic 2-5 ของไดรฟ์ (k, สัดส่วน, เฟส) ของ capture หนึ่งชุด"""
    A = rng.uniform(*HW['A_range'])
    return A, tuple((k, rng.uniform(*HW['drive_harmonics']), rng.uniform(0, 2 * np.pi)) for k in range(2, 6))


def board_capture(v_ideal, i_ideal, Rr, F, A, rng, n_raw=None, n_cycles=None):
    """capture หนึ่งชุดผ่านบอร์ด Case 1 (node A / node B -> ADC) ของสัญญาณอุดมคติบนกริด NG จุด:
    คืน raw dict {v, i, phase, A, Rr} แบบที่ hardware/reader.py ส่งให้ pipeline"""
    hw = HW
    g = np.linspace(0, 2 * np.pi, NG, endpoint=False)
    node_b = i_ideal * Rr                   # คร่อม Rr (follower D อ่าน)
    node_a = v_ideal + node_b               # ไดรฟ์ (follower C อ่าน): v_ideal = node_a − node_b

    M = max(1, int(round(1000.0 / F)))      # คู่ ADC ที่ firmware เฉลี่ยต่อจุด (decim) ที่ความถี่นี้
    if n_cycles is None:                    # autorange ใช้ cycles_for(F); ช่อง board ใช้ 16 ที่ 1 kHz
        c = cycles_for(F)
        n_cycles = int(rng.integers(max(4, c // 4), c + 1))
    if n_raw is None:
        n_raw = n_cycles * int(rng.integers(hw['samples_per_cycle'][0], hw['samples_per_cycle'][1] + 1))
    locked = rng.random() < hw['locked_prob']
    drift = 1.0 if locked else 1.0 + rng.uniform(-hw['rate_drift'], hw['rate_drift'])
    start = rng.uniform(0, 2 * np.pi)                     # เฟสของจุดแรกไม่แน่นอน
    drive_phase = start + (2 * np.pi * n_cycles * drift / n_raw) * np.arange(n_raw)   # เฟสที่ "รู้" จากนาฬิกา
    deg = np.pi / 180
    off = rng.uniform(-hw['phase_offset_deg'], hw['phase_offset_deg']) * deg
    skew = rng.normal(0, hw['skew_deg']) * deg
    jit = rng.normal(0, hw['jitter_us'] * 1e-6 * F * 2 * np.pi, n_raw)
    qa = (drive_phase + off + jit) % (2 * np.pi)
    qb = (drive_phase + off + jit + skew) % (2 * np.pi)

    a = np.interp(qa, g, node_a, period=2 * np.pi)
    b = np.interp(qb, g, node_b, period=2 * np.pi)
    xt = rng.uniform(*hw['crosstalk'])
    b = b + xt * A * np.sin(qa + rng.uniform(*hw['crosstalk_phase_deg']) * deg)

    lsb = hw['node_lsb_v']
    for arr in (a, b):
        code = arr / lsb                     # INL เป็นฟังก์ชันของ code ADC; ที่ code 0 (สิ่งที่ zero-cal วัด) = 0
        for _ in range(3):
            ph = rng.uniform(0, 2 * np.pi)
            arr += lsb * rng.uniform(*hw['adc_inl_counts']) * (
                np.sin(2 * np.pi * code / _loguniform(rng, *hw['adc_inl_period']) + ph) - np.sin(ph))
        sigma = np.hypot(rng.uniform(*hw['noise_counts']) / np.sqrt(M), rng.uniform(*hw['noise_floor_counts']))
        arr += rng.normal(0, sigma * lsb, n_raw)
        arr += rng.normal(0, _loguniform(rng, *hw['offset_frac']) * A)
        hit = rng.random(n_raw) < min(1.0, M * rng.uniform(*hw['spike_rate']))   # spike ใน M ตัวอย่างของจุด
        arr[hit] += rng.choice([-1.0, 1.0], hit.sum()) * rng.uniform(*hw['spike_counts'], hit.sum()) * lsb / M
    a = np.round(a / lsb) * lsb
    b = np.round(b / lsb) * lsb

    v = a - b
    i = b / Rr
    A_meas = A * (1.0 + rng.normal(0, hw['amp_err']))
    phase = drive_phase % (2 * np.pi)
    return dict(v=v, i=i, phase=phase, A=A_meas, Rr=Rr)


def make_dataset(n_good=120, n_faulty=120, seed=0):
    """สร้างชุดข้อมูลทั้งหมด: คืน list ของ raw samples"""
    rng = np.random.default_rng(seed)
    data = []
    for comp in COMPONENTS:
        for _ in range(n_good):
            data.append(generate_sample(comp, 'good', rng))
        for _ in range(n_faulty):
            data.append(generate_sample(comp, 'faulty', rng))
    rng.shuffle(data)
    return data


if __name__ == '__main__':
    rng = np.random.default_rng(1)
    for comp in COMPONENTS:
        for _ in range(3):
            s = generate_sample(comp, 'good', rng)
            print(f"{comp:4s} good value={s['value']:.3g}  F={s['F']:g} Hz  Rr={s['Rr']:g}  "
                  f"v[{s['v'].min():+.2f},{s['v'].max():+.2f}] i[{s['i'].min()*1e3:+.3f},{s['i'].max()*1e3:+.3f}] mA")
        sf = generate_sample(comp, 'faulty', rng)
        print(f"{comp:4s} fault({sf['fault']}) Rr={sf['Rr']:g}")
