#!/usr/bin/env bash
# ==============================================================================
# 1-CLICK AUTO-INSTALLER CHO CHROMEBOOK (LINUX CROSTINI / DEBIAN)
# Topstep 50K Night Sniper v3.4 Auto-Pilot (MNQ + MES • Khóa SL -$200)
# ==============================================================================
set -e

echo "=================================================================="
echo "🚀 BẮT ĐẦU CÀI ĐẶT BOT NIGHT SNIPER v3.4 LÊN CHROMEBOOK (TRẠM TREO 24/7)"
echo "=================================================================="

# 0. Cài đặt git & curl nếu máy Chromebook mới chưa có
if ! command -v git >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1; then
    echo "📦 [0/4] Đang cài đặt git & curl..."
    sudo apt-get update -y && sudo apt-get install -y git curl
fi

TARGET_DIR="$HOME/TRADE"

# 1. Tải hoặc cập nhật mã nguồn mới nhất từ GitHub
if [ ! -d "$TARGET_DIR/.git" ]; then
    echo "📥 [1/4] Đang tải mã nguồn chuẩn mới nhất từ GitHub về $TARGET_DIR..."
    rm -rf "$TARGET_DIR"
    git clone https://github.com/BinhNguyen394/topstep-night-sniper-v34.git "$TARGET_DIR"
else
    echo "🔄 [1/4] Đang cập nhật phiên bản mới nhất từ GitHub..."
    cd "$TARGET_DIR" && git pull origin main || true
fi

cd "$TARGET_DIR"

# 2. Kiểm tra & cài đặt python3-venv trên Chromebook Linux (Debian)
echo "🔧 [2/4] Kiểm tra môi trường Python trên Chromebook..."
if ! python3 -m venv --help >/dev/null 2>&1; then
    echo "📦 Đang cài đặt python3-venv & python3-pip..."
    sudo apt-get update -y && sudo apt-get install -y python3-venv python3-pip
fi

if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi

echo "📦 [3/4] Đang cài đặt thư viện định lượng (yfinance, pandas, numpy)..."
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt -q

# 3. Tạo dịch vụ chạy ngầm 24/7 (systemd user service) để đóng Terminal vẫn tự chạy
echo "⚙️  [4/4] Thiết lập dịch vụ chạy ngầm 24/7 (tự khởi động & tự cập nhật khi mở Chromebook)..."
mkdir -p "$HOME/.config/systemd/user"
rm -f "$HOME/.config/systemd/user/chromebook-remote-bridge.service"

cat <<EOF > "$HOME/.config/systemd/user/night-sniper-bot.service"
[Unit]
Description=Topstep 50K Night Sniper v3.4 Auto-Bot (http://localhost:8765)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$TARGET_DIR
Environment="PYTHONPATH=$TARGET_DIR"
Environment="AUTO_SELF_UPDATE=1"
ExecStartPre=-/usr/bin/git pull --ff-only origin main
ExecStart=$TARGET_DIR/.venv/bin/python $TARGET_DIR/live_mentor_bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
    systemctl --user disable chromebook-remote-bridge.service 2>/dev/null || true
    systemctl --user enable night-sniper-bot.service || true
    systemctl --user restart night-sniper-bot.service || true
    loginctl enable-linger "$USER" 2>/dev/null || true
    echo "✅ Đã kích hoạt dịch vụ chạy ngầm 24/7 trên Chromebook!"
fi

echo "=================================================================="
echo "🎉 CÀI ĐẶT HOÀN TẤT 100%! Chromebook đã sẵn sàng làm Trạm Treo Bot 24/7."
echo "🌐 Mở Chrome trên Chromebook vào: http://localhost:8765 -> Tab 3"
echo "=================================================================="

if ! systemctl --user is-active --quiet night-sniper-bot.service 2>/dev/null; then
    echo "⚙️  Khởi chạy ngầm dự phòng qua setsid (đóng Terminal vẫn chạy)..."
    pkill -f "live_mentor_bot.py" 2>/dev/null || true
    PYTHONPATH="$TARGET_DIR" setsid "$TARGET_DIR/.venv/bin/python" "$TARGET_DIR/live_mentor_bot.py" </dev/null >/tmp/night_sniper_bot.log 2>&1 &
    sleep 2
fi
