#!/usr/bin/env python3
"""Development aid, always silent: the sound goes to a file or nowhere.

    python3 tools/preview.py OUT.png [--stopped]   save a picture of the window
    python3 tools/preview.py test                  play, change the volume, stop, measure
"""
import array
import math
import os
import sys
import tempfile
import warnings

warnings.simplefilter("ignore", DeprecationWarning)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import brown_noise as b  # noqa: E402

testing = sys.argv[1] == "test"
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = tmp
os.environ["BROWN_NOISE_ID"] = "io.github.adinotices.BrownNoisePreview"
b.make_loop()
heard = os.path.join(tmp, "heard")
os.environ["BROWN_NOISE_SINK"] = ("audio/x-raw,format=S16LE,channels=2 ! filesink sync=true "
                                  f"buffer-mode=2 location={heard}" if testing
                                  else "fakesink sync=true")


def stop(*error):
    sys.__excepthook__(*error)
    os._exit(1)


sys.excepthook = stop
import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
from gi.repository import GLib, Graphene, Gtk  # noqa: E402


def window():
    return Gtk.Window.get_toplevels().get_item(0)


def picture():
    win = window()
    page, pad = win.page, 20
    w, h = page.get_width(), page.get_height()
    shot, rect, offset = Gtk.Snapshot(), Graphene.Rect(), Graphene.Point()
    rect.init(0, 0, w + 2 * pad, h + 2 * pad)
    shot.append_color(win.get_style_context().lookup_color("window_bg_color")[1], rect)
    offset.init(pad, pad)
    shot.translate(offset)
    Gtk.WidgetPaintable.new(page).snapshot(shot, w, h)
    win.get_native().get_renderer().render_texture(shot.to_node(), None).save_to_png(sys.argv[1])
    win.close()
    return False


def loudness(start, end=None):
    """In dB, for a stretch of what was played (seconds; negative counts from the end)."""
    with open(heard, "rb") as f:
        data = f.read()
    a = array.array("h", data[:len(data) // 4 * 4])
    a = a[int(start * b.RATE) * 2:int(end * b.RATE) * 2 if end else None]
    return 20 * math.log10(max(1e-9, math.sqrt(sum(v * v for v in a) / len(a)) / 32767))


def near(got, want, what):
    assert abs(got - want) < 1.5, f"{what}: {got:.1f} dB, wanted {want:.1f}"


FULL = 20 * math.log10(0.202)   # the noise itself, at 0 dB


def settled(win):
    """Wait for the fade to end, however busy the computer is, and then a second."""
    yield 60
    while win.player.glide:
        yield 60
    yield 1000


def script():
    win = window()
    assert win.db() == b.USUAL and not win.playing
    win.button.emit("clicked")
    yield from settled(win)
    assert win.playing and not win.making
    near(loudness(-0.8), FULL + b.USUAL, "usual volume")
    win.scale.set_value(-10)
    yield from settled(win)
    near(loudness(-0.6), FULL - 10, "louder")
    win.button.emit("clicked")
    while win.player.running:
        yield 60
    size = os.path.getsize(heard)
    assert not win.playing and win.player.pipe.get_state(0)[1].value_nick == "null"
    yield 400
    assert os.path.getsize(heard) == size, "still playing after stop"
    win.button.emit("clicked")   # play, stop and play quickly: must end up playing
    win.button.emit("clicked")
    win.button.emit("clicked")
    yield from settled(win)
    assert win.playing
    near(loudness(-0.6), FULL - 10, "after quick clicks")
    win.button.emit("clicked")
    yield 200
    win.button.emit("clicked")   # again while it is fading out
    yield from settled(win)
    near(loudness(-0.5), FULL - 10, "play during the fade")
    win.button.emit("clicked")
    while win.player.glide or not win.player.tail:
        yield 20
    win.button.emit("clicked")   # after the fade, before it is turned off
    yield from settled(win)
    near(loudness(-0.5), FULL - 10, "play during the tail")
    win.close()
    assert not win.get_visible() and win.player.running, "closing fades out first"
    assert b.load_volume() == -10, "the volume is remembered"
    yield b.FADE_MS + b.TAIL_MS
    with open(heard, "rb") as f:
        assert b.peak(f.read()[-400:]) <= 2, "the end is silent"
    print("all good", flush=True)


def run(steps):
    try:
        wait = next(steps)
    except StopIteration:
        return False
    GLib.timeout_add(wait, run, steps)
    return False


def begin():
    if testing:
        run(script())
    else:
        if "--stopped" not in sys.argv:
            window().toggle()
        GLib.timeout_add(900, picture)
    return False


GLib.timeout_add(600, begin)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
b.run_gui()
