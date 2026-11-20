"""Owned desktop bridge; no hardware or GUI action on import.

The existing controller retains input, timing, RF, and panel policy. This module
only presents its existing Pillow images through standard layer-shell and calls
standard output power/rotation clients inside the owned Wayland session.
"""
import json
import os
from pathlib import Path
import stat
import subprocess

OWNER = Path('/run/tablet-lcd/owner.json')


def session():
    if not os.path.lexists(OWNER):
        return None
    for path in (OWNER, *OWNER.parents):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError('Untrusted desktop ownership path')
    record = json.loads(OWNER.read_text())
    if record['boot_id'] != Path('/proc/sys/kernel/random/boot_id').read_text().strip():
        raise RuntimeError('Stale desktop ownership boot')
    if record['phase'] not in ('starting', 'desktop', 'returning', 'failed'):
        raise RuntimeError('Invalid desktop ownership phase')
    pid = record['pid']
    if type(pid) is not int or pid <= 1:
        raise RuntimeError('Invalid desktop owner PID')
    process = Path('/proc') / str(pid)
    if process.stat().st_uid != 0 or process.joinpath('stat').read_text().rsplit(') ', 1)[1].split()[19] != record['start_ticks']:
        raise RuntimeError('Desktop owner identity changed')
    if record['phase'] == 'desktop':
        if record['runtime'] != '/run/tablet-lcd/wayland' or record['socket'] != 'wayland-0':
            raise RuntimeError('Foreign desktop socket')
        if not isinstance(record['output'], str) or not record['output'] or '/' in record['output'] or '\x00' in record['output']:
            raise RuntimeError('Invalid owned output')
    return record


def ready():
    record = session()
    return record is not None and record['phase'] == 'desktop'


def environment(record):
    env = dict(os.environ, XDG_RUNTIME_DIR=record['runtime'], WAYLAND_DISPLAY=record['socket'], GDK_BACKEND='wayland')
    env.pop('DISPLAY', None)
    return env


def output(command, argument, record=None):
    if command not in ('wlr-randr', 'wlopm'):
        raise ValueError('Unsupported desktop output client')
    record = record or session()
    if record is None or record['phase'] != 'desktop':
        raise RuntimeError('Desktop output is not owned and ready')
    tool = Path(__file__).parent / 'bin' / command
    argv = [str(tool), '--output', record['output'], '--transform', argument] if command == 'wlr-randr' else [str(tool), '--on' if argument else '--off', record['output']]
    subprocess.run(argv, env=environment(record), check=True, capture_output=True, timeout=3)


def rotation(value=None):
    record = session()
    if record is None or record['phase'] != 'desktop':
        raise RuntimeError('Desktop rotation is not available')
    path = OWNER.with_name('rotation')
    if value is not None:
        if type(value) is not int or value not in range(4):
            raise ValueError('Invalid rotation')
        output('wlr-randr', ('normal', '90', '180', '270')[value], record)
        temporary = path.with_suffix('.new')
        temporary.write_text(str(value))
        temporary.replace(path)
    current = int(path.read_text())
    if current not in range(4):
        raise RuntimeError('Invalid current rotation')
    return current


class Presenter:
    def __init__(self):
        record = session()
        if record is None or record['phase'] != 'desktop':
            raise RuntimeError('No owned desktop for layer-shell presentation')
        os.environ.update(environment(record))
        import gi
        gi.require_foreign('cairo')
        gi.require_version('Gtk', '3.0')
        gi.require_version('Gdk', '3.0')
        gi.require_version('GtkLayerShell', '0.1')
        from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, GtkLayerShell
        import cairo
        self.Gtk, self.GLib, self.GdkPixbuf = Gtk, GLib, GdkPixbuf
        if not Gtk.init_check()[0] or not GtkLayerShell.is_supported():
            raise RuntimeError('Required GTK layer-shell protocol is unavailable')
        display = Gdk.Display.get_default()
        if display.get_n_monitors() != 1:
            raise RuntimeError('Expected the single owned display output')
        self.window = Gtk.Window()
        self.window.set_app_paintable(True)
        self.window.set_visual(self.window.get_screen().get_rgba_visual())
        style = Gtk.CssProvider()
        style.load_from_data(b'window { background-color: transparent; background-image: none; }')
        self.window.get_style_context().add_provider(style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_namespace(self.window, 'tablet-controls')
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_exclusive_zone(self.window, -1)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(self.window, edge, True)
        self.image = Gtk.Image()
        self.window.add(self.image)
        self.window.connect('realize', lambda window: window.get_window().input_shape_combine_region(cairo.Region(), 0, 0))
        self.window.show_all()
        self.closed = False

    def present(self, image):
        if not ready():
            raise RuntimeError('Desktop presentation ownership ended')
        rgba = image.convert('RGBA')
        pixels = self.GLib.Bytes.new(rgba.tobytes())
        pixbuf = self.GdkPixbuf.Pixbuf.new_from_bytes(pixels, self.GdkPixbuf.Colorspace.RGB, True, 8, rgba.width, rgba.height, rgba.width * 4)
        self.image.set_from_pixbuf(pixbuf)
        while self.Gtk.events_pending():
            self.Gtk.main_iteration_do(False)

    def close(self):
        if not self.closed:
            self.closed = True
            self.window.destroy()
            while self.Gtk.events_pending():
                self.Gtk.main_iteration_do(False)
