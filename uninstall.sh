#!/bin/bash
# FastFlowLM-gtk uninstaller
# Run with: sudo ./uninstall.sh

set -e

if [ "$EUID" -ne 0 ]; then
  echo "Please run as root (sudo ./uninstall.sh)"
  exit 1
fi

echo "==> Removing FastFlowLM-gtk..."

rm -f  /usr/bin/fastflowlm-gtk
rm -rf /usr/share/fastflowlm-gtk
rm -f  /usr/share/applications/com.marley.FastFlowLM-gtk.desktop
for size in 16 24 32 48 64 128 256 512; do
    rm -f "/usr/share/icons/hicolor/${size}x${size}/apps/com.marley.FastFlowLM-gtk.png"
done

echo "  -> Removing memlock config (/etc/security/limits.d/99-fastflowlm-gtk.conf)..."
rm -f /etc/security/limits.d/99-fastflowlm-gtk.conf

update-desktop-database -q 2>/dev/null || true
gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true

echo "==> Uninstall complete."

if [ -t 0 ]; then
    read -p "Press Enter to exit..."
fi
