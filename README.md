# Brown Noise

<img src="data/icons/hicolor/128x128/apps/brown-noise.png" alt="A sleeping brown bear with headphones" width="96">

A small Linux desktop app with one sound: soft brown noise for focus and sleep.
A play button, a volume slider, nothing else. It works offline.

<img src="data/screenshot.png" alt="Brown Noise, playing" width="360">

- The sound is brown noise through a low-pass filter at 2000 Hz.
- It makes one minute of noise once and repeats it; the end fades into the start, so there is no seam.
- When it opens, the spacebar plays and stops. It remembers the volume. Closing the window stops the sound.

Needs Python 3, GTK 4, libadwaita 1.5 or newer and GStreamer.

- Install for your account: `bash install.sh` (no sudo); `bash install.sh remove` takes it away.
- Tests: `python3 -m unittest test_brown_noise` (silent).

MIT licence, see [LICENSE](LICENSE).
