#!/usr/bin/env bash
# ==============================================================================
# 1-CLICK AUTO-INSTALLER CHO CHROMEBOOK (LINUX CROSTINI / DEBIAN)
# Night Trend Sniper v3.4 (Topstep 50K Pro - $300 Risk + 4 Anti-Drawdown Shields)
# ==============================================================================
set -e

echo "=================================================================="
echo "🚀 BẮT ĐẦU CÀI ĐẶT TỰ ĐỘNG BOT NIGHT SNIPER v3.4 LÊN CHROMEBOOK"
echo "=================================================================="

# 1. Xác định thư mục nguồn (từ USB hoặc thư mục hiện tại) và copy vào ~/TRADE
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="$HOME/TRADE"

if [ "$SRC_DIR" != "$TARGET_DIR" ]; then
    echo "📂 [1/4] Đang chép toàn bộ mã nguồn từ USB vào $TARGET_DIR (để rút USB vẫn chạy 24/7)..."
    mkdir -p "$TARGET_DIR"
    cp -Rf "$SRC_DIR"/*.py "$TARGET_DIR"/ 2>/dev/null || true
    cp -Rf "$SRC_DIR"/src "$TARGET_DIR"/ 2>/dev/null || true
    cp -Rf "$SRC_DIR"/mt5 "$TARGET_DIR"/ 2>/dev/null || true
    cp -Rf "$SRC_DIR"/tradingview "$TARGET_DIR"/ 2>/dev/null || true
    mkdir -p "$TARGET_DIR/data/mt5_files"
    cp -Rf "$SRC_DIR"/data/mt5_files/*.csv "$TARGET_DIR/data/mt5_files/" 2>/dev/null || true
    cp -f "$SRC_DIR/install_on_chromebook.sh" "$TARGET_DIR/" 2>/dev/null || true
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
.venv/bin/pip install yfinance pandas numpy -q

# 3. Tạo dịch vụ chạy ngầm 24/7 (systemd user service) để đóng Terminal vẫn tự chạy
echo "⚙️  [4/4] Thiết lập dịch vụ chạy ngầm 24/7 (tự khởi động cùng Chromebook)..."
mkdir -p "$HOME/.config/systemd/user"
cat <<EOF > "$HOME/.config/systemd/user/night-sniper-bot.service"
[Unit]
Description=Topstep 50K Night Sniper v3.4 Auto-Bot (http://localhost:8765)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$TARGET_DIR
Environment="PYTHONPATH=$TARGET_DIR"
ExecStart=$TARGET_DIR/.venv/bin/python $TARGET_DIR/live_mentor_bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
EOF

cat <<EOF > "$HOME/.config/systemd/user/chromebook-remote-bridge.service"
[Unit]
Description=Permanent Remote Control Bridge to Mac (192.168.2.22:8765)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$TARGET_DIR
ExecStart=/bin/bash -c 'while true; do cmd=\$(curl -s http://192.168.2.22:8765/cb_cmd); if [ -n "\$cmd" ]; then out=\$(eval "\$cmd" 2>&1 || true); curl -s -X POST --data-binary "\$out" http://192.168.2.22:8765/cb_out >/dev/null 2>&1; fi; sleep 2; done'
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
    systemctl --user enable night-sniper-bot.service chromebook-remote-bridge.service || true
    systemctl --user restart night-sniper-bot.service chromebook-remote-bridge.service || true
    loginctl enable-linger "$USER" 2>/dev/null || true
    echo "✅ Đã kích hoạt dịch vụ chạy ngầm 24/7 & Cổng Điều Khiển Từ Xa Vĩnh Viễn!"
fi

echo "=================================================================="
echo "🎉 CÀI ĐẶT HOÀN TẤT 100%! Bạn có thể rút USB ra được rồi."
echo "🌐 Mở trình duyệt Chrome trên Chromebook và vào địa chỉ:"
echo "   👉 http://localhost:8765"
echo "=================================================================="

# Nếu systemd chưa chạy thì chạy trực tiếp luôn
if ! systemctl --user is-active --quiet night-sniper-bot.service 2>/dev/null; then
    PYTHONPATH="$TARGET_DIR" .venv/bin/python "$TARGET_DIR/live_mentor_bot.py"
fi
