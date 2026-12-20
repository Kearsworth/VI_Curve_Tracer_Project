# ใช้บอร์ดบน Windows จาก clone ใหม่ (ไม่ต้องมี tmux)

หน้านี้เขียนไว้สำหรับคนที่ fork repo ไปใช้บอร์ดบน Windows

เครื่องของเจ้าของ repo ใช้ "ช่อง board" ใน tmux (`tools/board_page.py`) งานที่ต้องใช้ทำได้ครบด้วยสคริปต์ใน `hardware/` ตามขั้นตอนในหน้านี้ หรือจะเปิดช่อง board บน Windows ก็ได้ (ข้อ 9, มีใน repo ตั้งแต่ 2026-12-20)

**ตรวจอะไรไปแล้วบ้าง (2026-12-10):**
- ทำสำเนา repo ที่แปลง line ending เป็นแบบ Windows (CRLF แบบที่ Git for Windows checkout ให้) แล้ว:
  - เทรนโมเดลใหม่จากศูนย์ได้
  - `eval_real.py` ได้ 53/53
  - เทสต์ฝั่งบอร์ดผ่าน 274 ข้อ
- ทุก package ใน `requirements-lock.txt` มี wheel ของ Python 3.14 บน Windows ทั้ง x64 และ ARM64
- **ยังไม่ได้ลองกับเครื่อง Windows จริงที่ต่อบอร์ด** ถ้าเจออะไรแปลก ดูข้อ 6

## 1. ติดตั้งโปรแกรม (ครั้งเดียว)

1. **Python 3.14**
   - ดาวน์โหลด **Python install manager** จาก python.org/downloads (หรือ "Python Install Manager" ใน Microsoft Store ซึ่งเป็นตัวเดียวกัน) แล้วติดตั้ง
   - เปิด PowerShell หน้าต่างใหม่ แล้วพิมพ์ `py install 3.14`
   - ต้องเป็น 3.14 เพราะ `requirements-lock.txt` ล็อกเวอร์ชัน package ไว้สำหรับ 3.14
2. **Git for Windows** (git-scm.com) หรือ GitHub Desktop ไว้ clone repo
3. **ไดรเวอร์ USB ของบอร์ด** บอร์ดเป็น ESP32 DevKit V1 ที่ใช้ชิป USB รุ่น CP2102
   - เสียบบอร์ด แล้วเปิด Device Manager → Ports (COM & LPT)
   - ต้องเห็นบรรทัด "Silicon Labs CP210x USB to UART Bridge (COMx)"
   - ถ้าไม่เห็น หรือมีเครื่องหมายสีเหลือง ให้ติดตั้ง "CP210x Universal Windows Driver" จากเว็บ Silicon Labs
4. **สาย USB ที่ส่งข้อมูลได้** (ฝั่งบอร์ดเป็น micro-USB) ถ้าใช้สายที่ชาร์จได้อย่างเดียว Windows จะมองไม่เห็นบอร์ด

## 2. เอาโค้ดลงเครื่องและติดตั้ง package (ครั้งเดียว)

- พิมพ์ทุกคำสั่งในหน้านี้ใน **PowerShell** (ใน Windows Terminal) และต้องอยู่ในโฟลเดอร์ของ repo
- ไม่ต้อง activate venv ให้เรียก `.venv\Scripts\python` ตรงๆ จะได้ไม่ติดปัญหา Windows บล็อก `Activate.ps1`

```powershell
cd ~
git clone https://github.com/<บัญชีของคุณ>/VI_Curve_Tracer_Project.git
cd VI_Curve_Tracer_Project
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-lock.txt
```

ถ้า fork ไว้นานแล้ว ให้กด **Sync fork** ในหน้า GitHub ของ fork ก่อน แล้วค่อยรัน `git pull`

## 3. เตรียมโมเดลและ zero-cal (ครั้งเดียว)

```powershell
.venv\Scripts\python vi_ml\train.py
copy hardware\captures\2026-12-01_mf1k_zero_ref_noDUT_1nF.txt tools\zero_capture.txt
```

**โมเดล:**
- `vi_ml\models\` ไม่ได้อยู่ใน repo ครั้งแรกต้องเทรนเอง (บน Mac ใช้ 44 วินาที)
- ถ้าดึงโค้ดใหม่ทีหลังแล้วโปรแกรมไม่ยอมใช้โมเดล (บอกว่า extractor ไม่ตรง) ให้รันบรรทัดแรกอีกรอบ

**zero-cal:**
- คือ capture ที่วัดตอนไม่มีชิ้นส่วนเสียบอยู่ ใช้แก้ offset ของ ADC บนบอร์ดตัวนี้
- สคริปต์อ่านไฟล์นี้จาก `tools\zero_capture.txt` ซึ่งไม่ได้อยู่ใน repo
- ไฟล์ที่ copy มาเป็นไฟล์เดียวกับที่เครื่องเจ้าของ repo ใช้อยู่ตอนนี้
- ลองเล่นซ้ำ capture จริงทั้ง 64 ไฟล์แล้ว:
  - ไม่ใช้ zero-cal เลย: คำตัดสินเปลี่ยนไป 3 ไฟล์
  - ใช้ไฟล์นี้กับทุกไฟล์: ไม่มีคำตัดสินไหนเปลี่ยน

## 4. เช็กว่าติดตั้งถูก (ยังไม่ต้องต่อบอร์ด)

```powershell
.venv\Scripts\python hardware\eval_real.py
.venv\Scripts\python hardware\demo_replay.py
```

- `eval_real.py`: บรรทัดท้าย ๆ ต้องขึ้นว่า `53/53 verdicts correct`
- `demo_replay.py` เปิดหน้าต่างกราฟให้ไล่ดู capture จริงทีละชิ้น
  - ปุ่มลูกศรขวาหรือ space = ชิ้นถัดไป, q = ออก
  - ถ้าไม่มีหน้าต่างขึ้นมา ให้รัน `.venv\Scripts\python hardware\demo_replay.py --save demo_png` แล้วเปิดดูรูปในโฟลเดอร์ `demo_png`

## 5. วัดชิ้นส่วนด้วยบอร์ด

**ไฟเลี้ยง:** เสียบ USB อย่างเดียวพอ บอร์ดได้ไฟ 5 V จาก USB แล้วโมดูล DD1718PA แปลงเป็น ±15 V ให้ op-amp

**ก่อนรันครั้งแรก:** เสียบสายเลือก Rr ไว้ที่ตำแหน่ง **1k**
- สคริปต์จำตำแหน่งสายไว้ใน `tools\board_settings.json` ซึ่งจะถูกสร้างเองตอนย้ายสายครั้งแรก
- ถ้ายังไม่มีไฟล์นี้ สคริปต์จะถือว่าสายอยู่ที่ 1k

**ไดโอด, LED และ Zener ต้องเสียบให้ถูกขั้ว:** แอโนดอยู่ที่ node A แคโทดอยู่ที่ node B
- ไดโอดและ Zener: ฝั่งที่มีแถบไว้ที่ node B
- LED: ขายาวไว้ที่ node A ขาสั้นไว้ที่ node B
- ถ้าเสียบกลับด้าน เครื่องจะตอบ `FAULTY` เพราะโมเดลนับการกลับขั้วเป็นความเสียหายแบบหนึ่ง (`reversed`) ทั้งที่ตัวชิ้นส่วนอาจไม่ได้เสีย

ทุกครั้งที่เปิด PowerShell ใหม่ ให้เข้าโฟลเดอร์ repo ก่อนด้วย `cd ~\VI_Curve_Tracer_Project` แล้ววัดทีละชิ้นแบบนี้:
1. เสียบชิ้นส่วนลงช่อง DUT ระหว่าง node A กับ node B
2. รันคำสั่ง
   ```powershell
   .venv\Scripts\python hardware\autorange.py
   ```
3. ถ้าโปรแกรมขอให้ย้ายสายเลือก Rr ไปตัวอื่น ให้ย้ายตามแล้วกด Enter
4. ดูผล:
   - บรรทัด `[4]` บอกความถี่ ตำแหน่ง Rr และค่าที่วัดได้
   - บรรทัดที่ขึ้นต้นด้วย `=>` คือคำตัดสิน
5. ชิ้นต่อไป: เปลี่ยนชิ้นแล้วรันคำสั่งเดิม (กดลูกศรขึ้นแล้ว Enter)
   - ไม่ต้องย้ายสายกลับเอง รอบถัดไปจะเริ่มจากตำแหน่งที่สายอยู่
   - บางครั้งท้ายผลจะมีข้อความว่า "ย้ายกลับ 1k ก่อนวัดไดโอด/LED ในช่อง board" ข้อความนี้ใช้กับช่อง board บนเครื่องเจ้าของ repo เท่านั้น ถ้าใช้ `autorange.py` ไม่ต้องทำตาม เพราะโปรแกรมจะขอให้ย้ายสายเองเมื่อจำเป็น

| คำตัดสิน | ความหมาย |
|---|---|
| `GOOD` | ชิ้นส่วนดี |
| `FAULTY` | ชิ้นส่วนเสีย รวมถึงวงจรเปิด (open) และช็อต (short) |
| `OUT_OF_RANGE` | ค่าอยู่นอกช่วงที่ตัดสินได้ (ตัวต้านทานประมาณ 55 Ω ถึง 400 kΩ): บอกค่าที่วัดได้ แต่ไม่ตัดสินว่าดีหรือเสีย |
| `REVIEW` | โมเดลไม่แน่ใจ (p_faulty 0.3–0.7) ให้คนดูเองหรือวัดซ้ำ |

**ถ้าย้ายสาย Rr เองโดยที่โปรแกรมไม่ได้ขอ** (หรือกด Ctrl+C หลังย้ายสายไปแล้วแต่ยังไม่ได้กด Enter) ต้องบอกตำแหน่งใหม่ตอนรันด้วย `--rr`
- ใช้ได้ 4 ค่า: `--rr 220`, `--rr 1000`, `--rr 10000`, `--rr 100000`
- สคริปต์จะเปลี่ยนเป็นค่าที่วัดจริงในวงจรของตำแหน่งนั้นให้เอง คือ 217.6 / 1022 / 10290 / 101300 Ω ตามลำดับ
- ถ้าบอกตำแหน่งผิด ค่าที่อ่านได้จะผิดไปตามสัดส่วนของสองตำแหน่งนั้น และไม่มีอะไรเตือน เพราะในข้อมูลที่วัดไม่มีอะไรบอกเลยว่าสายเสียบอยู่ตำแหน่งไหน

**ห้ามวัดของพวกนี้:**
- ตัวเก็บประจุชนิดมีขั้ว (electrolytic, แทนทาลัม) เพราะไฟ AC ของเครื่องจะจ่ายกลับขั้วให้มันครึ่งหนึ่งของเวลา
- ชิ้นส่วนที่ยังอยู่ในวงจร หรือยังมีไฟเลี้ยงอยู่

อย่าเปลี่ยนชิ้นส่วนหรือย้ายสาย Rr ระหว่างที่โปรแกรมกำลังวัด ให้รอจนโปรแกรมจบ หรือจนขึ้นข้อความขอให้ย้ายสาย

**ไฟล์ผล** (อยู่ใน `tools\` และไม่ขึ้น git):
- `last_capture.txt` = ข้อมูลดิบของ capture ล่าสุด ถูกเขียนทับทุกครั้งที่วัด ถ้าผลดูแปลก ให้ copy เก็บไว้ก่อนวัดชิ้นถัดไป เช่น `copy tools\last_capture.txt tools\weird_01.txt`
- `board.log` = สรุปผลทุกครั้งที่วัด
- ถ้าผลดูแปลก ส่ง `board.log` กับไฟล์ที่เก็บไว้ให้เจ้าของ repo ดู

เล่นซ้ำ capture ล่าสุดโดยไม่ต้องต่อบอร์ด ให้ใส่ค่า Rr ตามที่บรรทัด `[4]` บอก:

```powershell
.venv\Scripts\python hardware\reader.py --file tools\last_capture.txt --frontend --rr 1022 --zero tools\zero_capture.txt --verify
```

## 6. ปัญหาที่อาจเจอ

| อาการ | วิธีแก้ |
|---|---|
| `board not found on USB` | เช็กไดรเวอร์กับสาย USB ตามข้อ 1 ข้อย่อย 3–4, เสียบเข้าพอร์ตของเครื่องตรงๆ ไม่ผ่าน hub หรือบอกพอร์ตเองด้วย `--port COM5` (ดูเลข COM ใน Device Manager) |
| `could not open port` หรือ `Access is denied` | มีโปรแกรมอื่นเปิดพอร์ตค้างอยู่ เช่น Serial Monitor ของ Arduino IDE หรือหน้าต่างอื่นที่รันสคริปต์ค้างไว้ Windows ให้เปิดพอร์ตได้ทีละโปรแกรม ปิดโปรแกรมนั้นแล้วรันใหม่ |
| `py` ไม่รู้จักคำสั่ง หรือขึ้นว่า can't open file | ติดตั้ง Python install manager ตามข้อ 1 แล้วเปิด PowerShell ใหม่ ถ้ายังไม่หาย อาจมี "Python launcher" ตัวเก่าค้างอยู่ ให้ถอนออกที่ Installed apps |
| `UnicodeEncodeError` หรือภาษาไทยเพี้ยน | รันใน PowerShell หรือ Windows Terminal อย่าใช้ Git Bash ถ้าจะส่งผลลงไฟล์ (เช่น `> out.txt`) ให้รัน `setx PYTHONUTF8 1` หนึ่งครั้ง แล้วเปิดหน้าต่างใหม่ |
| `Could not open requirements file` | fork ยังเป็นโค้ดเวอร์ชันเก่า กด Sync fork แล้วรัน `git pull` |
| `No such file or directory` ที่มีคำว่า `meta.joblib` | ยังไม่ได้เทรนโมเดลตามข้อ 3 |
| `trained with a different calibrate.py / features.py` | โค้ดเปลี่ยนหลังเทรน (มักเกิดหลังอัปเดต) รัน `.venv\Scripts\python vi_ml\train.py` อีกรอบ |
| ขึ้นว่า `no zero-cal capture` | ยังไม่ได้ copy zero-cal ตามข้อ 3 |
| ไดโอดหรือ LED ที่น่าจะดีได้ `FAULTY` | เช็กขั้วตามข้อ 5 |
| ค่าที่อ่านได้ผิดเป็นสัดส่วนทุกชิ้น (เช่น เพี้ยนไป 10 เท่า) | สายเลือก Rr ไม่ได้อยู่ตำแหน่งที่สคริปต์คิด ดู Rr ในบรรทัด `[4]` แล้วรันใหม่ด้วย `--rr` และตำแหน่งจริง |
| `dropped samples` ขึ้นซ้ำๆ จนโปรแกรมหยุด | เครื่องอ่านข้อมูลจากบอร์ดไม่ทัน ปิดโปรแกรมที่กินเครื่องหนักๆ แล้วลองใหม่ |

## 7. อัปโหลดเฟิร์มแวร์ใหม่ (ไม่จำเป็น)

บอร์ดมีเฟิร์มแวร์ `case1_frontend_mf` อยู่แล้ว ปกติไม่ต้องอัปโหลดใหม่ ถ้าจำเป็นต้องทำ:
1. ใน Arduino IDE 2 เปิด Boards Manager แล้วติดตั้ง **esp32 by Espressif Systems เวอร์ชัน 3.3.12** (เวอร์ชันที่ใช้ build อยู่ ส่วน 4.x ยังไม่ได้ลอง)
2. Tools → Board เลือก **DOIT ESP32 DEVKIT V1** และ Port เลือก COM ของบอร์ด
3. เปิดไฟล์ `firmware\esp32\case1\case1_frontend_mf\case1_frontend_mf.ino` แล้วกด Upload
4. ปิด Serial Monitor ก่อนรันสคริปต์ Python

## 8. ต่างจากเครื่องเจ้าของ repo ตรงไหน

ช่อง board บน Mac (`tools/board_page.py`) ก็เรียกสคริปต์ชุดเดียวกันนี้ บน Windows จะเปิดช่อง board เองก็ได้ (ข้อ 9) หรือใช้สคริปต์ตรงๆ ตามตารางนี้

| ช่อง board | บน Windows |
|---|---|
| `auto` | `hardware\autorange.py` |
| `rr <ตำแหน่ง>` | ตัวเลือก `--rr` ของ `autorange.py` |
| `zero` | ใช้ไฟล์ zero-cal ที่มีอยู่แล้วตามข้อ 3 |
| กด Enter (capture ที่ Rr ตอนนั้นแล้ว verify), `sweep`, `drift`, `samepin`, `heldout` | งานทดสอบของเจ้าของ repo ไม่ต้องใช้ |

## 9. ช่อง board บน Windows (ทางเลือก)

`tools\board_page.py` (ช่อง board), `tools\show_last.py` (หน้าจอผลล่าสุด) และ `tools\live_dashboard.py` (หน้าจอนำเสนอ) อยู่ใน repo แล้ว ใช้แทนการรัน `autorange.py` ทีละครั้ง และเปิดผลเป็นกราฟได้ เตรียมเครื่องตามข้อ 1–3 ก่อน แล้วรัน:

```powershell
.venv\Scripts\python tools\board_page.py
```

ขึ้น `board>` แล้วพิมพ์คำสั่ง:

| คำสั่ง | ทำอะไร |
|---|---|
| `auto` | วัดแบบเดียวกับ `hardware\autorange.py` ในข้อ 5 (ขอให้ย้ายสาย Rr เมื่อจำเป็น) |
| `show` | เปิดหน้าต่างผลของการวัดล่าสุด: V-I loop, รูปคลื่นดิบ, ค่าที่วัดได้ และคำตอบ (กด q ปิด) |
| `dash` | หน้าจอสำหรับนำเสนอ วาดใหม่ทุกครั้งที่ `auto` หรือ Enter จบ (กด q ปิด) |
| `rr 1k` | บอกตำแหน่งสาย Rr เมื่อย้ายเองโดยโปรแกรมไม่ได้ขอ: `rr 220`, `rr 1k`, `rr 10k`, `rr 100k` |
| Enter (บรรทัดว่าง) | capture ที่ Rr ตอนนั้นแล้ว verify โดยไม่เลือกความถี่ให้ ปกติใช้ `auto` |
| `port COM5` | ถ้าโปรแกรมหาบอร์ดเองไม่เจอ (`port auto` = กลับไปหาเอง) |
| `help` | คำสั่งทั้งหมด |
| Ctrl+Z แล้ว Enter | ออก |

ผลทุกครั้งเขียนลง `tools\board.log` และ `tools\last_capture.txt` เหมือนข้อ 5

**ต่างจากบน Mac:**
- `up` ใช้ไม่ได้ (เรียกสคริปต์ของเครื่องเจ้าของ repo) ให้อัปโหลดด้วย Arduino IDE ตามข้อ 7
- ไม่มี tmux จึงไม่มีช่อง serial ที่หยุดเองตอนวัด ถ้าเปิด `.venv\Scripts\python tools\board_page.py --serial` ไว้อีกหน้าต่างเพื่อให้ `dash` ขยับตลอดเวลา ต้องกด Ctrl+C ในหน้าต่างนั้นก่อนพิมพ์ `auto` หรือ Enter (Windows ให้เปิดพอร์ตได้ทีละโปรแกรม ไม่งั้นจะขึ้น `cannot open COM…`) วัดเสร็จแล้วกด Enter ในหน้าต่างนั้นเพื่อต่อใหม่ ถ้าไม่เปิดหน้าต่าง serial เลย `dash` ก็ยังอัปเดตหลังทุก `auto`
- **ยังไม่ได้ลองบนเครื่อง Windows จริง** (ตรวจบน Mac แล้ว) ถ้าเจอ error ให้ส่งข้อความทั้งหมดกับ `tools\board.log` ให้เจ้าของ repo
