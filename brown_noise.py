#!/usr/bin/env python3
"""Brown Noise: soft brown noise, a play button and a volume slider.

The sound: brown noise through a 12 dB per octave low-pass filter at 2000 Hz. A
minute of it is made once (--make) and kept; its end fades into its start, so it
can repeat without a seam."""
import array
import math
import os
import random
import sys

APP_NAME = "Brown Noise"
APP_ID = "io.github.adinotices.BrownNoise"   # also the name of the .desktop file
VERSION = "1.0"
RATE = 48000
SECONDS = 60
OVERLAP = 2    # seconds of the end that fade into the start
CUTOFF = 2000  # Hz
Q_DB = 1.0     # the filter's resonance, in dB
HEADROOM = 0.5   # the loop is stored at half height, so that peaks fit
QUIETEST, LOUDEST, USUAL = -50, 0, -25   # dB
FADE_MS, STEP_MS = 500, 20
BUFFER_MS = 400   # sound kept ready, against stutters when the computer is busy
TAIL_MS = 600   # what is still on its way to the speaker when a fade ends


# ---- the sound
def brown(n, rng):
    """n samples of brown noise that has passed the low-pass filter."""
    w = 2 * math.pi * CUTOFF / RATE
    alpha = math.sin(w) / (2 * 10 ** (Q_DB / 20))
    a0 = 1 + alpha
    b0 = (1 - math.cos(w)) / 2 / a0
    b1, a1, a2 = 2 * b0, -2 * math.cos(w) / a0, (1 - alpha) / a0
    last = x1 = x2 = y1 = y2 = 0.0
    out = array.array("d", bytes(8 * n))
    rnd = rng.random
    for i in range(-RATE, n):   # the first second only lets it settle
        last = (last + 0.02 * (2 * rnd() - 1)) / 1.02
        x = last * 3.5
        y = b0 * (x + x2) + b1 * x1 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x, y1, y
        if i >= 0:
            out[i] = y
    return out


def loop(seconds=SECONDS, overlap=OVERLAP, rng=None):
    """Stereo 16-bit samples whose end runs on smoothly into the start."""
    rng = rng or random.Random()
    n, k = int(seconds * RATE), int(overlap * RATE)
    out = array.array("h", bytes(4 * n))
    for side in (0, 1):
        s = brown(n + k, rng)
        for i in range(k):
            t = i / k * math.pi / 2
            s[i] = s[i] * math.sin(t) + s[n + i] * math.cos(t)
        out[side::2] = array.array("h", (
            max(-32767, min(32767, round(v * HEADROOM * 32767))) for v in s[:n]))
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def peak(data):
    a = array.array("h", data)
    if sys.byteorder == "big":
        a.byteswap()
    return max(max(a), -min(a))


def loop_file():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "brown-noise", "loop-1.s16")


def loop_ready():
    try:
        return os.path.getsize(loop_file()) == SECONDS * RATE * 4
    except OSError:
        return False


def make_loop():
    path = loop_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = loop()
    for _ in range(20):   # a rare high peak would distort at full volume
        if peak(data) <= HEADROOM * 32767:
            break
        data = loop()
    part = f"{path}.{os.getpid()}"
    with open(part, "wb") as f:
        f.write(data)
    os.replace(part, path)


# ---- the volume
def gain(db):
    """What the player multiplies the stored loop by."""
    return 10 ** (db / 20) / HEADROOM


def settings_file():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "brown-noise", "volume")


def load_volume():
    try:
        with open(settings_file()) as f:
            db = int(f.read())
    except (OSError, ValueError):
        return USUAL
    return db if QUIETEST <= db <= LOUDEST else USUAL


def save_volume(db):
    try:
        os.makedirs(os.path.dirname(settings_file()), exist_ok=True)
        with open(settings_file(), "w") as f:
            f.write(str(db))
    except OSError:
        pass


def run_gui():
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        gi.require_version("Gst", "1.0")
        from gi.repository import Adw, Gdk, Gio, GLib, Gst, Gtk
    except (ImportError, ValueError) as e:
        sys.exit(f"brown-noise: needs GTK 4, libadwaita and GStreamer ({e}).")

    GLib.set_prgname(APP_ID)
    GLib.set_application_name(APP_NAME)
    Gst.init(None)

    CSS = """
    .bn-hero { border-radius: 22px; padding: 28px 24px 26px 24px; background-image: linear-gradient(160deg, alpha(#8a5a3c, 0.22), alpha(#8a5a3c, 0.05)); }
    .bn-hero.playing { background-image: linear-gradient(160deg, alpha(#c07a45, 0.46), alpha(#8a5a3c, 0.14)); }
    .bn-title { font-size: 1.8em; font-weight: 800; }
    .bn-play { min-width: 76px; min-height: 76px; }
    """
    CENTER = Gtk.Align.CENTER
    VERTICAL = Gtk.Orientation.VERTICAL

    class Player:
        """Repeats the loop through GStreamer. Volume changes glide."""

        def __init__(self, sink, on_error):
            self.pipe = Gst.parse_launch(
                "appsrc name=src format=time is-live=false block=false max-bytes=96000 "
                f"caps=audio/x-raw,format=S16LE,rate={RATE},channels=2,layout=interleaved "
                "! audioconvert ! audio/x-raw,format=F32LE ! volume name=vol ! audioconvert "
                f"! audioresample ! {sink}")
            self.src, self.vol = self.pipe.get_by_name("src"), self.pipe.get_by_name("vol")
            self.src.connect("need-data", self._feed)
            self.on_error = on_error
            bus = self.pipe.get_bus()
            bus.add_signal_watch()
            bus.connect("message::error", self._error)
            self.data = None
            self.at = self.sent = 0
            self.running = False
            self.level, self.target, self.glide, self.tail = 0.0, 0.0, 0, 0

        def _feed(self, src, _length):   # runs in GStreamer's own thread
            size = RATE * 4 // 50   # 20 ms, because the volume changes once per buffer
            chunk = self.data[self.at:self.at + size]
            self.at = (self.at + size) % len(self.data)
            buf = Gst.Buffer.new_wrapped(chunk)
            buf.pts = self.sent * Gst.SECOND // RATE
            buf.duration = len(chunk) // 4 * Gst.SECOND // RATE
            self.sent += len(chunk) // 4
            src.emit("push-buffer", buf)

        def play(self, level):
            if self.data is None:
                with open(loop_file(), "rb") as f:
                    self.data = f.read()
            if not self.running:
                self.running = True
                self.level = 0.0
                self.vol.set_property("volume", 0.0)
                self.sent = 0
                self.pipe.set_state(Gst.State.PLAYING)
            self.glide_to(level)

        def stop(self):
            self.glide_to(0.0)   # turned off a little after the fade ends

        def glide_to(self, level):
            self.target = level
            self.step = (level - self.level) * STEP_MS / FADE_MS
            if not self.glide:
                self.glide = GLib.timeout_add(STEP_MS, self._step)

        def _step(self):
            self.level += self.step
            if (self.step >= 0) == (self.level >= self.target) or not self.step:
                self.level = self.target
            self.vol.set_property("volume", self.level)
            if self.level != self.target:
                return True
            self.glide = 0
            if not self.target:
                if self.tail:
                    GLib.source_remove(self.tail)
                self.tail = GLib.timeout_add(TAIL_MS, self._faded)
            return False

        def _faded(self):
            self.tail = 0
            if not self.target and not self.glide:
                self.off()
            return False

        def off(self):
            if self.glide:
                GLib.source_remove(self.glide)
                self.glide = 0
            if self.tail:
                GLib.source_remove(self.tail)
                self.tail = 0
            self.running = False
            self.level = self.target = 0.0
            self.pipe.set_state(Gst.State.NULL)

        def _error(self, _bus, message):
            self.off()
            self.on_error(message.parse_error()[0].message)

    class Window(Adw.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title=APP_NAME, icon_name="brown-noise",
                             default_width=420, default_height=600,
                             width_request=320, height_request=320)
            self.playing = False
            self.making = False
            self.saving = self.going = 0
            self.player = Player(os.environ.get(
                "BROWN_NOISE_SINK", f"pulsesink buffer-time={BUFFER_MS * 1000}"), self._broken)
            header = Adw.HeaderBar()
            about = Gtk.Button(icon_name="help-about-symbolic",
                               tooltip_text="About Brown Noise")
            about.connect("clicked", self._show_about)
            header.pack_end(about)
            page = self.page = Gtk.Box(orientation=VERTICAL, spacing=22, margin_top=10,
                                       margin_bottom=26, margin_start=16, margin_end=16)
            page.append(self._build_hero())
            page.append(self._build_volume())
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.set_child(Adw.Clamp(maximum_size=480, tightening_threshold=480, child=page))
            self.toasts = Adw.ToastOverlay(child=scroll)
            view = Adw.ToolbarView(content=self.toasts)
            view.add_top_bar(header)
            self.set_content(view)
            self.connect("close-request", self._on_close)
            self.set_focus(self.button)   # so that the spacebar plays and stops
            self._show()

        def _build_hero(self):
            hero = self.hero = Gtk.Box(orientation=VERTICAL, spacing=8,
                                       css_classes=["card", "bn-hero"])
            self.button = Gtk.Button(css_classes=["circular", "suggested-action", "bn-play"],
                                     halign=CENTER, margin_top=14)
            self.symbol = Gtk.Image(pixel_size=34)
            self.button.set_child(self.symbol)
            self.button.connect("clicked", lambda *_: self.toggle())
            self.text = Gtk.Label(css_classes=["dim-label"])
            for w in (Gtk.Image(icon_name="brown-noise", pixel_size=128, margin_bottom=4),
                      Gtk.Label(label=APP_NAME, css_classes=["bn-title"]), self.text,
                      self.button):
                hero.append(w)
            return hero

        def _build_volume(self):
            box = Gtk.Box(orientation=VERTICAL, spacing=4, css_classes=["card"])
            top = Gtk.Box(margin_top=14, margin_start=16, margin_end=16)
            top.append(Gtk.Label(label="Volume", css_classes=["heading"], hexpand=True, xalign=0))
            self.value = Gtk.Label(css_classes=["numeric", "dim-label"])
            top.append(self.value)
            self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,
                                                  QUIETEST, LOUDEST, 1)
            self.scale.set_draw_value(False)
            self.scale.add_mark(USUAL, Gtk.PositionType.BOTTOM, None)
            self.scale.set_value(load_volume())
            self.scale.set_margin_start(8)
            self.scale.set_margin_end(8)
            self.scale.set_margin_bottom(10)
            self.scale.update_property([Gtk.AccessibleProperty.LABEL], ["Volume"])
            self.scale.connect("value-changed", self._on_volume)
            box.append(top)
            box.append(self.scale)
            return box

        def _show_about(self, *_):
            Adw.AboutDialog(
                application_name=APP_NAME, application_icon="brown-noise", version=VERSION,
                comments="Soft brown noise for focus and sleep. It stops when you "
                "close the window.").present(self)

        def db(self):
            return round(self.scale.get_value())

        def _show(self):
            self.value.set_text(f"{self.db()} dB".replace("-", "\u2212"))
            (self.hero.add_css_class if self.playing
             else self.hero.remove_css_class)("playing")
            self.symbol.set_from_icon_name("media-playback-pause-symbolic" if self.playing
                                           else "media-playback-start-symbolic")
            self.button.set_tooltip_text("Stop" if self.playing else "Play")
            self.text.set_text("Getting ready…" if self.playing and self.making else
                               "Playing" if self.playing else "Press play")

        # ---- playing
        def toggle(self):
            self.playing = not self.playing
            if not self.playing:
                self.player.stop()
            elif loop_ready():
                self._start()
            elif not self.making:
                self._make()
            self._show()

        def _start(self):
            try:
                self.player.play(gain(self.db()))
            except OSError as e:
                self._broken(str(e))

        def _make(self):
            """Only the first time: another process makes the sound, in about 10 seconds."""
            try:
                p = Gio.Subprocess.new([sys.executable, "-I", os.path.abspath(__file__), "--make"],
                                       Gio.SubprocessFlags.NONE)
            except GLib.Error as e:
                self._broken(e.message)
                return
            self.making = True
            p.wait_async(None, self._made)

        def _made(self, p, result):
            self.making = False
            try:
                p.wait_finish(result)
            except GLib.Error:
                pass
            if not loop_ready():
                self._broken("The sound could not be made.")
            elif self.playing:
                self._start()
            self._show()

        def _on_volume(self, *_):
            if self.playing and not self.making:
                self.player.glide_to(gain(self.db()))
            if self.saving:
                GLib.source_remove(self.saving)
            self.saving = GLib.timeout_add(1000, self._save)
            self._show()

        def _save(self):
            self.saving = 0
            save_volume(self.db())
            return False

        def _broken(self, message):
            self.playing = False
            self.toasts.add_toast(Adw.Toast(title=f"Can't play: {message}"))
            self._show()

        def _on_close(self, *_):
            save_volume(self.db())
            if not self.player.running:
                return False
            self.playing = False
            self.player.stop()
            self.set_visible(False)   # fade out first, then really close
            if self.going:
                GLib.source_remove(self.going)
            self.going = GLib.timeout_add(FADE_MS + TAIL_MS + 200, self._gone)
            return True

        def _gone(self):
            self.going = 0
            if not self.get_visible():   # unless it was opened again meanwhile
                self.player.off()
                self.destroy()
            return False

    def activate(app):
        if app.get_windows():   # one window, one sound
            win = app.get_windows()[0]
            win._show()
            win.present()
            return
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        icons = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "icons")
        if os.path.isdir(icons):   # run from the source folder
            Gtk.IconTheme.get_for_display(display).add_search_path(icons)
        Window(app).present()

    app = Adw.Application(application_id=os.environ.get("BROWN_NOISE_ID", APP_ID))
    app.connect("activate", activate)
    app.run(None)


if __name__ == "__main__":
    if "--make" in sys.argv[1:]:
        make_loop()
    else:
        run_gui()
