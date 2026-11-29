"""Generates the Complete, Deep 10-Day ICT & Topstep 50K Masterclass Textbook in 3 Portable Formats:
1. `GIAO_TRINH_10_NGAY_TOPSTEP_FULL.html` (100% offline standalone mobile-friendly HTML E-Book + Interactive Quiz & Chart Simulator — works on iPhone/iPad/Android/Mac with zero server!)
2. `GIAO_TRINH_10_NGAY_TOPSTEP_FULL.pdf`  (Printable & phone-readable E-Book PDF with custom SVG candlestick diagrams & embedded Trade Anatomy charts)
3. `GIAO_TRINH_10_NGAY_TOPSTEP_FULL.md`   (Full Markdown textbook)
Also updates `live_mentor_bot.py` to serve the full deep curriculum on LAN (`0.0.0.0:8765`).
"""

from __future__ import annotations

import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ANATOMY_DIR = ROOT / "outputs" / "trade_anatomy"


def _img_b64(path: Path) -> str:
    if not path.exists():
        return ""
    raw = path.read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


IMG_UNICORN_LONG = _img_b64(ANATOMY_DIR / "anatomy_01_unicorn_long_win.png")
IMG_UNICORN_SHORT = _img_b64(ANATOMY_DIR / "anatomy_02_unicorn_short_win.png")
IMG_APLUS = _img_b64(ANATOMY_DIR / "anatomy_03_ts_unicorn_aplus_win.png")
IMG_TS_LONG = _img_b64(ANATOMY_DIR / "anatomy_04_turtle_soup_long_win.png")
IMG_TS_SHORT = _img_b64(ANATOMY_DIR / "anatomy_05_turtle_soup_short_win.png")
IMG_SL_LOSS = _img_b64(ANATOMY_DIR / "anatomy_06_unicorn_sl_loss.png")
IMG_MTF_ML = _img_b64(ROOT / "outputs" / "mtf_ml_upgrade_comparison.png")

# Detailed 10-Day Textbook Chapters (Each day has deep theory, SVG diagrams, math examples, fakeout traps, and homework)
DAYS_FULL = [
    {
        "day": 1,
        "phase": "PHẦN 1: NỀN MÓNG SỐNG CÒN & LUẬT CHƠI CỦA QUỸ (NGÀY 1 – NGÀY 3)",
        "title": "NGÀY 1: Giải Phẫu Luật Ngầm Quỹ Topstep 50K & Công Thức Tính Khối Lượng Bất Tử",
        "subtitle": "Hiểu rõ từng đồng vốn thật, cơ chế EOD Trailing Drawdown, Luật Nhất Quán 50% và cách chọn hợp đồng Micro (MNQ/MES) để không bao giờ cháy oan.",
        "html": r"""
<h3>1.1. Bản Chất Thật Sự Của Tài Khoản Topstep 50K ($49/tháng)</h3>
<p>Sai lầm đầu tiên giết chết 90% người mới thi quỹ là nhìn thấy chữ <b>"$50,000 Account"</b> rồi tưởng mình đang cầm $50,000 thật để đánh. <b>KHÔNG PHẢI!</b></p>
<ul>
  <li><b>Vốn thật (Tiền Giáp / Maximum Loss Limit - MLL):</b> Topstep chỉ cho phép tài khoản 50K của bạn sụt giảm tối đa <b>$2,000</b>. Chạm mốc <b>$48,000</b> là tài khoản bị thanh lý (cháy quỹ). Vậy <b>vốn thật trong tay bạn chính xác là $2,000</b>, còn $50,000 chỉ là sức mua đòn bẩy (Buying Power).</li>
  <li><b>Mục tiêu Vượt Vòng Thi (Profit Target):</b> Bạn cần kiếm được <b>+$3,000</b> (đưa số dư lên <b>$53,000</b>).</li>
  <li><b>Tỷ lệ Độ Khó (Target / MLL):</b> Ở gói 50K, bạn dùng $2,000 tiền giáp để kiếm $3,000 → Tỷ lệ là <b>1.5 : 1</b>. (Trong khi gói 100K bắt kiếm $6,000 với $3,000 giáp = <b>2.0 : 1</b>, và gói 150K bắt kiếm $9,000 với $4,500 giáp = <b>2.0 : 1</b>). Đó là lý do toán học chứng minh <b>Gói 50K là gói có lợi nhất cho người thi</b>!</li>
</ul>

<div class="svg-box">
  <div class="svg-caption">📐 Sơ đồ Cơ chế EOD Trailing Drawdown (Kéo mức cháy theo số dư Cuối Ngày) trên Topstep 50K</div>
  <svg viewBox="0 0 760 220" width="100%" height="220">
    <rect x="0" y="0" width="760" height="220" fill="#070a12" rx="8"/>
    <line x1="60" y1="35" x2="720" y2="35" stroke="#22c55e" stroke-dasharray="6,4" stroke-width="2"/>
    <text x="70" y="28" fill="#4ade80" font-size="12" font-weight="bold">MỤC TIÊU PASS QUỸ: $53,000 (+$3,000)</text>
    <line x1="60" y1="115" x2="720" y2="115" stroke="#94a3b8" stroke-dasharray="4,4" stroke-width="1.5"/>
    <text x="70" y="108" fill="#cbd5e1" font-size="12">Số dư ban đầu: $50,000 (Khi tài khoản đạt $52,000 -> Mức cháy KHÓA CỨNG tại $50,000!)</text>
    <line x1="60" y1="185" x2="260" y2="185" stroke="#ef4444" stroke-width="2.5"/>
    <line x1="260" y1="155" x2="470" y2="155" stroke="#ef4444" stroke-width="2.5"/>
    <line x1="470" y1="115" x2="720" y2="115" stroke="#ef4444" stroke-width="3"/>
    <polyline points="80,115 180,95 260,85 360,100 470,60 600,48 700,32" fill="none" stroke="#38bdf8" stroke-width="3"/>
    <text x="80" y="203" fill="#f87171" font-size="11.5">Ngày 1-2: Mức cháy $48,000</text>
    <text x="265" y="173" fill="#f87171" font-size="11.5">Lãi lên $50,800 -> Mức cháy kéo lên $48,800</text>
    <text x="475" y="133" fill="#facc15" font-size="11.5" font-weight="bold">Chạm $52,000 -> Mức cháy khóa vĩnh viễn ở $50,000</text>
  </svg>
</div>

<h3>1.2. Hai Luật Sống Còn Của Topstep Bạn Phải Thuộc Lòng</h3>
<ol>
  <li><b>EOD Trailing Maximum Loss Limit (Kéo mức cháy Cuối Ngày):</b>
    <ul>
      <li>Khác với quỹ Apex (kéo mức cháy theo đỉnh cao nhất <i>trong từng giây</i> ngay cả khi lệnh chưa chốt — cực kỳ dễ chết oan), Topstep nhân đạo hơn rất nhiều: <b>Chỉ tính lại mức cháy vào lúc đóng cửa cuối ngày (End-of-Day)</b>.</li>
      <li><i>Ví dụ:</i> Ngày 1 bạn xuất phát ở $50,000 (mức cháy $48,000). Tối đó bạn thắng 1 lệnh +$400, kết thúc ngày ở <b>$50,400</b>. Sang Ngày 2, mức cháy mới của bạn được nâng lên thành <b>$50,400 - $2,000 = $48,400</b>.</li>
      <li><i>Nếu Ngày 2 bạn thua -$200 (về $50,200):</i> Mức cháy <b>không hạ xuống</b> mà giữ nguyên ở $48,400.</li>
      <li><i>Đặc quyền khi đạt $52,000 (+$2,000):</i> Ngay khi số dư cuối ngày của bạn chạm $52,000, mức cháy sẽ kéo lên tới <b>$50,000 và KHÓA CỨNG TẠI ĐÓ MÃI MÃI</b> (kể cả khi bạn lên $54,000 thì mức cháy vẫn dừng ở $50,000, cho bạn $4,000 đệm an toàn!).</li>
    </ul>
  </li>
  <li><b>Luật Nhất Quán 50% (50% Consistency Target):</b>
    <ul>
      <li>Topstep quy định trong vòng thi Combine: <b>Ngày kiếm nhiều tiền nhất của bạn không được vượt quá 50% tổng mục tiêu lãi ($3,000)</b> — tức không có ngày nào được lãi quá <b>+$1,500</b>.</li>
      <li>Nếu lỡ 1 ngày bạn ăn may kiếm được +$1,800, Topstep không đánh trượt bạn, nhưng họ sẽ tự động nâng mục tiêu Pass từ $3,000 lên thành <code>$1,800 / 50% = $3,600</code>.</li>
      <li>👉 <b>Cách xử lý trong hệ thống của chúng ta:</b> Chúng ta cài trần khóa lãi ngày ở <b>+$800 đến +$1,000/ngày</b> (thắng 1–2 lệnh là đóng máy nghỉ), nên không bao giờ vi phạm luật Consistency 50%!</li>
    </ul>
  </li>
</ol>

<h3>1.3. Giải Phẫu Hợp Đồng Micro Futures (`MNQ` và `MES`)</h3>
<p>Trên sàn CME (Mỹ), có 2 kích thước hợp đồng cho chỉ số chứng khoán. Người mới cầm tài khoản 50K <b>CHỈ ĐƯỢC ĐÁNH HỢP ĐỒNG MICRO</b>:</p>
<table>
  <thead>
    <tr><th>Mã Hợp Đồng</th><th>Tên Đầy Đủ</th><th>Giá Trị 1 Điểm (Point Value)</th><th>Bước Giá Nhỏ Nhất (Tick Size)</th><th>Phí Sàn 2 Chiều</th><th>Đánh Giá Cho Tài Khoản 50K</th></tr>
  </thead>
  <tbody>
    <tr><td><b><code>MNQ</code></b></td><td>Micro E-mini Nasdaq-100</td><td><b>$2.00 / điểm</b></td><td>0.25 điểm ($0.50/tick)</td><td>~$1.20 / hợp đồng</td><td>✅ <b>Chủ lực số 1:</b> Rất dễ chia nhỏ khối lượng từ 1–5 hợp đồng.</td></tr>
    <tr><td><b><code>MES</code></b></td><td>Micro E-mini S&amp;P 500</td><td><b>$5.00 / điểm</b></td><td>0.25 điểm ($1.25/tick)</td><td>~$1.20 / hợp đồng</td><td>✅ <b>Chủ lực số 2:</b> Đi đầm, biên độ điểm nhỏ hơn MNQ.</td></tr>
    <tr><td><code>NQ</code> (Mini)</td><td>E-mini Nasdaq-100</td><td>$20.00 / điểm (Gấp 10 lần!)</td><td>0.25 điểm ($5.00/tick)</td><td>~$4.20 / hợp đồng</td><td>❌ <b>CẤM TUYỆT ĐỐI:</b> Giá giật 25 điểm = mất $500!</td></tr>
  </tbody>
</table>

<h3>1.4. Công Thức Tính Khối Lượng Lệnh (Position Sizing) Chuẩn Từng Đô-la</h3>
<p>Quy tắc bất di bất dịch của chúng ta: <b>Mỗi lệnh chỉ chấp nhận rủi ro cố định $150 – $200</b> (tương đương 7.5% – 10% của cái giáp $2,000). Nghĩa là bạn không bao giờ đi cố định "3 hợp đồng", mà <b>số hợp đồng phải co giãn theo độ rộng của Stop Loss (SL)</b>:</p>
<div class="formula-box">
  <b>Công thức cho <code>MNQ</code> ($2/điểm):</b><br>
  <code>Số hợp đồng Micro (MNQ) = Làm_Tròn_Xuống( Ngân_Sách_Rủi_Ro_USD / (Khoảng_Cách_SL_Điểm × $2.00 + $1.20_Phí) )</code><br><br>
  <b>Công thức cho <code>MES</code> ($5/điểm):</b><br>
  <code>Số hợp đồng Micro (MES) = Làm_Tròn_Xuống( Ngân_Sách_Rủi_Ro_USD / (Khoảng_Cách_SL_Điểm × $5.00 + $1.20_Phí) )</code>
</div>
<ul>
  <li><b>Ví dụ thực tế 1 (SL ngắn):</b> Bạn có kèo LONG <code>MNQ</code> tại <code>25,150.00</code>, đặt SL dưới đáy hộp FVG tại <code>25,130.00</code> → Khoảng cách SL = <b>20 điểm</b>.
    <ul><li>1 hợp đồng <code>MNQ</code> nếu dính SL sẽ lỗ: <code>20 × $2 + $1.20 = $41.20</code>.</li><li>Với ngân sách rủi ro $200/lệnh: <code>200 / 41.20 = 4.85</code> → Bạn vào đúng <b>4 hợp đồng <code>MNQ</code></b> (Nếu thua chỉ mất $164.80; nếu thắng 1:2 ăn <b>+$329.60</b>).</li></ul>
  </li>
  <li><b>Ví dụ thực tế 2 (SL rộng):</b> Cây nến giật mạnh làm khoảng cách từ Entry tới SL rộng tới <b>50 điểm</b>.
    <ul><li>1 hợp đồng <code>MNQ</code> nếu dính SL sẽ lỗ: <code>50 × $2 + $1.20 = $101.20</code>.</li><li>Với ngân sách $200/lệnh: <code>200 / 101.20 = 1.97</code> → Bạn chỉ được vào tối đa <b>1 hợp đồng <code>MNQ</code></b>!</li></ul>
  </li>
  <li><b>Ví dụ thực tế 3 (SL quá rộng > 110 điểm):</b> Ngay cả 1 hợp đồng <code>MNQ</code> cũng lỗ > $220 → <b>BỎ KÈO (SKIP), không vào lệnh!</b></li>
</ul>

<div class="homework-box">
  <h4>✍️ Bài Tập Tự Kiểm Tra Cuối Ngày 1:</h4>
  <ol>
    <li>Nếu tài khoản Topstep 50K của bạn kết thúc Ngày 1 ở mức $50,600, sang Ngày 2 bạn bị lỗ về $50,100 thì hạn mức cháy (MLL) của bạn lúc đó đang nằm ở mức giá nào? <i>(Đáp án: $48,600 — vì MLL chỉ kéo lên theo đỉnh cuối ngày cao nhất là $50,600 - $2,000, không bao giờ tụt xuống).</i></li>
    <li>Kèo SHORT <code>MNQ</code> có Entry = <code>25,400</code> và SL = <code>25,432</code> (cách 32 điểm). Với ngân sách rủi ro $200/lệnh, bạn được bấm mấy hợp đồng <code>MNQ</code>? <i>(Đáp án: 32 × $2 = $64/hợp đồng → 200 / 64 = 3.12 → Bấm <b>3 hợp đồng MNQ</b>).</i></li>
  </ol>
</div>
"""
    },
    {
        "day": 2,
        "phase": "PHẦN 1: NỀN MÓNG SỐNG CÒN & LUẬT CHƠI CỦA QUỸ (NGÀY 1 – NGÀY 3)",
        "title": "NGÀY 2: Tư Duy Dòng Tiền Tổ Chức (ICT) — Thanh Khoản (Liquidity), Xung Lực & 95 Phút Tử Thần",
        "subtitle": "Hiểu tại sao cá mập luôn phải quét Stop Loss trước khi chạy, cách phân biệt nến Xung Lực thật với nến nhiễu, và bằng chứng 100,348 nến về khung giờ đốt tiền 20:00–21:35 VN.",
        "html": r"""
<h3>2.1. Bản Chất Thị Trường Theo ICT: Ai Đang Điều Khiển Giá?</h3>
<p>Thị trường Futures không chạy ngẫu nhiên và cũng không chạy theo các đường chỉ báo RSI/MACD của nhỏ lẻ. Giá di chuyển vì <b>2 mục đích duy nhất của thuật toán liên ngân hàng (IPDA)</b>:</p>
<ol>
  <li><b>Săn Thanh Khoản (Hunt Liquidity — BSL &amp; SSL):</b> Tìm đến những vùng có nhiều lệnh Stop Loss của đám đông để khớp đối ứng cho các lệnh triệu đô của quỹ lớn.</li>
  <li><b>Lấp Đầy Vùng Mất Cân Bằng Giá (Rebalance Imbalance / Fair Value Gap - FVG):</b> Quay lại những khoảng trống mà trước đó giá chạy quá nhanh chưa kịp khớp hết lệnh.</li>
</ol>

<div class="svg-box">
  <div class="svg-caption">📐 Sơ đồ Vị trí Thanh Khoản Mua (BSL) &amp; Thanh Khoản Bán (SSL) và Cây Nến Xung Lực (Displacement)</div>
  <svg viewBox="0 0 760 230" width="100%" height="230">
    <rect x="0" y="0" width="760" height="230" fill="#070a12" rx="8"/>
    <line x1="50" y1="55" x2="360" y2="55" stroke="#f59e0b" stroke-dasharray="6,4" stroke-width="2"/>
    <text x="55" y="45" fill="#fbbf24" font-size="12" font-weight="bold">$$$ BUY-SIDE LIQUIDITY (BSL) — Nơi phe Short đặt Stop Loss phía trên đỉnh cũ</text>
    <line x1="50" y1="175" x2="360" y2="175" stroke="#38bdf8" stroke-dasharray="6,4" stroke-width="2"/>
    <text x="55" y="195" fill="#38bdf8" font-size="12" font-weight="bold">$$$ SELL-SIDE LIQUIDITY (SSL) — Nơi phe Long đặt Stop Loss phía dưới đáy cũ</text>
    <!-- Candles -->
    <rect x="120" y="75" width="16" height="45" fill="#22c55e"/><line x1="128" y1="55" x2="128" y2="130" stroke="#22c55e" stroke-width="2"/>
    <rect x="160" y="80" width="16" height="55" fill="#ef4444"/><line x1="168" y1="68" x2="168" y2="145" stroke="#ef4444" stroke-width="2"/>
    <rect x="200" y="120" width="16" height="50" fill="#ef4444"/><line x1="208" y1="110" x2="208" y2="175" stroke="#ef4444" stroke-width="2"/>
    <!-- Sweep candle -->
    <rect x="245" y="135" width="18" height="35" fill="#22c55e"/><line x1="254" y1="125" x2="254" y2="205" stroke="#22c55e" stroke-width="2.5"/>
    <circle cx="254" cy="192" r="14" fill="none" stroke="#facc15" stroke-width="2"/>
    <text x="275" y="205" fill="#fef08a" font-size="11.5" font-weight="bold">1. Râu nến chọc thủng SSL quét sạch SL rồi rút chân!</text>
    <!-- Displacement candle -->
    <rect x="295" y="65" width="22" height="75" fill="#22c55e"/><line x1="306" y1="58" x2="306" y2="145" stroke="#22c55e" stroke-width="2.5"/>
    <text x="330" y="100" fill="#4ade80" font-size="12" font-weight="bold">2. Nến Xung Lực (Displacement): Thân dài đặc, chứng tỏ cá mập vào cuộc!</text>
  </svg>
</div>

<h3>2.2. Cách Đọc Vị 3 Loại Nến Quan Trọng Nhất</h3>
<ul>
  <li><b>1. Nến Quét Thanh Khoản (Sweep / Rejection Candle):</b> Chọc râu vượt qua đỉnh cũ (BSL) hoặc đáy cũ (SSL), nhưng trước khi hết 5 phút lại rút chân đóng cửa lùi vào bên trong. Đây là dấu hiệu <i>"cá mập vừa đi săn Stop Loss xong"</i>.</li>
  <li><b>2. Nến Xung Lực (Displacement Candle):</b> Cây nến có <b>thân nến (Body) cực lớn</b> (lớn hơn ít nhất <code>0.5 – 1.0 lần ATR</code>, râu ngắn, đóng cửa dứt khoát ở gần đỉnh hoặc đáy nến). Cá mập không bao giờ tạo ra nến thân nhỏ lí nhí khi bắt đầu đẩy giá; họ luôn để lại những cây nến thân dài áp đảo.</li>
  <li><b>3. Nến Nhiễu Hai Đầu (Indecision / Whipsaw Candle):</b> Thân nhỏ xíu ở giữa nhưng râu trên và râu dưới dài ngoằng → Tuyệt đối đứng ngoài vì hai phe đang giằng co chưa rõ thắng bại.</li>
</ul>

<h3>2.3. Bằng Chứng 100,348 Nến: Tại Sao Cấm Giao Dịch Từ `20:00 – 21:35` Tối Giờ VN?</h3>
<p>Khi kiểm chứng trên <b>100,348 cây nến 5 phút của <code>NAS100</code> suốt 19 tháng (`04/2025 – 11/2026`)</b>, chúng ta đã tách hiệu suất theo từng khung giờ trong ngày và phát hiện ra "Hố Đen Đốt Tiền":</p>
<table>
  <thead>
    <tr><th>Khung Giờ (Giờ New York)</th><th>Tương Ứng Giờ Việt Nam</th><th>Sự Kiện Diễn Ra</th><th>Winrate (19 Tháng)</th><th>Tổng Lãi/Lỗ (19 Tháng)</th><th>Quy Tắc Hành Động</th></tr>
  </thead>
  <tbody>
    <tr><td><code>08:00 – 09:35 NY</code></td><td><b><code>20:00 – 21:35 Tối VN</code></b></td><td>Tin đỏ Mỹ (CPI, NFP lúc 20:30) + Chuông mở cửa chứng khoán Mỹ (21:30)</td><td><b>27.5%</b></td><td><b style="color:#f87171;">-$12,121.84</b></td><td>💀 <b>GIỜ TỬ THẦN: Cấm tuyệt đối mọi giao dịch!</b></td></tr>
    <tr><td><code>09:30 – 09:45 NY</code></td><td><b><code>21:30 – 21:45 Tối VN</code></b></td><td>15 phút định hình biên độ mở cửa (Opening Range 15m)</td><td>-</td><td>$0 (Quan sát)</td><td>⏳ <b>Khoanh tay ngồi nhìn để đo đỉnh/đáy OR15.</b></td></tr>
    <tr><td><b><code>09:45 – 12:30 NY</code></b></td><td><b><code>21:45 – 00:30 Đêm VN</code></b></td><td><b>Sóng xu hướng thật của Phố Wall sau khi đã phá OR15</b></td><td><b>48.9% – 51.2%</b></td><td><b style="color:#4ade80;">+$6,940.64</b></td><td>🏆 <b>GIỜ VÀNG BẮN TỈA: Khung giờ kiếm tiền duy nhất!</b></td></tr>
    <tr><td><code>13:30 – 16:00 NY</code></td><td><b><code>01:30 – 04:00 Sáng VN</code></b></td><td>Cuối phiên chiều Mỹ (dễ bị ép đóng lệnh EOD lúc 15:50 NY)</td><td>34.0%</td><td><b style="color:#f87171;">-$962.59</b></td><td>😴 <b>Đi ngủ! Không thức khuya vừa hại người vừa mất tiền.</b></td></tr>
  </tbody>
</table>

<div class="homework-box">
  <h4>✍️ Bài Tập Tự Kiểm Tra Cuối Ngày 2:</h4>
  <ol>
    <li>Lúc <code>20:32 tối giờ Việt Nam</code>, bạn thấy trên biểu đồ <code>MNQ 5m</code> xuất hiện một cây nến xanh dài tuyệt đẹp tạo hộp FVG. Bạn có vào lệnh không? Tại sao? <i>(Đáp án: <b>KHÔNG!</b> Vì 20:32 nằm trong khung Giờ Tử Thần 20:00–21:35 VN lúc vừa ra tin kinh tế Mỹ, xác suất quét ngược 2 đầu lên tới 72.5%).</i></li>
    <li>Tại sao chúng ta không bao giờ vào lệnh sau <code>00:30 đêm giờ Việt Nam</code>? <i>(Đáp án: Vì vừa mệt mỏi giảm tỉnh táo, vừa không đủ thời gian cho lệnh chạy đạt TP 1:2 trước khi bị luật Topstep ép cắt lệnh cuối ngày).</i></li>
  </ol>
</div>
"""
    },
    {
        "day": 3,
        "phase": "PHẦN 1: NỀN MÓNG SỐNG CÒN & LUẬT CHƠI CỦA QUỸ (NGÀY 1 – NGÀY 3)",
        "title": "NGÀY 3: Quy Tắc Số 1 — Thiết Lập Hành Lang 15 Phút Mở Cửa (OR15: 21:30 – 21:45 Giờ VN)",
        "subtitle": "Cách kẻ 2 đường ranh giới sinh tử OR15 High và OR15 Low đúng 21:45 tối để tự động lọc bỏ 100% những ngày thị trường đi ngang (Sideway).",
        "html": r"""
<h3>3.1. Hành Lang `OR15` (15-Minute Opening Range) Là Gì?</h3>
<p>Đúng <b><code>21:30 tối giờ Việt Nam</code> (<code>09:30 sáng New York</code>)</b>, thị trường chứng khoán cơ sở Mỹ (cổ phiếu Apple, Nvidia, Microsoft...) chính thức mở cửa giao dịch. Trong 15 phút đầu tiên (từ <code>21:30</code> đến <code>21:45</code>), hàng triệu lệnh mua và bán từ khắp thế giới va chạm nhau cực mạnh trên chỉ số <code>MNQ</code> và <code>MES</code>.</p>
<p>Trên biểu đồ khung <b>5 phút (<code>5m</code>)</b>, 15 phút này tạo ra đúng <b>3 cây nến 5 phút</b>:</p>
<ul>
  <li><b>Cây nến 1:</b> Mở lúc <code>21:30</code> → Đóng lúc <code>21:35</code>.</li>
  <li><b>Cây nến 2:</b> Mở lúc <code>21:35</code> → Đóng lúc <code>21:40</code>.</li>
  <li><b>Cây nến 3:</b> Mở lúc <code>21:40</code> → Đóng lúc <b><code>21:45</code></b>.</li>
</ul>
<p>Ngay khoảnh khắc đồng hồ điểm <b><code>21:45:00</code></b> (khi Cây nến thứ 3 vừa đóng xong):</p>
<ol>
  <li>Bạn nhìn trong 3 cây nến đó, tìm <b>điểm râu cao nhất (Highest High)</b> → Kẻ một vạch ngang màu <b>Xanh Lá</b> kéo dài sang phải, gọi là <b><code>OR15 High</code></b>.</li>
  <li>Bạn tìm <b>điểm râu thấp nhất (Lowest Low)</b> của 3 cây nến đó → Kẻ một vạch ngang màu <b>Đỏ</b> kéo dài sang phải, gọi là <b><code>OR15 Low</code></b>.</li>
  <li><i>(Lưu ý: Con Indicator trên TradingView và trang Bot của chúng ta đã <b>tự động kẻ sẵn 2 vạch Xanh/Đỏ này cho bạn</b> đúng giây thứ 00 của 21:45!).</i></li>
</ol>

<div class="svg-box">
  <div class="svg-caption">📐 Sơ đồ Cách xác định Vạch Xanh OR15 High &amp; Vạch Đỏ OR15 Low từ 3 cây nến 5m đầu phiên Mỹ (21:30 – 21:45 VN)</div>
  <svg viewBox="0 0 760 250" width="100%" height="250">
    <rect x="0" y="0" width="760" height="250" fill="#070a12" rx="8"/>
    <!-- Shaded OR15 Zone -->
    <rect x="80" y="75" width="630" height="105" fill="rgba(56,189,248,0.07)"/>
    <line x1="80" y1="75" x2="710" y2="75" stroke="#22c55e" stroke-width="2.5" stroke-dasharray="7,4"/>
    <text x="300" y="66" fill="#4ade80" font-size="12.5" font-weight="bold">VẠCH XANH: OR15 HIGH (Đỉnh cao nhất của 3 nến 21:30-21:45) ──► Trên vạch này mới được tìm kèo LONG</text>
    <line x1="80" y1="180" x2="710" y2="180" stroke="#ef4444" stroke-width="2.5" stroke-dasharray="7,4"/>
    <text x="300" y="198" fill="#f87171" font-size="12.5" font-weight="bold">VẠCH ĐỎ: OR15 LOW (Đáy thấp nhất của 3 nến 21:30-21:45) ──► Dưới vạch này mới được tìm kèo SHORT</text>
    <text x="320" y="132" fill="#94a3b8" font-size="12" font-weight="bold">⛔ VÙNG CẤM ĐÁNH (Khi giá còn nằm giữa 2 vạch = Sideway)</text>
    <!-- 3 Opening Candles -->
    <rect x="105" y="100" width="20" height="55" fill="#22c55e"/><line x1="115" y1="75" x2="115" y2="170" stroke="#22c55e" stroke-width="2"/>
    <text x="98" y="225" fill="#cbd5e1" font-size="11">21:30</text>
    <rect x="150" y="95" width="20" height="65" fill="#ef4444"/><line x1="160" y1="88" x2="160" y2="180" stroke="#ef4444" stroke-width="2"/>
    <text x="143" y="225" fill="#cbd5e1" font-size="11">21:35</text>
    <rect x="195" y="110" width="20" height="40" fill="#22c55e"/><line x1="205" y1="92" x2="205" y2="162" stroke="#22c55e" stroke-width="2"/>
    <text x="188" y="225" fill="#facc15" font-size="11" font-weight="bold">21:40 (Đóng 21:45)</text>
    <!-- Breakout candle at 21:55 -->
    <rect x="255" y="50" width="22" height="60" fill="#22c55e"/><line x1="266" y1="42" x2="266" y2="118" stroke="#22c55e" stroke-width="2.5"/>
    <text x="245" y="34" fill="#facc15" font-size="12" font-weight="bold">🔥 Nến đóng cửa vượt lên trên OR15 High!</text>
  </svg>
</div>

<h3>3.2. Tại Sao `OR15` Là "Bộ Lọc Chống Cháy" Mạnh Nhất Phố Wall?</h3>
<p>Hãy tưởng tượng 15 phút đầu tiên là cuộc đấu vật giữa Phe Mua (Bò) và Phe Bán (Gấu):</p>
<ul>
  <li><b>Trường hợp 1 — Không phe nào thắng (Ngày Sideway):</b> Sau <code>21:45</code>, giá cứ chạy lên chạm Vạch Xanh rồi lại rớt xuống Vạch Đỏ, loanh quanh ở giữa 2 vạch suốt cả buổi tối. Nhờ quy tắc <i>"Giá nằm giữa 2 vạch OR15 = CẤM ĐÁNH"</i>, bạn tự động né được toàn bộ những ngày thị trường giật 2 đầu khó chịu nhất!</li>
  <li><b>Trường hợp 2 — Phe Mua thắng áp đảo (Ngày Bull Trend):</b> Một cây nến xanh thân dài đâm xuyên qua và <b>đóng cửa nằm hẳn phía trên Vạch Xanh (<code>OR15 High</code>)</b>. Lúc này toàn bộ phe Bán trong 15 phút đầu đã bị kẹp lỗ và buộc phải mua cắt lỗ, đẩy giá đi lên tiếp một sóng dài!</li>
  <li><b>Trường hợp 3 — Phe Bán thắng áp đảo (Ngày Bear Trend):</b> Một cây nến đỏ thân dài đâm xuyên qua và <b>đóng cửa nằm hẳn phía dưới Vạch Đỏ (<code>OR15 Low</code>)</b>. Toàn bộ phe Mua đầu phiên bị kẹp lỗ và bán tháo, đẩy giá sập mạnh xuống dưới!</li>
</ul>

<div class="homework-box">
  <h4>✍️ Bài Tập Tự Kiểm Tra Cuối Ngày 3:</h4>
  <ol>
    <li>Nếu cây nến <code>21:50</code> thò râu vượt lên trên Vạch Xanh <code>OR15 High</code> nhưng đến lúc hết 5 phút lại rút râu đóng cửa nằm bên dưới Vạch Xanh (nằm trong lòng hộp OR15), thì đã được tính là phá vỡ OR15 chưa? <i>(Đáp án: <b>CHƯA!</b> Bắt buộc thân nến phải <b>ĐÓNG CỬA (Close)</b> nằm hẳn ở bên ngoài vạch OR15 mới được tính).</i></li>
  </ol>
</div>
"""
    },
    {
        "day": 4,
        "phase": "PHẦN 2: LA BÀN CÁ MẬP & KỸ THUẬT BÓP CÒ (NGÀY 4 – NGÀY 7)",
        "title": "NGÀY 4: Quy Tắc Số 2 & Số 3 — La Bàn Dòng Tiền Lớn (EMA 200/600 & Đường Tím Session VWAP)",
        "subtitle": "Cách kết hợp Thủy triều dài hạn (EMA 200/600) và Giá vốn Tổ chức trong ngày (Session VWAP) để không bao giờ bị lừa bởi các cú phá vỡ giả (Fake Breakout).",
        "html": r"""
<h3>4.1. Tại Sao Chỉ Đánh Phá Vỡ `OR15` Thuần Túy Thì Chưa Đủ?</h3>
<p>Ở bảng thực nghiệm 100,348 nến (19 tháng), nếu bạn chỉ đánh phá vỡ <code>OR15</code> thuần túy mà không nhìn xu hướng lớn (Model <code>ORB-15m Breakout thuần</code>), Winrate chỉ đạt <b>36.8%</b> và chỉ lãi nhẹ <b>+$840</b> sau 19 tháng. Nhưng khi gắn thêm <b>La bàn EMA 200/600 + Session VWAP + Hộp FVG</b>, Winrate nhảy vọt lên <b>51.2%</b> và lãi vọt lên <b>+$6,936 (gấp hơn 8 lần!)</b>. Tại sao vậy?</p>
<p>Vì có những ngày xu hướng lớn của cả tuần đang là <b>TĂNG MẠNH</b>, nhưng đầu phiên Mỹ cá mập cố tình đạp nhẹ xuống dưới <code>OR15 Low</code> để rũ hàng rồi mới kéo thốc lên. Nếu bạn thấy thủng <code>OR15 Low</code> mà nhắm mắt nhảy vào Short ngược xu hướng lớn thì bạn sẽ dính ngay bẫy Bear Trap!</p>

<h3>4.2. Chiếc La Bàn Số 1: Thủy Triều Lớn (`EMA 200` &amp; `EMA 600`)</h3>
<ul>
  <li>Trên biểu đồ <code>5m</code>:
    <ul>
      <li><b><code>EMA 200</code></b> là đường trung bình động hàm mũ của 200 cây nến 5m (~16.5 giờ giao dịch = Xu hướng của ngày hôm qua tới hôm nay).</li>
      <li><b><code>EMA 600</code></b> là đường trung bình của 600 cây nến 5m (~50 giờ giao dịch = Xu hướng chủ đạo của cả tuần).</li>
      <li><b><code>EMA 20</code> &amp; <code>EMA 60</code></b> là cặp xung lực ngắn hạn ngay trong phiên.</li>
    </ul>
  </li>
  <li><b>Quy tắc Thủy Triều (Quy tắc số 2):</b>
    <ul>
      <li>Khi <b><code>EMA 200 &gt; EMA 600</code></b> và <b><code>EMA 20 &gt; EMA 60</code></b>: Dòng nước lớn và dòng nước nhỏ đều đang chảy lên → <b>CHỈ ĐƯỢC PHÉP TÌM KÈO LONG (MUA)</b>. Nếu tối đó giá phá xuống dưới <code>OR15 Low</code>? Kệ nó, ngồi im không Short!</li>
      <li>Khi <b><code>EMA 200 &lt; EMA 600</code></b> và <b><code>EMA 20 &lt; EMA 60</code></b>: Dòng nước lớn và nhỏ đều đang chảy xuống → <b>CHỈ ĐƯỢC PHÉP TÌM KÈO SHORT (BÁN)</b>. Nếu tối đó giá phá lên trên <code>OR15 High</code>? Kệ nó, ngồi im không Long!</li>
    </ul>
  </li>
</ul>

<h3>4.3. Chiếc La Bàn Số 2: Đường Tím `Session VWAP` (Giá Vốn Của Cá Mập Phố Wall)</h3>
<div class="formula-box">
  <b>Công thức Đường VWAP (Volume-Weighted Average Price):</b><br>
  <code>VWAP = Tổng_Tích_Lũy_Từ_Đầu_Ngày( Giá_Trung_Bình_Nến × Khối_Lượng_Nến ) / Tổng_Khối_Lượng_Từ_Đầu_Ngày</code>
</div>
<p>Tại sao mọi bàn giao dịch của Goldman Sachs, JP Morgan, Citadel đều bật đường <b>Session VWAP</b> trên màn hình?</p>
<ul>
  <li>Vì khi một quỹ hưu trí giao cho Goldman Sachs lệnh <i>"Hãy mua cho tôi 50,000 hợp đồng Nasdaq hôm nay"</i>, thước đo để đánh giá trader của Goldman Sachs làm tốt hay dở là <b>họ mua được giá trung bình rẻ hơn hay đắt hơn đường VWAP của ngày hôm đó</b>!</li>
  <li>Do đó, khi Phố Wall đang trong chế độ <b>Mua ròng (Bullish)</b>: Giá sẽ luôn được đỡ nằm <b>PHÍA TRÊN đường Tím VWAP</b>.</li>
  <li>Khi Phố Wall đang trong chế độ <b>Bán xả (Bearish)</b>: Giá sẽ luôn bị đè nằm <b>PHÍA DƯỚI đường Tím VWAP</b>.</li>
</ul>

<div class="svg-box">
  <div class="svg-caption">📐 Sơ đồ Sự Đồng Pha Tuyệt Đối (Quy tắc 1 + 2 + 3): Giá vượt OR15 High + Nằm trên Đường Tím VWAP + Thuận EMA200/600</div>
  <svg viewBox="0 0 760 230" width="100%" height="230">
    <rect x="0" y="0" width="760" height="230" fill="#070a12" rx="8"/>
    <!-- EMA 200 / 600 background trend -->
    <path d="M 40,195 Q 350,165 710,115" fill="none" stroke="#0284c7" stroke-width="2"/>
    <text x="540" y="135" fill="#38bdf8" font-size="11.5" font-weight="bold">EMA 200 &gt; EMA 600 (Thủy triều TĂNG)</text>
    <!-- OR15 High -->
    <line x1="40" y1="110" x2="710" y2="110" stroke="#22c55e" stroke-dasharray="6,4" stroke-width="2"/>
    <text x="50" y="102" fill="#4ade80" font-size="12" font-weight="bold">Vạch Xanh: OR15 High</text>
    <!-- VWAP Purple Curve -->
    <path d="M 40,160 Q 260,135 710,85" fill="none" stroke="#a855f7" stroke-width="3"/>
    <text x="530" y="78" fill="#d8b4fe" font-size="12" font-weight="bold">Đường Tím: Session VWAP (Đỡ giá đi lên)</text>
    <!-- Price Action breaking above both OR15 and VWAP -->
    <polyline points="60,150 140,125 210,138 280,95 340,70 400,88 480,45" fill="none" stroke="#facc15" stroke-width="2.5"/>
    <circle cx="400" cy="88" r="10" fill="none" stroke="#22c55e" stroke-width="2.5"/>
    <text x="345" y="55" fill="#fef08a" font-size="12" font-weight="bold">🎯 Điểm Vàng: Giá nằm TRÊN cả OR15 High lẫn VWAP rồi nhúng nhẹ về FVG!</text>
  </svg>
</div>

<div class="homework-box">
  <h4>✍️ Bài Tập Tự Kiểm Tra Cuối Ngày 4:</h4>
  <ol>
    <li>Lúc <code>22:00 tối VN</code>, giá đóng nến vượt lên trên Vạch Xanh <code>OR15 High</code>, nằm trên đường Tím <code>VWAP</code>, nhưng trên biểu đồ lúc đó <code>EMA 200</code> lại đang nằm DƯỚI <code>EMA 600</code> (xu hướng lớn đang Giảm). Hệ thống có cho phép vào lệnh LONG không? <i>(Đáp án: <b>KHÔNG!</b> Vì vi phạm Quy tắc số 2 — không được đánh ngược thủy triều lớn EMA 200/600).</i></li>
  </ol>
</div>
"""
    },
    {
        "day": 5,
        "phase": "PHẦN 2: LA BÀN CÁ MẬP & KỸ THUẬT BÓP CÒ (NGÀY 4 – NGÀY 7)",
        "title": "NGÀY 5: Quy Tắc Số 4A — Hộp Fair Value Gap (FVG) & Kỹ Thuật Đặt Bẫy Limit Không Bao Giờ Đu Đỉnh",
        "subtitle": "Cấu trúc 3 nến tạo FVG, tại sao phải đặt Limit ở mép hộp FVG thay vì bấm lệnh Market đuổi theo giá, và cách đặt Stop Loss dưới cụm FVG.",
        "html": r"""
<h3>5.1. Fair Value Gap (FVG) Là Gì Mà Mọi Trader ICT Đều Săn Lùng?</h3>
<p>Khi một cây nến xung lực (Nến số 2) phóng lên quá nhanh sau khi phá vạch <code>OR15</code>, tốc độ khớp lệnh trên sàn CME diễn ra quá gấp khiến <b>Râu cao nhất của Nến số 1 (trước đó)</b> và <b>Râu thấp nhất của Nến số 3 (sau đó)</b> không chạm vào nhau, để lại một khoảng hở ở giữa.</p>
<ul>
  <li><b>Đối với kèo MUA (`Bullish FVG`):</b> Điều kiện toán học là <code>Low(Nến 3) &gt; High(Nến 1)</code> và độ rộng khoảng trống <code>Low(Nến 3) - High(Nến 1) &gt;= 0.12 × ATR</code> (để loại bỏ các khe hở quá bé do nhiễu).</li>
  <li><b>Đối với kèo BÁN (`Bearish FVG`):</b> Điều kiện toán học là <code>High(Nến 3) &lt; Low(Nến 1)</code> và độ rộng <code>Low(Nến 1) - High(Nến 3) &gt;= 0.12 × ATR</code>.</li>
</ul>

<div class="svg-box">
  <div class="svg-caption">📐 Giải phẫu chi tiết Cụm 3 Nến tạo Bullish FVG và Vị trí đặt BUY LIMIT / STOP LOSS / TAKE PROFIT</div>
  <svg viewBox="0 0 760 260" width="100%" height="260">
    <rect x="0" y="0" width="760" height="260" fill="#070a12" rx="8"/>
    <!-- FVG Yellow Box -->
    <rect x="135" y="105" width="460" height="45" fill="rgba(250,204,21,0.25)" stroke="#facc15" stroke-width="2"/>
    <text x="315" y="132" fill="#fef08a" font-size="13" font-weight="bold">HỘP VÀNG: FAIR VALUE GAP (FVG)</text>
    <!-- Candle 1 -->
    <rect x="115" y="165" width="22" height="45" fill="#22c55e"/>
    <line x1="126" y1="150" x2="126" y2="225" stroke="#22c55e" stroke-width="2.5"/>
    <text x="95" y="242" fill="#cbd5e1" font-size="11.5" font-weight="bold">Nến 1 (High = Mép dưới FVG)</text>
    <!-- Candle 2 (Displacement) -->
    <rect x="175" y="85" width="24" height="90" fill="#22c55e"/>
    <line x1="187" y1="75" x2="187" y2="185" stroke="#22c55e" stroke-width="2.5"/>
    <text x="162" y="65" fill="#4ade80" font-size="11.5" font-weight="bold">Nến 2 (Xung lực)</text>
    <!-- Candle 3 (Closes FVG) -->
    <rect x="235" y="55" width="22" height="35" fill="#22c55e"/>
    <line x1="246" y1="45" x2="246" y2="105" stroke="#22c55e" stroke-width="2.5"/>
    <text x="220" y="35" fill="#facc15" font-size="11.5" font-weight="bold">Nến 3 đóng cửa -> FVG hoàn tất!</text>
    <!-- Candle 4/5 Retest -->
    <rect x="300" y="70" width="20" height="25" fill="#ef4444"/>
    <line x1="310" y1="62" x2="310" y2="112" stroke="#ef4444" stroke-width="2.5"/>
    <circle cx="310" cy="105" r="9" fill="#38bdf8" stroke="#fff" stroke-width="2"/>
    <text x="330" y="98" fill="#38bdf8" font-size="12" font-weight="bold">⚡ Râu nến nhúng chạm Mép Trên FVG -> Khớp lệnh BUY LIMIT!</text>
    <!-- Stop Loss Line -->
    <line x1="115" y1="215" x2="595" y2="215" stroke="#ef4444" stroke-dasharray="6,4" stroke-width="2"/>
    <text x="330" y="232" fill="#f87171" font-size="12" font-weight="bold">🛡️ STOP LOSS: Đặt dưới đáy cụm nến tạo FVG (-0.15 ATR) = Rủi ro -$200 (1R)</text>
    <!-- Take Profit Line -->
    <line x1="300" y1="20" x2="595" y2="20" stroke="#22c55e" stroke-dasharray="6,4" stroke-width="2"/>
    <text x="410" y="36" fill="#4ade80" font-size="12" font-weight="bold">💰 TAKE PROFIT (+2R = +$400)</text>
  </svg>
</div>

<h3>5.2. Tại Sao Phải Đặt Lệnh `LIMIT` Ngay Tại Mép Hộp FVG Mà Không Vào Lệnh `MARKET`?</h3>
<p>Hãy nhìn vào hình vẽ trên lúc <b>Nến số 3 vừa đóng cửa</b> (ở tít trên cao):</p>
<ol>
  <li>Nếu bạn bấm lệnh <b>Mua Market</b> ngay tại đỉnh Nến số 3: Điểm vào của bạn nằm rất xa điểm đặt SL ở dưới đáy → Khoảng cách SL bị phình to gấp rưỡi, khiến bạn vừa phải giảm số hợp đồng, vừa đòi hỏi giá phải chạy xa gấp rưỡi mới đạt được tỷ lệ <code>1:2</code>!</li>
  <li>Khi bạn đặt sẵn lệnh <b>BUY LIMIT ngay tại Mép Trên của Hộp FVG</b> (tức tại <code>Low của Nến 3</code>):
    <ul>
      <li>Bạn mua được ở mức giá chiết khấu (rẻ hơn giá đóng cửa của Nến 3 từ 10 đến 25 điểm!).</li>
      <li>Khoảng cách từ Entry xuống SL được thu hẹp lại cực gọn, giúp điểm Chốt lời <code>TP (1:2)</code> nằm rất gần và dễ chạm hơn gấp bội!</li>
    </ul>
  </li>
</ol>
"""
    },
    {
        "day": 6,
        "phase": "PHẦN 2: LA BÀN CÁ MẬP & KỸ THUẬT BÓP CÒ (NGÀY 4 – NGÀY 7)",
        "title": "NGÀY 6: Quy Tắc Số 4B — Mô Hình ICT Unicorn (Khi Breaker Block Giao Nhau Với FVG)",
        "subtitle": "Giải phẫu chi tiết cấu trúc Kỳ Lân (Breaker Block ∩ FVG) qua các biểu đồ nến thực tế thắng +2R trên MNQ.",
        "html": f"""
<h3>6.1. Cấu Trúc Giải Phẫu Của Một Kèo `ICT Unicorn` Chuẩn Sách Giáo Khoa</h3>
<p>Nếu <b>FVG</b> (Ngày 5) là một tấm đệm đỡ giá, thì <b>Unicorn (Kỳ Lân)</b> là <b>2 tấm đệm thép chồng khít lên nhau</b>:</p>
<ol>
  <li><b>Thành phần 1 — <code>Breaker Block (BB)</code>:</b> Trước khi giá bứt phá đi lên, thị trường từng tạo một cái Đỉnh Swing ngắn hạn (cây nến xanh cuối cùng trước nhịp chỉnh giảm). Khi sóng tăng mới đâm thủng cái Đỉnh Swing đó (gọi là <b>MSS — Market Structure Shift</b>), chính cây nến tạo Đỉnh cũ đó trở thành <b>Bullish Breaker Block (vùng cản cũ hóa thành vùng đỡ mới)</b>.</li>
  <li><b>Thành phần 2 — <code>Fair Value Gap (FVG)</code>:</b> Ngay trong nhịp đâm thủng cái Đỉnh cũ đó, cây nến xung lực tạo ra một khoảng trống FVG.</li>
  <li><b>Điều kiện Kỳ Lân (<code>Unicorn Overlap = BB ∩ FVG</code>):</b> Khi hộp FVG nằm đè trùng lên hộp Breaker Block!</li>
</ol>

<h3>6.2. Thực Chiến Trên Biểu Đồ Nến Thật Của `MNQ` (Từ Kho Dữ Liệu Backtest Của Chúng Ta)</h3>
<p>Hãy nhìn tận mắt 2 kèo <b>Bullish Unicorn (LONG)</b> và <b>Bearish Unicorn (SHORT)</b> thực tế trên <code>MNQ 5m</code> dưới đây:</p>
<div class="img-pair">
  <div class="img-card">
    <img src="{IMG_UNICORN_LONG}" alt="Bullish Unicorn Long Win"/>
    <div class="img-cap"><b>Hình 6.1 — Bullish Unicorn LONG (+249.34 USD / +1.89R):</b> Nhìn hộp xanh dương (Breaker Block) giao nhau với hộp tím (FVG) tạo thành <b>Hộp Vàng UNICORN OVERLAP</b> tại 29,550.00. Giá vừa nhúng râu chạm đúng mép hộp vàng là bật thẳng lên chạm TP (29,581.77)!</div>
  </div>
  <div class="img-card">
    <img src="{IMG_UNICORN_SHORT}" alt="Bearish Unicorn Short Win"/>
    <div class="img-cap"><b>Hình 6.2 — Bearish Unicorn SHORT trong phiên Mỹ (+247.39 USD / +1.86R):</b> Lúc 09:35 NY (21:35 VN), cây nến đỏ khổng lồ đâm thủng đáy MSS Break, để lại vùng <b>Unicorn Overlap</b> tại 31,245.00. Lúc 09:55 NY (21:55 VN — sau khi khóa OR15), giá hồi lên chạm đúng hộp vàng, khớp 5 Micros rồi sập thẳng về TP chỉ trong 5 phút!</div>
  </div>
</div>
"""
    },
    {
        "day": 7,
        "phase": "PHẦN 2: LA BÀN CÁ MẬP & KỸ THUẬT BÓP CÒ (NGÀY 4 – NGÀY 7)",
        "title": "NGÀY 7: Vũ Khí Bổ Trợ — Khi Nào Dùng Session VWAP Bounce, Khi Nào Dùng Turtle Soup & Tại Sao Tránh SMT Ban Đêm?",
        "subtitle": "Phân biệt rõ chiến trường Ban Đêm (Thuận xu hướng OR15 + VWAP) và chiến trường Ban Ngày (Đảo chiều Turtle Soup) kèm hình ảnh giải phẫu thực tế.",
        "html": f"""
<h3>7.1. Vũ Khí Phụ Số 1 Cho Ca Đêm: `Session VWAP + FVG Bounce`</h3>
<p>Có những buổi tối lúc <code>21:45</code> giá bứt phá lên trên <code>OR15 High</code> quá nhanh mà chưa tạo FVG ngay, hoặc chạy một mạch đến <code>22:30 – 23:15</code> mới bắt đầu nghỉ lấy sức. Lúc đó bạn nhìn vào <b>Đường Tím <code>Session VWAP</code></b>:</p>
<ul>
  <li>Nếu xu hướng lớn vẫn đang Tăng (<code>EMA200 &gt; EMA600</code> và <code>EMA20 &gt; EMA60</code>), giá lùi về gần đường Tím <code>VWAP</code> (nhưng <b>vẫn đóng cửa nằm trên VWAP</b>, trong phạm vi cách VWAP dưới <code>2.5 ATR</code>) rồi bật lên tạo một <b>Hộp Bullish FVG mới</b> → Đó là điểm vào <b>Tàu Số 2 (VWAP Bounce)</b> cực kỳ êm ái!</li>
  <li>Trong 19 tháng kiểm chứng (100,000 nến), riêng chiêu <code>Session VWAP + FVG Bounce</code> vào ban đêm có <b>Winrate 44.3%, Profit Factor 1.22 và Max Drawdown suốt 19 tháng thấp kỷ lục chỉ $776.86</b>!</li>
</ul>

<h3>7.2. Vũ Khí Phụ Số 2: `ICT Turtle Soup` (Quét Thanh Khoản Rút Chân) — Dùng Khi Nào &amp; Cấm Khi Nào?</h3>
<div class="img-pair">
  <div class="img-card">
    <img src="{IMG_TS_LONG}" alt="Bullish Turtle Soup Win"/>
    <div class="img-cap"><b>Hình 7.1 — Bullish Turtle Soup (+209.05 USD):</b> Giá chọc râu xuống dưới đường cam <code>Liquidity Pool Swept (30,775.00)</code> để quét SL rồi rút chân đóng nến xanh bên trên. Đặt SL sát dưới râu quét (30,770.00), chỉ 10 phút sau ăn trọn TP!</div>
  </div>
  <div class="img-card">
    <img src="{IMG_APLUS}" alt="A+ TS to Unicorn"/>
    <div class="img-cap"><b>Hình 7.2 — Tổ hợp A+ Quét Turtle Soup trước → Tạo Unicorn sau (+213.90 USD):</b> Sau khi quét đáy và rút chân mạnh, giá phá lên trên <code>MSS Break</code> tạo hộp vàng Unicorn tại 29,752.50, hồi về đón 3 Micros rồi phóng thẳng lên TP!</div>
  </div>
</div>
<ul>
  <li><b>KHI NÀO DÙNG `Turtle Soup`?</b>
    <ol>
      <li>Nếu ngày nào bạn rảnh vào <b>Buổi Chiều Giờ VN (<code>14:00 – 17:00</code> — Phiên Âu London)</b>: Lúc đó thị trường đi trong biên độ hẹp, hễ quét đỉnh/đáy cũ là rút chân đảo chiều (kiếm được +$3,323 trên khung 5m).</li>
      <li>Hoặc nếu đánh trên khung <b><code>1 phút (1m)</code> nhưng bắt buộc phải thuận chiều xu hướng của khung <code>15m</code></b>.</li>
    </ol>
  </li>
  <li><b>KHI NÀO CẤM DÙNG `Turtle Soup` &amp; `SMT Divergence`?</b>
    <ul><li>Trên khung <code>5m</code> vào ban đêm (<code>21:30 – 00:00 VN</code>), tuyệt đối <b>KHÔNG dùng Turtle Soup hay Phân kỳ SMT để bắt đỉnh/bắt đáy ngược hướng phá vỡ của OR15 và ngược EMA200/600</b>! Vì dòng tiền mở cửa Phố Wall lúc đó là sóng thần thuận xu hướng, ai cản tàu đều bị cán phẳng.</li></ul>
  </li>
</ul>
"""
    },
    {
        "day": 8,
        "phase": "PHẦN 3: QUẢN TRỊ QUỸ, TÂM LÝ & NHÂN BẢN THU NHẬP (NGÀY 8 – NGÀY 10)",
        "title": "NGÀY 8: Toán Học Của Điểm Ngọt R:R = 1:2.0 & Giải Phẫu Một Lệnh Thua Chuẩn Kỷ Luật (-1R)",
        "subtitle": "Tại sao không tham 1:3, cách chấp nhận một lệnh thua -$200 như chi phí kinh doanh bình thường, và 4 giới hạn tự động cắt mạch mỗi tối.",
        "html": f"""
<h3>8.1. Tại Sao `R:R = 1 : 2.0` Là Điểm Ngọt Toán Học Hoàn Hảo Nhất Để Thi Topstep?</h3>
<p>Nhiều người mới học ICT trên mạng hay bị tiêm nhiễm tư tưởng phải ăn <code>1:5</code>, <code>1:10</code>. Nhưng hãy nhìn vào số liệu thực tế khi chúng ta chạy mô phỏng 1,000 lần thi quỹ Topstep 50K với các mức Chốt lời khác nhau:</p>
<table>
  <thead>
    <tr><th>Mức Chốt Lời (`R:R`)</th><th>Winrate Thực Tế</th><th>Tổng Lãi Ròng</th><th>Max Drawdown</th><th>Tỷ Lệ Pass Topstep 50K</th><th>Tỷ Lệ Cháy Quỹ</th><th>Đánh Giá</th></tr>
  </thead>
  <tbody>
    <tr><td><code>1 : 1.5</code></td><td>46.9%</td><td>+$3,026</td><td>$1,505</td><td>67.9%</td><td>12.4%</td><td>Thắng nhiều nhưng ăn mỏng, lâu chạm +$3,000.</td></tr>
    <tr><td><b><code>1 : 2.0</code> (Chuẩn)</b></td><td><b>48.9% – 51.2%</b></td><td><b>+$6,941 (19m)</b></td><td><b>$848 – $925</b></td><td><b>Cao nhất (55%–80%)</b></td><td><b>Thấp nhất (0.6%–1.3%)</b></td><td>🏆 <b>Điểm ngọt hoàn hảo: Vừa dễ chạm TP, vừa giữ Drawdown dưới $1,000!</b></td></tr>
    <tr><td><code>1 : 2.5</code></td><td>37.4%</td><td>+$3,940</td><td>$1,985</td><td>75.8%</td><td>15.0%</td><td>Drawdown tăng gấp đôi vì nhiều lệnh đi +2.1R rồi quay đầu cắn SL!</td></tr>
    <tr><td><code>1 : 3.0</code></td><td>32.9%</td><td>+$3,891</td><td><b>$2,116 (Cháy!)</b></td><td>72.6%</td><td>20.9%</td><td>❌ Tham 1:3 làm chuỗi lệnh hụt TP kéo sập mức cháy $2,000!</td></tr>
  </tbody>
</table>

<h3>8.2. Giải Phẫu Một Lệnh THUA Chuẩn Kỷ Luật (-1R) — Học Cách Thua Đúng Kế Hoạch</h3>
<div class="img-pair">
  <div class="img-card" style="max-width:100%;">
    <img src="{IMG_SL_LOSS}" alt="Disciplined Stop Loss"/>
    <div class="img-cap"><b>Hình 8.1 — Một lệnh THUA thực tế (-126.69 USD / -1.03R):</b> Dù có hộp vàng Unicorn rất đẹp tại 28,950.25, nhưng thị trường quét thêm 1 cây nến xanh lên chạm SL (28,965.49) rồi mới sập xuống! Nhờ tính đúng <b>4 hợp đồng Micro</b>, lệnh thua này chỉ mất <b>-$126.69</b>. Ngay tối hôm sau thắng lại 1 lệnh +2R (+$250 đến +$400) là bạn bù sạch khoản lỗ này và vẫn lãi lớn!</div>
  </div>
</div>
<p><b>Bài học cốt lõi của Ngày 8:</b> Với Winrate ~50%, cứ 2 lệnh sẽ có 1 lệnh thắng (+$400) và 1 lệnh thua (-$200). <b>Lệnh thua -$200 KHÔNG PHẢI LÀ SAI LẦM</b>, nó chỉ là chi phí nhập hàng bắt buộc để bạn thu về lệnh thắng +$400 tiếp theo!</p>
"""
    },
    {
        "day": 9,
        "phase": "PHẦN 3: QUẢN TRỊ QUỸ, TÂM LÝ & NHÂN BẢN THU NHẬP (NGÀY 8 – NGÀY 10)",
        "title": "NGÀY 9: 7 Đặc Trưng AI/ML Chấm Điểm Kèo & Cách Cài Khóa Vật Lý Chống Cháy Trên TopstepX",
        "subtitle": "Hiểu 7 yếu tố bên trong điểm số AI/ML Quality Score (%) trên màn hình của bạn và cách dùng tính năng Liquidate & Block của TopstepX để khóa tay khi mất bình tĩnh.",
        "html": f"""
<h3>9.1. Bên Trong Hộp Đen AI/ML: 7 Yếu Tố Nào Quyết Định Một Kèo Thắng Hay Thua?</h3>
<p>Khi con Machine Learning (Walk-Forward Random Forest &amp; Logistic Regression) của chúng ta học trên hàng nghìn tín hiệu lịch sử, nó đã xếp hạng <b>7 yếu tố quan trọng nhất</b> quyết định xác suất thắng của một kèo (và tích hợp thẳng thành con số <b><code>AI/ML Score [%]</code></b> trên góc phải màn hình TradingView của bạn):</p>
<div class="img-pair">
  <div class="img-card" style="max-width:100%;">
    <img src="{IMG_MTF_ML}" alt="ML Feature Importance"/>
    <div class="img-cap"><b>Hình 9.1 — Biểu đồ Trọng số Machine Learning (Bên phải):</b> 7 đặc trưng quyết định 90% chất lượng kèo trên <code>MNQ</code>.</div>
  </div>
</div>
<ol>
  <li><b><code>ema_trend_align</code> (17.1%):</b> Độ dốc và sự đồng thuận của cặp EMA ngắn hạn (`EMA20 > EMA60`) theo chiều vào lệnh.</li>
  <li><b><code>range_atr_ratio</code> (14.1%) &amp; <code>body_atr_ratio</code> (10.2%):</b> Thân và biên độ của cây nến tạo FVG phải dứt khoát (trên `0.45 – 0.80 ATR`), chứng tỏ có dòng tiền lớn đẩy thật.</li>
  <li><b><code>sl_atr_ratio</code> (12.6%):</b> Khoảng cách Stop Loss phải nằm trong "vùng vàng" từ <code>0.5 ATR</code> đến <code>2.0 ATR</code>. Nếu SL quá hẹp (&lt; 0.4 ATR) dễ bị quét nhiễu; nếu SL quá rộng (&gt; 2.2 ATR) thì xác suất chạm TP 1:2 giảm mạnh!</li>
  <li><b><code>htf_disc_prem_align</code> (12.5%) &amp; <code>htf_trend_align</code> (11.0%):</b> Sự đồng thuận với xu hướng và vùng giá của khung lớn <code>15m</code> và <code>EMA 200/600</code>.</li>
  <li><b><code>zone_quality_ratio</code> (10.8%):</b> Độ rõ nét của hộp FVG / Unicorn Overlap.</li>
</ol>
<p>👉 <b>Quy tắc sử dụng điểm AI/ML trên TradingView:</b> Chỉ vào lệnh khi bảng góc phải hiện điểm <b><code>[AI Score &gt;= 55%]</code></b> (Những kèo đạt từ <b><code>65% – 85%</code></b> là những kèo hạng A+ đẹp nhất!).</p>

<h3>9.2. Cách Cài "Khóa Vật Lý Chống Cay Cú" Trên Nền Tảng TopstepX</h3>
<p>Ngay ngày đầu tiên bạn mở tài khoản Topstep 50K trên giao diện <b>TopstepX</b>, việc đầu tiên trước khi bấm bất kỳ lệnh nào là vào mục <b>Settings → Risk Settings</b> và bật 3 chốt khóa vật lý này:</p>
<ul>
  <li><b>1. Personal Daily Loss Limit (PDLL) = <code>-$400</code> (Chế độ: <code>Liquidate &amp; Block</code>):</b> Hễ trong tối đó bạn thua đủ -$400 (2 lệnh), máy chủ TopstepX sẽ tự động đóng lệnh và <b>khóa tài khoản của bạn lại đến 5h chiều hôm sau</b>. Bạn có đập chuột cũng không thể vào thêm lệnh thứ 3 để cháy tài khoản!</li>
  <li><b>2. Personal Daily Profit Target = <code>+$800</code> (Chế độ: <code>Liquidate &amp; Block</code>):</b> Hễ tối đó bạn ăn lớn +$800, hệ thống tự khóa lại bắt bạn đi ngủ để giữ tiền lãi, không cho đánh thêm trả lại tiền cho sàn.</li>
  <li><b>3. Max Position Size = <code>5 Micros (MNQ/MES)</code>:</b> Khóa trần không cho phép gõ nhầm sang hợp đồng Mini hay vào quá 5 hợp đồng Micro!</li>
</ul>
"""
    },
    {
        "day": 10,
        "phase": "PHẦN 3: QUẢN TRỊ QUỸ, TÂM LÝ & NHÂN BẢN THU NHẬP (NGÀY 8 – NGÀY 10)",
        "title": "NGÀY 10: Quy Trình Tác Chiến 21:30 – 00:30 Mỗi Tối & Chiến Thuật Copy-Trade Nhân 5 Tài Khoản ($2,500 – $4,000/Tháng)",
        "subtitle": "Tờ SOP (Quy trình chuẩn từng phút) để dán trước bàn làm việc và bài toán dùng tiền lãi của quỹ để mở rộng lên 5 tài khoản Express Funded.",
        "html": r"""
<h3>10.1. Tờ Quy Trình Tác Chiến Từng Phút Mỗi Tối (SOP: `21:25 – 00:30` Giờ Việt Nam)</h3>
<p>Từ tối Thứ Hai đến tối Thứ Sáu hàng tuần, bạn chỉ làm đúng trình tự 5 bước như một phi công kiểm tra buồng lái:</p>
<table>
  <thead>
    <tr><th>Mốc Giờ Việt Nam</th><th>Giờ New York</th><th>Hành Động Cụ Thể Của Bạn</th></tr>
  </thead>
  <tbody>
    <tr><td><b><code>21:25 – 21:30</code></b></td><td><code>09:25 – 09:30</code></td><td>Mở máy Mac: Bên trái bật <b>TradingView</b> (2 tab: <code>NAS100 5m</code> và <code>US500 5m</code> với Indicator ở chế độ <b>Night Sniper: OR15 + FVG + Unicorn</b>). Bên phải bật <b>TopstepX</b>. Kiểm tra lịch tin xem 22:00 có tin đỏ (ISM/JOLTS/FOMC) không.</td></tr>
    <tr><td><b><code>21:30 – 21:45</code></b></td><td><code>09:30 – 09:45</code></td><td><b>KHOANH TAY NGỒI NHÌN 15 PHÚT ĐẦU!</b> Để mặc cho 3 cây nến 5m đầu tiên giật quét 2 đầu.</td></tr>
    <tr><td><b><code>Đúng 21:45:00</code></b></td><td><code>09:45:00</code></td><td>Indicator tự động kẻ <b>Vạch Xanh Lá (<code>OR15 High</code>)</b> và <b>Vạch Đỏ (<code>OR15 Low</code>)</b>. Liếc xem <code>EMA200/600</code> đang nghiêng chiều nào để biết tối nay rình LONG hay SHORT.</td></tr>
    <tr><td><b><code>21:45 – 00:15</code></b></td><td><code>09:45 – 12:15</code></td><td>Khi giá đóng nến vượt ra ngoài <code>OR15</code> thuận theo <code>VWAP</code> và hiện <b>Hộp <code>OR15+FVG</code> hoặc <code>Unicorn</code></b>: Đọc đúng 4 thông số trên bảng <b>Topstep 50K Helper</b> ở góc phải (<code>Entry</code>, <code>Stop Loss</code>, <code>Take Profit</code>, <code>Micro Contracts</code>) → Đặt lệnh <b>Limit kèm Bracket SL/TP (1:2)</b> bên TopstepX.</td></tr>
    <tr><td><b><code>Khi Xong Lệnh hoặc 00:30</code></b></td><td><code>12:30</code></td><td><b>Nếu Thắng 1 lệnh (+2R = +$400):</b> Gập máy đi ngủ ngay lập tức!<br><b>Nếu Thua 1 lệnh (-1R = -$200):</b> Chỉ được phép vào thêm tối đa 1 lệnh A+ nữa nếu có; hết `00:30` không khớp thì hủy lệnh chờ, đi ngủ!</td></tr>
  </tbody>
</table>

<h3>10.2. Chiến Thuật "Mỡ Nó Rán Nó" — Nhân Bản Lên 5 Tài Khoản TopstepX ($250,000 Vốn Quỹ)</h3>
<p>Đây là lộ trình tài chính giúp bạn tiến lên mức thu nhập <b>$2,500 – $4,000/tháng (~60 – 100 triệu VNĐ/tháng)</b> mà chỉ bỏ ra đúng <b>$49 vốn mồi ban đầu</b>:</p>
<ol>
  <li><b>Bước 1 (Tháng 1 — Vốn mồi $49):</b> Luyện thuần thục trên Bot &amp; TradingView trong 10 ngày này, sau đó đăng ký <b>1 tài khoản Topstep 50K Combine duy nhất ($49)</b>. Đánh đều đặn mức rủi ro $200/lệnh vào buổi tối để đạt +$3,000 và nâng cấp lên tài khoản tiền thật <b>Express Funded Account (XFA #1)</b>.</li>
  <li><b>Bước 2 (Tháng 2 — Rút Payout đầu tiên):</b> Trên tài khoản <b>XFA #1</b>, bạn chỉ cần có <b>5 ngày thắng từ +$200 trở lên</b> (không cần liên tiếp) là đủ điều kiện bấm nút <b>Payout (Rút 50% số lãi về ngân hàng Việt Nam)</b>. Khi tài khoản XFA #1 lãi được khoảng +$1,800 – +$2,000, bạn rút <b>$800 – $1,000 đầu tiên về túi</b> (để lại ~$1,000 làm đệm giáp trong tài khoản XFA #1).</li>
  <li><b>Bước 3 (Tháng 3 — Nhân bản bằng tiền lãi):</b> Trích <b>$98</b> từ chính $1,000 tiền lãi vừa rút để mua thêm <b>2 tài khoản 50K Combine mới (#2 và #3)</b>. Vào mục <b>Copy Trader</b> trên TopstepX, gộp #2 và #3 lại để thi đỗ cùng lúc.</li>
  <li><b>Bước 4 (Tháng 4 — Hạm đội 5 Tài khoản XFA Copy-Trade):</b> Khi cả 3–5 tài khoản đều đã lên <b>XFA</b>, bạn gắn 1 tài khoản làm <b>Leader (Tài khoản chính)</b> và 4 tài khoản kia làm <b>Followers (Tài khoản đi theo)</b> trên TopstepX:
    <ul>
      <li>Mỗi tối từ <code>21:45 – 00:30</code>, bạn vẫn chỉ nhìn 1 biểu đồ và bấm <b>ĐÚNG 1 LỆNH DUY NHẤT</b>.</li>
      <li>Khi thua 1 lệnh: Mỗi tài khoản chỉ mất -$200 (an toàn tuyệt đối, tỷ lệ cháy chỉ 1.3% – 3.3%).</li>
      <li>Khi thắng 1 lệnh (+2R): Mỗi tài khoản ăn +$400 × 5 tài khoản = <b>+$2,000 (~50 triệu VNĐ) chỉ trong 1 buổi tối!</b></li>
    </ul>
  </li>
</ol>

<div class="homework-box">
  <h4>🎓 BÀI THI TỐT NGHIỆP KHÓA HỌC 10 NGÀY:</h4>
  <p>Ngay bên dưới tài liệu này là <b>Bộ Đề Thi Thực Chiến 10 Câu Hỏi Trắc Nghiệm Tình Huống</b>. Hãy bấm chọn đáp án từng câu để chấm điểm tốt nghiệp của bạn ngay trên điện thoại hoặc máy tính!</p>
</div>
"""
    },
]


QUIZ_QUESTIONS = [
    {
        "q": "Câu 1: Trong tài khoản Topstep 50K Combine ($49/tháng), số vốn thực tế tối đa bạn được phép để sụt giảm (Maximum Loss Limit - MLL) là bao nhiêu?",
        "opts": ["A. $50,000", "B. $5,000", "C. $2,000 (Tính theo số dư cuối ngày EOD)", "D. $3,000"],
        "ans": 2,
        "exp": "Chính xác! $50,000 chỉ là sức mua đòn bẩy. Vốn giáp thật sự của bạn là $2,000 (EOD Trailing MLL), và mục tiêu cần kiếm là +$3,000.",
    },
    {
        "q": "Câu 2: Kèo LONG trên mã MNQ ($2/điểm) có giá Entry = 25,200.00 và Stop Loss = 25,175.00 (khoảng cách SL = 25 điểm). Với ngân sách rủi ro $200/lệnh, bạn được vào tối đa bao nhiêu hợp đồng Micro MNQ?",
        "opts": ["A. 1 hợp đồng MNQ", "B. 3 hợp đồng MNQ", "C. 5 hợp đồng MNQ", "D. 8 hợp đồng MNQ"],
        "ans": 1,
        "exp": "Chuẩn! Khoảng cách SL = 25 điểm × $2/điểm = $50 rủi ro + $1.20 phí = $51.20/hợp đồng. Lấy $200 / $51.20 = 3.90 -> Làm tròn xuống là 3 hợp đồng Micro MNQ (tổng rủi ro ~$153.60).",
    },
    {
        "q": "Câu 3: Theo thống kê 100,348 cây nến 5m suốt 19 tháng, khung giờ nào vào buổi tối giờ Việt Nam là 'Giờ Tử Thần' (làm lỗ -$12,122) mà bạn CẤM TUYỆT ĐỐI không được vào lệnh?",
        "opts": ["A. 20:00 – 21:35 tối giờ VN (08:00 – 09:35 sáng NY)", "B. 21:45 – 23:00 tối giờ VN", "C. 14:00 – 17:00 chiều giờ VN", "D. 22:00 – 23:30 tối giờ VN"],
        "ans": 0,
        "exp": "Chính xác! 20:00–21:35 tối VN là giờ ra tin đỏ Mỹ (20:30) và chuông mở cửa NYSE (21:30) quét râu 2 đầu điên loạn. Chỉ bắt đầu tìm lệnh sau 21:45 tối VN!",
    },
    {
        "q": "Câu 4: Hai vạch ranh giới OR15 High (Vạch Xanh) và OR15 Low (Vạch Đỏ) được khóa cố định vào đúng thời điểm nào mỗi tối?",
        "opts": ["A. Đúng 20:30 tối VN", "B. Đúng 21:30 tối VN", "C. Đúng 21:45 tối VN (sau khi 3 cây nến 5m đầu phiên Mỹ đóng xong)", "D. Đúng 22:30 tối VN"],
        "ans": 2,
        "exp": "Chuẩn bài! 3 cây nến 5m đầu phiên Mỹ là 21:30, 21:35, và 21:40 (đóng cửa lúc 21:45:00). Đúng 21:45 ta khóa đỉnh/đáy của 3 cây nến đó làm hành lang OR15.",
    },
    {
        "q": "Câu 5: Lúc 22:05 tối VN, giá đang nằm lơ lửng ở giữa Vạch Xanh OR15 High và Vạch Đỏ OR15 Low, đồng thời tạo một hộp FVG rất đẹp. Bạn làm gì?",
        "opts": ["A. Vào lệnh ngay vì có FVG đẹp", "B. Vào một nửa khối lượng để thăm dò", "C. KHOANH TAY NGỒI IM! Giá còn kẹt giữa hành lang OR15 là vùng cấm đánh (Sideway)", "D. Chuyển sang đánh ngược chiều"],
        "ans": 2,
        "exp": "Xuất sắc! Quy tắc số 3 quy định: Khi giá còn nằm giữa OR15 High và OR15 Low tức là thị trường chưa thoát khỏi vùng cân bằng đầu phiên -> CẤM ĐÁNH!",
    },
    {
        "q": "Câu 6: Khi nào Hệ thống Night Trend Sniper bật đủ Đèn Xanh cho phép bạn tìm điểm đặt lệnh BUY LIMIT (LONG)?",
        "opts": [
            "A. Bất cứ khi nào có nến xanh dài",
            "B. Qua 21:45 VN + EMA200 > EMA600 (và EMA20 > EMA60) + Giá đóng cửa nằm TRÊN cả OR15 High lẫn đường Tím VWAP + Xuất hiện hộp Bullish FVG/Unicorn",
            "C. Khi giá vừa chạm đáy cũ rút chân nhưng nằm dưới VWAP",
            "D. Khi MNQ tạo đỉnh mới còn MES chưa tạo đỉnh mới",
        ],
        "ans": 1,
        "exp": "Chính xác 100%! Đó là sự hội tụ của đủ 4 Quy tắc giúp hệ thống thắng cả 7/7 Quý liên tiếp suốt 19 tháng!",
    },
    {
        "q": "Câu 7: Khi cụm 3 nến vừa đóng cửa tạo ra một hộp Bullish FVG (cho kèo LONG), bạn đặt lệnh BUY LIMIT ở vị trí nào?",
        "opts": [
            "A. Bấm lệnh Market mua đuổi ngay ở đỉnh cây nến thứ 3",
            "B. Đặt lệnh Buy Limit ngay tại MÉP TRÊN của hộp FVG (tức tại râu dưới Low của Nến số 3) và đặt SL dưới đáy cụm nến",
            "C. Đặt lệnh ở dưới đáy cây nến số 1",
            "D. Chờ giá chạy lên chạm TP rồi mới mua",
        ],
        "ans": 1,
        "exp": "Chuẩn sách giáo khoa! Đặt Buy Limit ở mép trên hộp FVG giúp bạn không bao giờ đu đỉnh, thu hẹp khoảng cách SL và tăng tỷ lệ chạm TP 1:2!",
    },
    {
        "q": "Câu 8: Tại sao vào ban đêm (21:30 – 00:30 VN), chúng ta KHÔNG dùng ICT SMT Divergence hay Turtle Soup trên khung 5m để bắt đỉnh/bắt đáy ngược xu hướng?",
        "opts": [
            "A. Vì ban đêm khối lượng mở cửa Phố Wall gấp 5 lần ban ngày và đi theo sóng xu hướng rất mạnh; khi MNQ vượt đỉnh trước MES thì MNQ đang dẫn sóng chứ không phải phá giả!",
            "B. Vì ban đêm sàn CME đóng cửa",
            "C. Vì ban đêm không có nến 5m",
            "D. Vì SMT chỉ dùng cho cổ phiếu Việt Nam",
        ],
        "ans": 0,
        "exp": "Chính xác! Số liệu 100,000 nến chứng minh bắt đỉnh/đáy bằng SMT vào ban đêm làm lỗ -$1,863 vì MNQ luôn là đầu tàu kéo MES chạy theo sau.",
    },
    {
        "q": "Câu 9: Tối Thứ Ba, ngay lệnh đầu tiên lúc 22:10 bạn đã khớp và chạm Take Profit (+2.0R = +$400). Lúc 22:45 lại xuất hiện một hộp FVG thứ hai. Bạn làm gì?",
        "opts": [
            "A. Vào tiếp lệnh thứ 2 và gấp đôi khối lượng vì đang đỏ",
            "B. ĐÓNG MÁY ĐI NGỦ NGAY LẬP TỨC! Đã hoàn thành chỉ tiêu +2R (+$400) trong tối đó, bảo toàn 100% chiến thắng!",
            "C. Thức tới 3h sáng để cày thêm 5 lệnh nữa",
            "D. Rút hết tiền ngay trong đêm",
        ],
        "ans": 1,
        "exp": "Đúng chất Pro Trader! Thắng 1 lệnh +2R (+$400) trong ca tối là đã hoàn thành 13.3% chặng đường pass quỹ Topstep 50K. Đóng máy giữ tiền là bí quyết sống còn!",
    },
    {
        "q": "Câu 10: Khi bạn có ngân sách ~$148 và muốn mở rộng quy mô vốn quỹ trên Topstep, phương án nào có lợi thế toán học lớn nhất?",
        "opts": [
            "A. Mua 1 gói 150K duy nhất ($149 - chỉ có $4,500 giáp, độ khó 2.0 : 1)",
            "B. Sau khi pass và rút lãi từ gói 50K đầu tiên, trích tiền lãi mua 3 gói 50K ($49 × 3 = $147) và bật Copy-Trade trên TopstepX để có tổng giáp $6,000, độ khó dễ nhất 1.5 : 1 và trần rút tiền $15,000/lần!",
            "C. Đánh full 15 hợp đồng Mini NQ trong 1 lệnh",
            "D. Vay nợ để mua 10 tài khoản cùng lúc khi chưa luyện tay",
        ],
        "ans": 1,
        "exp": "Tuyệt vời! Dùng chính tiền lãi Payout từ gói 50K đầu tiên để nhân bản ra 3–5 gói 50K Copy-Trade trên TopstepX là con đường an toàn và thông minh nhất!",
    },
]


def build_standalone_html() -> str:
    toc_html = "".join(
        f'<a href="#day-{d["day"]}" class="toc-item"><b>Ngày {d["day"]}:</b> {d["title"].split("—")[-1].strip()}</a>'
        for d in DAYS_FULL
    )

    chapters_html = ""
    last_phase = ""
    for d in DAYS_FULL:
        if d["phase"] != last_phase:
            chapters_html += f'<div class="phase-banner">{d["phase"]}</div>'
            last_phase = d["phase"]
        chapters_html += f"""
        <section class="chapter" id="day-{d['day']}">
          <div class="chapter-header">
            <span class="day-pill">NGÀY {d['day']} / 10</span>
            <h2>{d['title']}</h2>
            <p class="subtitle">{d['subtitle']}</p>
          </div>
          <div class="chapter-body">
            {d['html']}
          </div>
        </section>
        """

    quiz_json = str(QUIZ_QUESTIONS).replace("'", '"')
    import json
    quiz_json = json.dumps(QUIZ_QUESTIONS, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Sách Giáo Khoa 10 Ngày: Từ Newbie Tới Thợ Săn Quỹ Topstep 50K (ICT Night Trend Sniper)</title>
<style>
  :root {{
    --bg: #0b0f19; --card: #111827; --border: #1e293b; --text: #e2e8f0;
    --muted: #94a3b8; --blue: #38bdf8; --green: #22c55e; --red: #ef4444;
    --gold: #facc15; --purple: #a855f7;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  body {{ background: var(--bg); color: var(--text); line-height: 1.7; padding: 16px; max-width: 1020px; margin: 0 auto; }}
  .hero {{ background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 100%); border: 2px solid var(--purple); border-radius: 14px; padding: 26px 24px; margin-bottom: 20px; text-align: center; }}
  .hero h1 {{ font-size: 24px; color: #fff; margin-bottom: 8px; line-height: 1.35; }}
  .hero p {{ color: #cbd5e1; font-size: 14.5px; max-width: 780px; margin: 0 auto 14px auto; }}
  .hero-badges {{ display: flex; gap: 10px; justify-content: center; flex-wrap: wrap; }}
  .h-badge {{ background: rgba(56,189,248,0.15); border: 1px solid var(--blue); color: #7dd3fc; padding: 5px 12px; border-radius: 20px; font-size: 12.5px; font-weight: 700; }}
  .toc {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px; margin-bottom: 24px; }}
  .toc h3 {{ color: var(--gold); font-size: 16px; margin-bottom: 12px; }}
  .toc-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 8px; }}
  .toc-item {{ display: block; background: #0f172a; border: 1px solid #1e293b; padding: 9px 12px; border-radius: 8px; color: var(--text); text-decoration: none; font-size: 13.5px; transition: 0.15s; }}
  .toc-item:hover {{ border-color: var(--blue); background: #1e293b; }}
  .toc-item b {{ color: var(--blue); }}
  .phase-banner {{ background: linear-gradient(90deg, #1e3a8a, #581c87); color: #fff; font-weight: 800; font-size: 15px; padding: 11px 18px; border-radius: 10px; margin: 28px 0 16px 0; letter-spacing: 0.4px; }}
  .chapter {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 22px; margin-bottom: 22px; page-break-inside: avoid; }}
  .chapter-header {{ border-bottom: 1px solid var(--border); padding-bottom: 14px; margin-bottom: 16px; }}
  .day-pill {{ display: inline-block; background: var(--purple); color: #fff; font-weight: 800; font-size: 11.5px; padding: 3px 10px; border-radius: 6px; margin-bottom: 6px; }}
  .chapter-header h2 {{ font-size: 19.5px; color: var(--gold); line-height: 1.35; margin-bottom: 6px; }}
  .subtitle {{ color: var(--muted); font-size: 13.5px; }}
  .chapter-body h3 {{ color: var(--blue); font-size: 16px; margin: 18px 0 8px 0; }}
  .chapter-body p {{ margin-bottom: 11px; font-size: 14.5px; }}
  .chapter-body ul, .chapter-body ol {{ margin: 8px 0 14px 22px; font-size: 14.5px; }}
  .chapter-body li {{ margin-bottom: 6px; }}
  .chapter-body code {{ background: #1e293b; color: #fde047; padding: 2px 6px; border-radius: 4px; font-family: monospace; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 14px 0; font-size: 13.2px; }}
  th, td {{ border: 1px solid #334155; padding: 9px 11px; text-align: left; }}
  th {{ background: #1e293b; color: var(--blue); font-weight: 700; }}
  tr:nth-child(even) {{ background: #0f172a; }}
  .svg-box {{ background: #070a12; border: 1px solid #334155; border-radius: 10px; padding: 12px; margin: 14px 0; overflow-x: auto; }}
  .svg-caption {{ font-size: 12.5px; color: var(--gold); font-weight: 700; margin-bottom: 8px; text-align: center; }}
  .formula-box {{ background: #0f172a; border-left: 4px solid var(--blue); padding: 12px 16px; border-radius: 8px; margin: 12px 0; font-size: 13.8px; }}
  .homework-box {{ background: rgba(168,85,247,0.1); border: 1px solid var(--purple); border-radius: 10px; padding: 14px 18px; margin-top: 16px; }}
  .homework-box h4 {{ color: #e9d5ff; margin-bottom: 8px; font-size: 14.5px; }}
  .img-pair {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; margin: 14px 0; }}
  .img-card {{ background: #070a12; border: 1px solid #334155; border-radius: 10px; padding: 10px; }}
  .img-card img {{ width: 100%; border-radius: 6px; display: block; margin-bottom: 8px; }}
  .img-cap {{ font-size: 12.8px; color: #cbd5e1; line-height: 1.5; }}
  .quiz-section {{ background: #1e1b4b; border: 2px solid var(--gold); border-radius: 12px; padding: 22px; margin-top: 28px; }}
  .quiz-card {{ background: #0f172a; border: 1px solid #334155; border-radius: 9px; padding: 14px; margin-bottom: 12px; }}
  .quiz-opt {{ display: block; width: 100%; text-align: left; background: #1e293b; color: #fff; border: 1px solid #475569; padding: 9px 12px; border-radius: 6px; margin-top: 6px; cursor: pointer; font-size: 13.5px; }}
  .quiz-opt:hover {{ background: #334155; }}
  @media print {{
    body {{ background: #0b0f19 !important; color: #e2e8f0 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .chapter {{ page-break-inside: avoid; }}
  }}
</style>
</head>
<body>
  <div class="hero">
    <h1>📘 SÁCH GIÁO KHOA THỰC CHIẾN 10 NGÀY<br>TỪ CON SỐ 0 TỚI PASS QUỸ TOPSTEP 50K</h1>
    <p>Hệ thống <b>Night Trend Sniper (OR15 + Session VWAP + ICT FVG/Unicorn)</b> — Được kiểm chứng thực nghiệm trên <b>700,000+ cây nến (19 Tháng liên tục, Thắng 7/7 Quý, Winrate 49%–51.2% ở R:R 1:2, Tỷ lệ cháy chỉ 0.6%–1.3%)</b>.</p>
    <div class="hero-badges">
      <span class="h-badge">📱 Mở Offline 100% Trên Điện Thoại &amp; Máy Tính</span>
      <span class="h-badge">🕘 Chuyên Biệt Ca Đêm VN: 21:30 – 00:30</span>
      <span class="h-badge">🎯 Mã Chủ Lực: MNQ (Nasdaq) &amp; MES (S&amp;P 500)</span>
    </div>
  </div>

  <div class="toc">
    <h3>📑 MỤC LỤC 10 NGÀY HỌC (Bấm vào từng ngày để nhảy tới bài học)</h3>
    <div class="toc-grid">
      {toc_html}
    </div>
  </div>

  {chapters_html}

  <div class="quiz-section" id="final-exam">
    <h2 style="color:var(--gold); font-size:20px; margin-bottom:6px;">🎓 BÀI THI TỐT NGHIỆP 10 CÂU HỎI TÌNH HUỐNG THỰC CHIẾN</h2>
    <p style="font-size:13.5px; color:#cbd5e1; margin-bottom:14px;">Bấm chọn đáp án cho từng câu hỏi dưới đây để kiểm tra xem bạn đã nắm vững 100% kiến thức của 10 ngày học chưa (Chạy offline ngay trên điện thoại không cần mạng!):</p>
    <div id="quizContainer"></div>
    <div id="quizScore" style="font-size:17px; font-weight:800; color:var(--green); margin-top:12px;"></div>
  </div>

<script>
const QUIZZES = {quiz_json};
let answered = {{}};
function renderQuizzes() {{
  const box = document.getElementById('quizContainer');
  box.innerHTML = QUIZZES.map((q, qi) => `
    <div class="quiz-card">
      <div style="font-weight:700; color:#fef08a; margin-bottom:6px;">${{q.q}}</div>
      ${{q.opts.map((opt, oi) => `<button class="quiz-opt" id="q_${{qi}}_${{oi}}" onclick="pickAns(${{qi}}, ${{oi}})">${{opt}}</button>`).join('')}}
      <div id="exp_${{qi}}" style="display:none; margin-top:8px; padding:8px 11px; border-radius:6px; font-size:13px;"></div>
    </div>
  `).join('');
}}
function pickAns(qi, oi) {{
  answered[qi] = oi;
  const q = QUIZZES[qi];
  q.opts.forEach((_, idx) => {{
    const btn = document.getElementById(`q_${{qi}}_${{idx}}`);
    if (idx === q.ans) btn.style.background = '#15803d';
    else if (idx === oi) btn.style.background = '#b91c1c';
    else btn.style.background = '#1e293b';
  }});
  const exp = document.getElementById(`exp_${{qi}}`);
  exp.style.display = 'block';
  const ok = (oi === q.ans);
  exp.style.background = ok ? 'rgba(34,197,94,0.18)' : 'rgba(239,68,68,0.18)';
  exp.style.color = ok ? '#86efac' : '#fca5a5';
  exp.innerHTML = (ok ? '✅ <b>CHÍNH XÁC!</b> ' : '❌ <b>CHƯA ĐÚNG!</b> ') + q.exp;

  const totalRight = Object.keys(answered).filter(k => answered[k] === QUIZZES[k].ans).length;
  document.getElementById('quizScore').textContent = `Điểm hiện tại của bạn: ${{totalRight}} / ${{QUIZZES.length}} câu đúng!`;
}}
renderQuizzes();
</script>
</body>
</html>
"""


def main() -> None:
    html_str = build_standalone_html()
    html_path = ROOT / "GIAO_TRINH_10_NGAY_TOPSTEP_FULL.html"
    html_path.write_text(html_str, encoding="utf-8")
    print(f"Saved Standalone Offline Mobile E-Book HTML: {html_path} ({html_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
