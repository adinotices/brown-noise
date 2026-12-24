#!/usr/bin/env bash
# Installs Brown Noise for your own account. Run: bash install.sh  (no sudo)
# To remove it again: bash install.sh remove
set -euo pipefail
[ "$(id -u)" -ne 0 ] || { echo "Run this without sudo."; exit 1; }
cd "$(dirname "$0")"
LIB="$HOME/.local/lib/brown-noise"
SHARE="$HOME/.local/share"
if [ "${1:-}" = remove ]; then
  rm -f "$LIB/brown_noise.py" "$SHARE/applications/io.github.adinotices.BrownNoise.desktop" \
    "$HOME/.cache/brown-noise"/loop-1.s16* "$HOME/.config/brown-noise/volume"
  find "$SHARE/icons/hicolor" -name brown-noise.png -delete 2>/dev/null || true
  rmdir "$LIB" "$HOME/.cache/brown-noise" "$HOME/.config/brown-noise" 2>/dev/null || true
  echo "Brown Noise is removed."
  exit 0
fi
python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' brown_noise.py
python3 -I -c 'import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("Gst", "1.0")
from gi.repository import Adw, Gst
assert (Adw.MAJOR_VERSION, Adw.MINOR_VERSION) >= (1, 5)
Gst.init(None)
for part in ("appsrc", "volume", "audioconvert", "audioresample", "pulsesink"):
    assert Gst.ElementFactory.find(part), part' || {
  echo "Needs GTK 4, libadwaita 1.5 or newer and GStreamer. Nothing was installed."
  exit 1
}
install -D -m 0644 brown_noise.py "$LIB/brown_noise.py"
(cd data/icons && find hicolor -name brown-noise.png -print0) | while IFS= read -r -d '' f; do
  install -D -m 0644 "data/icons/$f" "$SHARE/icons/$f"
done
mkdir -p "$SHARE/applications"
sed "s|@HOME@|$HOME|g" io.github.adinotices.BrownNoise.desktop > "$SHARE/applications/io.github.adinotices.BrownNoise.desktop"
update-desktop-database "$SHARE/applications" 2>/dev/null || true
python3 -I "$LIB/brown_noise.py" --make   # the minute of sound, a few seconds of work
echo "Installed. Open Brown Noise from the app launcher."
