#!/usr/bin/env python3
"""Trixie: frei platzierbarer CANtrix-Statushelfer."""
import os
import sys
import ctypes
import random
import math
import time

try:
    import tkinter as tk
except ImportError:
    tk = None

from CAN_Common import resource_dir
from CAN_Language import tr


class _CGPoint(ctypes.Structure):
    _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double)]


class _CGSize(ctypes.Structure):
    _fields_ = [('width', ctypes.c_double), ('height', ctypes.c_double)]


class _CGRect(ctypes.Structure):
    _fields_ = [('origin', _CGPoint), ('size', _CGSize)]


_mac_draw_class = None
_mac_draw_callback = None
_mac_glint_class = None
_mac_glint_callback = None
_mac_bubble_callbacks = []  # keep the ctypes callbacks of the bubble class alive
_mac_click_target = None  # overlay whose bubble was created last: gets the clicks
BUBBLE_HIT = (12, 204, 328, 286)  # bubble shape in content coordinates (left, bottom, right, top)


class _MacTrixieOverlay(object):
    """Native transparent NSPanel on macOS; Tk Aqua paints transparent canvases black."""
    def __init__(self, parent, image_path):
        global _mac_click_target
        self.parent = parent
        self.visible = False
        self._bob = False
        self.clicked = False  # set by the native click on the bubble, read by _animate (never call Tk there)
        self.on_click = None
        _mac_click_target = self
        self.objc = ctypes.CDLL('/usr/lib/libobjc.A.dylib')
        ctypes.CDLL('/System/Library/Frameworks/AppKit.framework/AppKit')
        self.objc.objc_getClass.restype = ctypes.c_void_p
        self.objc.objc_getClass.argtypes = [ctypes.c_char_p]
        self.objc.sel_registerName.restype = ctypes.c_void_p
        self.objc.sel_registerName.argtypes = [ctypes.c_char_p]
        self.panel = self.send(self.send(self.cls('NSPanel'), 'alloc'), 'initWithContentRect:styleMask:backing:defer:',
                               (_CGRect, _CGRect(_CGPoint(0, 0), _CGSize(340, 310))),
                               (ctypes.c_ulong, 0), (ctypes.c_ulong, 2), (ctypes.c_bool, False))
        self.send(self.panel, 'setOpaque:', (ctypes.c_bool, False), restype=None)
        self.send(self.panel, 'setBackgroundColor:', self.send(self.cls('NSColor'), 'clearColor'), restype=None)
        self.send(self.panel, 'setHasShadow:', (ctypes.c_bool, False), restype=None)
        self.send(self.panel, 'setLevel:', (ctypes.c_long, 3), restype=None)  # floating window level
        self.send(self.panel, 'setMovableByWindowBackground:', (ctypes.c_bool, True), restype=None)
        self.send(self.panel, 'setHidesOnDeactivate:', (ctypes.c_bool, False), restype=None)
        self.send(self.panel, 'setReleasedWhenClosed:', (ctypes.c_bool, False), restype=None)

        self.content = self.send(self.send(self.cls('NSView'), 'alloc'), 'initWithFrame:',
                                 (_CGRect, _CGRect(_CGPoint(0, 0), _CGSize(340, 310))))
        self.send(self.panel, 'setContentView:', self.content, restype=None)
        self.bubble = self.send(self.send(self._draw_view_class(), 'alloc'), 'initWithFrame:',
                                (_CGRect, _CGRect(_CGPoint(0, 180), _CGSize(340, 120))))
        self.send(self.content, 'addSubview:', self.bubble, restype=None)
        self.text = self.send(self.send(self.cls('NSTextField'), 'alloc'), 'initWithFrame:',
                              (_CGRect, _CGRect(_CGPoint(26, 38), _CGSize(288, 62))))
        for selector in ('setBezeled:', 'setDrawsBackground:', 'setEditable:', 'setSelectable:'):
            self.send(self.text, selector, (ctypes.c_bool, False), restype=None)
        self.send(self.text, 'setAlignment:', (ctypes.c_long, 0), restype=None)
        self.send(self.text, 'setTextColor:', self.send(self.cls('NSColor'), 'colorWithCalibratedRed:green:blue:alpha:',
                    (ctypes.c_double, 38 / 255.0), (ctypes.c_double, 50 / 255.0),
                    (ctypes.c_double, 56 / 255.0), (ctypes.c_double, 1.0)), restype=None)
        cell = self.send(self.text, 'cell')
        self.send(cell, 'setWraps:', (ctypes.c_bool, True), restype=None)
        self.send(cell, 'setUsesSingleLineMode:', (ctypes.c_bool, False), restype=None)
        font = self.send(self.cls('NSFont'), 'boldSystemFontOfSize:', (ctypes.c_double, 17.0))
        self.send(self.text, 'setFont:', font, restype=None)
        self.send(self.bubble, 'addSubview:', self.text, restype=None)

        image = self.send(self.send(self.cls('NSImage'), 'alloc'), 'initWithContentsOfFile:', self.string(image_path))
        if not image:
            raise OSError('Trixie.png konnte nicht geladen werden: ' + image_path)
        self.image_view = self.send(self.send(self.cls('NSImageView'), 'alloc'), 'initWithFrame:',
                                    (_CGRect, _CGRect(_CGPoint(77, 2), _CGSize(186, 167))))
        self.send(self.image_view, 'setImage:', image, restype=None)
        self.send(self.image_view, 'setImageScaling:', (ctypes.c_long, 3), restype=None)
        self.send(self.content, 'addSubview:', self.image_view, restype=None)
        self.glint = self.send(self.send(self._glint_view_class(), 'alloc'), 'initWithFrame:',
                               (_CGRect, _CGRect(_CGPoint(157, 68), _CGSize(4, 4))))
        self.send(self.content, 'addSubview:', self.glint, restype=None)
        self.send(image, 'release', restype=None)
        self.send(self.panel, 'orderOut:', None, restype=None)
        self._animation_id = None

    def cls(self, name):
        return self.objc.objc_getClass(name.encode('ascii'))

    def sel(self, name):
        return self.objc.sel_registerName(name.encode('ascii'))

    def send(self, receiver, selector, *args, **options):
        pairs = [arg if isinstance(arg, tuple) else (ctypes.c_void_p, arg) for arg in args]
        prototype = ctypes.CFUNCTYPE(options.get('restype', ctypes.c_void_p), ctypes.c_void_p, ctypes.c_void_p,
                                     *[kind for kind, _ in pairs])
        function = ctypes.cast(self.objc.objc_msgSend, prototype)
        return function(receiver, self.sel(selector), *[value for _, value in pairs])

    def string(self, value):
        return self.send(self.cls('NSString'), 'stringWithUTF8String:',
                         (ctypes.c_char_p, value.encode('utf-8')))

    def _draw_view_class(self):
        global _mac_draw_class, _mac_draw_callback
        if _mac_draw_class is None:
            def draw_rect(view, selector, rect):
                try:
                    cream = self.send(self.cls('NSColor'), 'colorWithCalibratedRed:green:blue:alpha:',
                                      (ctypes.c_double, 1.0), (ctypes.c_double, 0.98),
                                      (ctypes.c_double, 0.94), (ctypes.c_double, 1.0))
                    gold = self.send(self.cls('NSColor'), 'colorWithCalibratedRed:green:blue:alpha:',
                                     (ctypes.c_double, 0.83), (ctypes.c_double, 0.61),
                                     (ctypes.c_double, 0.33), (ctypes.c_double, 1.0))
                    path = self.send(self.cls('NSBezierPath'), 'bezierPathWithRoundedRect:xRadius:yRadius:',
                                     (_CGRect, _CGRect(_CGPoint(12, 24), _CGSize(316, 82))),
                                     (ctypes.c_double, 18.0), (ctypes.c_double, 18.0))
                    self.send(cream, 'setFill', restype=None)
                    self.send(path, 'fill', restype=None)
                    tail = self.send(self.cls('NSBezierPath'), 'bezierPath')
                    self.send(tail, 'moveToPoint:', (_CGPoint, _CGPoint(140, 24)), restype=None)
                    self.send(tail, 'lineToPoint:', (_CGPoint, _CGPoint(170, 0)), restype=None)
                    self.send(tail, 'lineToPoint:', (_CGPoint, _CGPoint(200, 24)), restype=None)
                    self.send(tail, 'closePath', restype=None)
                    self.send(cream, 'setFill', restype=None)
                    self.send(tail, 'fill', restype=None)
                    self.send(gold, 'setStroke', restype=None)
                    self.send(path, 'setLineWidth:', (ctypes.c_double, 3.0), restype=None)
                    self.send(tail, 'setLineWidth:', (ctypes.c_double, 3.0), restype=None)
                    self.send(path, 'stroke', restype=None)
                    self.send(tail, 'stroke', restype=None)
                except Exception:
                    pass

            _mac_draw_callback = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, _CGRect)(draw_rect)
            self.objc.objc_allocateClassPair.restype = ctypes.c_void_p
            self.objc.objc_allocateClassPair.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
            self.objc.class_addMethod.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
            self.objc.objc_registerClassPair.argtypes = [ctypes.c_void_p]
            new_class = self.objc.objc_allocateClassPair(self.cls('NSView'), b'CANtrixTrixieBubbleView', 0)
            self.objc.class_addMethod(new_class, self.sel('drawRect:'),
                                      ctypes.cast(_mac_draw_callback, ctypes.c_void_p),
                                      b'v@:{CGRect={CGPoint=dd}{CGSize=dd}}')
            self._add_click_methods(new_class)
            self.objc.objc_registerClassPair(new_class)
            _mac_draw_class = new_class
        return _mac_draw_class

    def _add_click_methods(self, new_class):
        """The bubble takes clicks itself (also over its text, and without activating CANtrix first) and does
        not move the window; Trixie herself stays draggable."""
        def mouse_down(view, selector, event):
            if _mac_click_target is not None:
                _mac_click_target.clicked = True

        def hit_test(view, selector, point):
            left, bottom, right, top = BUBBLE_HIT
            return view if left <= point.x <= right and bottom <= point.y <= top else None

        def answer_no(view, selector):
            return False

        def answer_yes(view, selector, event):
            return True

        methods = (
            ('mouseDown:', ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(mouse_down),
             b'v@:@'),
            ('hitTest:', ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, _CGPoint)(hit_test),
             b'@@:{CGPoint=dd}'),
            ('mouseDownCanMoveWindow', ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(answer_no),
             b'c@:'),
            ('acceptsFirstMouse:', ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
                                                    ctypes.c_void_p)(answer_yes), b'c@:@'),
        )
        for name, callback, types in methods:
            _mac_bubble_callbacks.append(callback)
            self.objc.class_addMethod(new_class, self.sel(name), ctypes.cast(callback, ctypes.c_void_p), types)

    def _glint_view_class(self):
        global _mac_glint_class, _mac_glint_callback
        if _mac_glint_class is None:
            def draw_glint(view, selector, rect):
                try:
                    white = self.send(self.cls('NSColor'), 'colorWithCalibratedRed:green:blue:alpha:',
                                      (ctypes.c_double, 1.0), (ctypes.c_double, 1.0),
                                      (ctypes.c_double, 0.96), (ctypes.c_double, 1.0))
                    dot = self.send(self.cls('NSBezierPath'), 'bezierPathWithOvalInRect:',
                                    (_CGRect, _CGRect(_CGPoint(0, 0), _CGSize(4, 4))))
                    self.send(white, 'setFill', restype=None)
                    self.send(dot, 'fill', restype=None)
                except Exception:
                    pass

            _mac_glint_callback = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, _CGRect)(draw_glint)
            new_class = self.objc.objc_allocateClassPair(self.cls('NSView'), b'CANtrixTrixieGlintView', 0)
            self.objc.class_addMethod(new_class, self.sel('drawRect:'),
                                      ctypes.cast(_mac_glint_callback, ctypes.c_void_p),
                                      b'v@:{CGRect={CGPoint=dd}{CGSize=dd}}')
            self.objc.objc_registerClassPair(new_class)
            _mac_glint_class = new_class
        return _mac_glint_class

    def set_text(self, text):
        self.send(self.text, 'setStringValue:', self.string(text), restype=None)
        self.send(self.bubble, 'setNeedsDisplay:', (ctypes.c_bool, True), restype=None)

    def _set_origin(self, x, y):
        self.send(self.panel, 'setFrameOrigin:', (_CGPoint, _CGPoint(x, y)), restype=None)

    def show(self):
        self.visible = True
        screen_w = self.parent.winfo_screenwidth()
        x = max(0, screen_w - 340 - 24)
        self._panel_x = x
        self._set_origin(x, 24)
        self.send(self.panel, 'orderFrontRegardless', restype=None)
        self._animate()

    def _animate(self):
        if not self.visible:
            return
        if self.clicked:
            self.clicked = False
            if self.on_click is not None:
                self.parent.after_idle(self.on_click)
        phase = time.monotonic() * 2.2
        y = 3.5 + math.sin(phase) * 2.0
        self.send(self.image_view, 'setFrameOrigin:', (_CGPoint, _CGPoint(77, y)), restype=None)
        try:
            mouse_x = self.parent.winfo_pointerx()
            mouse_y = self.parent.winfo_pointery()
            screen_h = self.parent.winfo_screenheight()
            center_x = self._panel_x + 170
            center_y = 24 + 85
            dx = mouse_x - center_x
            dy = (screen_h - mouse_y) - center_y
            tilt = max(-9.0, min(9.0, dx * 0.045 + dy * 0.012))
            self.send(self.image_view, 'setFrameRotation:', (ctypes.c_double, tilt), restype=None)
            look_x = max(-2.0, min(2.0, dx / 85.0))
            look_y = max(-1.5, min(1.5, dy / 100.0))
            self.send(self.glint, 'setFrameOrigin:',
                      (_CGPoint, _CGPoint(157 + look_x, 68 + look_y)), restype=None)
        except tk.TclError:
            pass
        self._animation_id = self.parent.after(55, self._animate)

    def hide(self):
        self.visible = False
        if self._animation_id:
            try:
                self.parent.after_cancel(self._animation_id)
            except Exception:
                pass
            self._animation_id = None
        self.send(self.panel, 'orderOut:', None, restype=None)


if tk is not None:

    class Trixie(object):
        """Eigenständiges, animiertes Overlay mit Status-Sprechblase."""
        def __init__(self, parent, status_var, on_click=None):
            """on_click(): a click on the speech bubble (Trixie fragen)."""
            self.parent, self.status_var, self.on_click = parent, status_var, on_click
            self._native = None
            if sys.platform == 'darwin':
                image_path = os.path.join(resource_dir(), 'Bilder', 'Trixie.png')
                self._native = _MacTrixieOverlay(parent, image_path)
                self._native.on_click = self._clicked
                self._native.set_text(tr('Hallo! Ich bin Trixie, deine CAN-Koboldin.'))
                status_var.trace_add('write', self._status_changed)
                return
            self.window = tk.Toplevel(parent)
            self.window.withdraw()
            self.window.overrideredirect(True)
            self.window.attributes('-topmost', True)
            self._transparent = '#ff00ff'
            self._background = self._transparent
            self.window.configure(background=self._transparent)
            try:
                self.window.attributes('-transparentcolor', self._transparent)
            except tk.TclError:
                self._background = '#10192d'
                self.window.configure(background=self._background)

            self.window.title('Trixie')
            self.canvas = tk.Canvas(self.window, width=320, height=108, background=self._background,
                                    highlightthickness=0, cursor='fleur')
            self.canvas.pack(padx=2, pady=2)
            self.bubble_text = tr('Hallo! Ich bin Trixie, deine CAN-Koboldin.')
            self._draw_bubble()
            image_path = os.path.join(resource_dir(), 'Bilder', 'Trixie.png')
            self.trixie_image = tk.PhotoImage(master=self.window, file=image_path).subsample(7, 7)
            self.figure_canvas = tk.Canvas(self.window, width=320, height=180, background=self._background,
                                           highlightthickness=0, cursor='fleur')
            self.figure_canvas.pack(padx=2, pady=(0, 2))
            self._image = self.figure_canvas.create_image(160, 90, image=self.trixie_image, tags=('trixie',))
            self._look_dot = self.figure_canvas.create_oval(145, 71, 149, 75, fill='#fffaf0', outline='',
                                                            tags=('look',))
            self.window.bind('<ButtonPress-1>', self._drag_start)
            self.window.bind('<B1-Motion>', self._drag_move)
            self.figure_canvas.bind('<Double-Button-1>', lambda event: self.hide())
            self.canvas.bind('<ButtonRelease-1>', self._bubble_release)
            self.canvas.configure(cursor='hand2')
            self._drag = None
            self._press = None
            self._bob = False
            self._animation_id = None
            self.window.geometry('+80+100')
            status_var.trace_add('write', self._status_changed)
            self._animate()

        def _draw_bubble(self):
            c = self.canvas
            fill, edge = '#fffaf0', '#d49b53'
            c.create_polygon(22, 8, 278, 8, 286, 10, 290, 18, 290, 66, 286, 74,
                             278, 78, 22, 78, 14, 74, 10, 66, 10, 20, 14, 12,
                             fill=fill, outline=edge, width=2, smooth=True, splinesteps=12, tags=('bubble',))
            c.create_polygon(141, 75, 158, 96, 176, 75, fill=fill, outline=edge, width=2,
                             joinstyle=tk.ROUND, tags=('bubble',))
            self._bubble_label = c.create_text(34, 43, anchor=tk.W, text=self.bubble_text, width=245, justify=tk.LEFT,
                                               fill='#263238', font=('Helvetica', 11, 'bold'), tags=('bubble',))

        def _animate(self):
            if not self.window.winfo_exists():
                return
            self._bob = not self._bob
            try:
                pointer_x = self.window.winfo_pointerx() - self.window.winfo_rootx()
                pointer_y = self.window.winfo_pointery() - self.window.winfo_rooty() - 112
                look_x = max(-2, min(2, (pointer_x - 160) / 80.0))
                look_y = max(-1, min(1, (73 - pointer_y) / 90.0))
            except tk.TclError:
                look_x = look_y = 0
            bob = math.sin(time.monotonic() * 2.2) * 2
            self.figure_canvas.coords(self._image, 160 + look_x * 0.8, 90 + bob)
            self.figure_canvas.coords(self._look_dot, 145 + look_x, 71 + look_y,
                                      149 + look_x, 75 + look_y)
            self.figure_canvas.tag_raise('trixie')
            self.figure_canvas.tag_raise('look')
            if self.window.wm_state() != 'withdrawn':
                self.window.attributes('-topmost', True)
            self._animation_id = self.window.after(650, self._animate)

        def _status_changed(self, *_):
            try:
                self.say(self.status_var.get())
            except tk.TclError:
                pass

        def say(self, text):
            if self._native is not None:
                self._native.set_text(text or tr('Alles ruhig in der CAN-Galaxis!'))
                return
            if not self.window.winfo_exists():
                return
            self.bubble_text = text or tr('Alles ruhig in der CAN-Galaxis!')
            self.canvas.itemconfigure(self._bubble_label, text=self.bubble_text)
            if self.window.wm_state() != 'withdrawn':
                self.window.attributes('-topmost', True)
                self.window.lift()

        def comment(self, event, *args):
            phrases = {
                'window': ('%s geöffnet. Ich halte hier die Stellung!', '%s ist da. Jetzt wird gearbeitet!'),
                'signal_added': ('Signal „%s“ hinzugefügt. Das klingt nach einem guten Fang!',
                                 'Signal „%s“ ist an Bord. Willkommen im CAN-Team!'),
                'message_added': ('Botschaft „%s“ hinzugefügt. Der CAN-Bus hat Post!',
                                  'Neue Botschaft „%s“! Ich sortiere schon mal die Bits.'),
                'database_loaded': ('Datenbasis geladen. Ich habe jedes Bit gezählt. Fast jedes.',),
                'trace_loaded': ('Trace geladen. Zeitreise-Modus: bereit!',),
                'panel_loaded': ('Panel geladen. Jetzt sieht die CAN-Welt schick aus!',),
                'config_saved': ('Konfiguration gespeichert. Meine Arbeit hier ist für heute fast getan!',),
                'config_new': ('Frische Konfiguration! Ein unbeschriebenes Bit-Abenteuer.',),
                'plugin_started': ('Plugin „%s“ läuft. Ich drücke die Daumen aus sicherer Entfernung.',),
                'record_started': ('Aufzeichnung läuft. Ich lausche den Bits!',),
                'record_stopped': ('Aufzeichnung gestoppt. Die Bits dürfen kurz verschnaufen.',),
                'play_started': ('Trace läuft. Ich reise mit Lichtgeschwindigkeit durch die Bits!',),
                'play_stopped': ('Zeitreise pausiert. Mir war sowieso schon schwindelig.',),
                'online': ('Live-Modus gestartet. Ohren auf: Die Bits funken!',),
                'offline': ('Trace-Modus aktiviert. Zeit für eine kleine Bit-Pause.',),
            }
            choices = phrases.get(event)
            if choices:
                self.say(tr(random.choice(choices)) % args if args else tr(random.choice(choices)))

        def show(self):
            if self._native is not None:
                self._native.show()
                return
            self.window.update_idletasks()
            width = self.window.winfo_reqwidth()
            height = self.window.winfo_reqheight()
            x = max(0, self.window.winfo_screenwidth() - width - 24)
            y = max(0, self.window.winfo_screenheight() - height - 48)
            self.window.geometry('+%d+%d' % (x, y))
            self.window.deiconify()
            self.window.attributes('-topmost', True)
            self.window.lift()

        def hide(self):
            if self._native is not None:
                self._native.hide()
                return
            self.window.withdraw()

        def _clicked(self):
            if self.on_click is not None:
                self.on_click()

        def _bubble_release(self, event):
            """A click on the bubble (not a drag) asks Trixie."""
            press, self._press = self._press, None
            if press and abs(event.x_root - press[0]) <= 4 and abs(event.y_root - press[1]) <= 4:
                self._clicked()

        def _drag_start(self, event):
            self._press = (event.x_root, event.y_root)
            self._drag = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

        def _drag_move(self, event):
            if self._drag:
                self.window.geometry('+%d+%d' % (event.x_root - self._drag[0], event.y_root - self._drag[1]))
