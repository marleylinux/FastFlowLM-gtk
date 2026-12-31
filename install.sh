#!/bin/bash
# FastFlowLM-gtk manual installer (mirrors PKGBUILD)
# Run with: sudo ./install.sh

set -e
cd "$(dirname "$0")"

if [ "$EUID" -ne 0 ]; then
  echo "Please run as root (sudo ./install.sh)"
  exit 1
fi

echo "==> Checking system dependencies..."
if command -v pacman >/dev/null 2>&1; then
    pacman -S --needed --noconfirm fastflowlm python python-gobject gtk4 libadwaita libsoup3 gtksourceview5 python-psutil xrt-plugin-amdxdna 2>/dev/null || echo "  -> Warning: pacman dependency installation step failed or was skipped. Make sure all dependencies are installed."
else
    echo "  -> Non Arch system detected. Skipping pacman step. Make sure these are installed:"
    echo "     python>=3.11 gtk4>=4.16 libadwaita>=1.6 gtksourceview5 libsoup3 python-gobject python-psutil fastflowlm xrt-plugin-amdxdna"
fi

if ! command -v python3 &> /dev/null; then
  echo "Error: python3 is not installed. Please install Python 3.11 or newer." >&2
  exit 1
fi

if ! python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" &> /dev/null; then
  echo "Error: Python 3.11+ is required." >&2
  exit 1
fi

echo "==> Installing FastFlowLM-gtk..."

INSTALL_DIR="/usr/share/fastflowlm-gtk"
BIN_DIR="/usr/bin"
APP_DIR="/usr/share/applications"

mkdir -p "$INSTALL_DIR"
mkdir -p "$APP_DIR"

echo "  -> Copying Python files and assets..."
rm -rf "$INSTALL_DIR/__pycache__" "$INSTALL_DIR/assets"
rm -f "$INSTALL_DIR"/*.py
mkdir -p "$INSTALL_DIR/assets"
cp src/*.py "$INSTALL_DIR/"
chmod 644 "$INSTALL_DIR"/*.py
chmod 755 "$INSTALL_DIR/app.py"
python3 -m compileall -q -f -d "$INSTALL_DIR" "$INSTALL_DIR"

cp -R src/assets/. "$INSTALL_DIR/assets/"
find "$INSTALL_DIR/assets" -type d -exec chmod 755 {} +
find "$INSTALL_DIR/assets" -type f -exec chmod 644 {} +

echo "  -> Installing hicolor icons..."
for size in 16 24 32 48 64 128 256 512; do
    ICON_DIR="/usr/share/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$ICON_DIR"
    if [ -f "src/assets/icons/${size}x${size}/com.marley.FastFlowLM-gtk.png" ]; then
        cp "src/assets/icons/${size}x${size}/com.marley.FastFlowLM-gtk.png" "$ICON_DIR/com.marley.FastFlowLM-gtk.png"
        chmod 644 "$ICON_DIR/com.marley.FastFlowLM-gtk.png"
    fi
done

echo "  -> Installing .desktop file..."
cp com.marley.FastFlowLM-gtk.desktop "$APP_DIR/com.marley.FastFlowLM-gtk.desktop"
chmod 644 "$APP_DIR/com.marley.FastFlowLM-gtk.desktop"

echo "  -> Installing memlock configuration (/etc/security/limits.d/99-fastflowlm-gtk.conf)..."
mkdir -p /etc/security/limits.d
echo '* - memlock unlimited' > /etc/security/limits.d/99-fastflowlm-gtk.conf
chmod 644 /etc/security/limits.d/99-fastflowlm-gtk.conf
echo "     You MUST log out and back in (or reboot) for memlock limits to take effect."

echo "  -> Creating launcher..."
cat > "$BIN_DIR/fastflowlm-gtk" << EOF
#!/bin/sh
export PYTHONPATH="$INSTALL_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 "$INSTALL_DIR/app.py" "\$@"
EOF
chmod 755 "$BIN_DIR/fastflowlm-gtk"

update-desktop-database -q 2>/dev/null || true
gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true

echo ""
echo "==> Installation complete!"
echo "    Launch 'FastFlowLM-gtk' from your app menu, or run: fastflowlm-gtk"
echo ""

if [ -t 0 ]; then
    read -p "Press Enter to exit..."
fi
