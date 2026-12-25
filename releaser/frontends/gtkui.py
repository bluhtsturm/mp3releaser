"""GTK4-Oberfläche.

Reine Darstellung. Jede Entscheidung - was geladen ist, welcher Knopf
benutzbar ist, was ein Klick bewirkt - steht in :mod:`releaser.uistate` und
ist dort ohne Grafikumgebung geprüft. Hier stehen nur Widgets und die
Übersetzung zwischen ihnen und dem Zustand.

Das Modul lässt sich auch ohne GTK importieren: ``is_available()`` sagt, ob
die Bibliothek da ist, und ``main()`` gibt einen verständlichen Hinweis
statt eines Traceback. Sonst könnte man das Paket auf einem Server ohne
Grafikstack nicht einmal einlesen.

Aufbau des Fensters::

    +----------------------------------------------------------+
    | Kopfleiste: Öffnen  Vorlage  |  Tags  Umbenennen  Erzeugen|
    +--------------------+-------------------------------------+
    | Auswahl            | Felder, nach Verwendung gruppiert    |
    | (Baum links)       | mit Breite, Zeichenzähler, Herkunft  |
    +--------------------+-------------------------------------+
    | Statuszeile        | Meldungen (aufklappbar)              |
    +----------------------------------------------------------+
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from ..browse import Entry, Kind, LocalSource, display_path
from ..fields import FieldView, field_text, nfo_form
from ..naming import NamingProfile, Scope, format_plan as format_rename_plan
from ..text import CHARCASE_LABELS, CharCase, printable
from ..tagwriter import format_plan as format_tag_plan
from ..uistate import Action, AppState, Level

APP_ID = "de.uniprojekt.mp3releaser"

#: Symbol je Eintragsart in der Auswahl.
KIND_ICONS = {
    Kind.RELEASE: "folder-music-symbolic",
    Kind.DIRECTORY: "folder-symbolic",
    Kind.AUDIO: "audio-x-generic-symbolic",
    Kind.COMPANION: "text-x-generic-symbolic",
    Kind.COVER: "image-x-generic-symbolic",
    Kind.CUE: "text-x-generic-symbolic",
    Kind.OTHER: "text-x-generic-symbolic",
}

LEVEL_PREFIX = {Level.INFO: "", Level.WARNING: "! ", Level.ERROR: "x "}

#: Reihenfolge der Schreibweisen in den Auswahlfeldern.
CASE_NAMES = ["unchanged", "lower", "upper", "capitalize"]




def _probe() -> tuple[bool, str]:
    try:
        import gi
    except ImportError as exc:
        return False, f"PyGObject fehlt ({exc})"
    try:
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        assert Gtk is not None          # nur die Verfuegbarkeit pruefen
    except Exception as exc:
        # Laesst sich die Bibliothek nicht laden, scheitern die Overrides von
        # PyGObject mit einem nackten AssertionError. Die Kommandozeile, die
        # dieses Modul ebenfalls laedt, soll davon unberuehrt bleiben.
        return False, f"GTK 4 nicht verfügbar ({str(exc) or type(exc).__name__})"
    return True, ""


GTK_AVAILABLE, GTK_ERROR = _probe()


def is_available() -> bool:
    return GTK_AVAILABLE


def requirements_hint() -> str:
    return (
        f"Die grafische Oberfläche steht nicht zur Verfügung: {GTK_ERROR}\n"
        "Benötigt werden GTK 4 und PyGObject, etwa unter Debian/Ubuntu:\n"
        "    apt install python3-gi gir1.2-gtk-4.0\n"
        "Die Kommandozeile funktioniert ohne beides:\n"
        "    python3 -m releaser wizard <verzeichnis> <vorlage.skl>"
    )


if GTK_AVAILABLE:  # pragma: no cover - braucht eine Grafikumgebung
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Graphene", "1.0")
    from gi.repository import GLib, Graphene, Gtk, Pango

    from ..nfoview import cell_rects

    class NfoView(Gtk.Widget):
        """Die .nfo im festen Raster, wie ein NFO-Betrachter sie zeigt.

        Vorher stand sie in einem Textfeld. Fehlten der Schrift die Block-
        zeichen (``█ ▄ ▀ ░ ▒ ▓``), nahm GTK sie aus einer Ersatzschrift mit
        anderer Breite - die Grafik verrutschte Zeile fuer Zeile und sah
        eingerueckt aus. Und zwischen den Zeilen blieb eine Fuge. Hier hat
        jedes Zeichen seine Zelle: Block- und Rahmenzeichen sind Flaechen
        aus :mod:`releaser.nfoview`, die ihre Zelle bis zum Rand fuellen;
        alles andere kommt aus der Schrift, jedes Zeichen einzeln an seinem
        Platz. Gezeichnet wird ueber Gtk.Snapshot - ohne pycairo, das im
        AppImage nicht dabei ist.
        """

        __gtype_name__ = "ReleaserNfoView"

        FONT = "Monospace 10"
        #: Rand um die Grafik
        PAD = 10

        def __init__(self):
            super().__init__()
            self.add_css_class("view")
            self.text = ""
            self.lines: list[str] = []
            self._font = Pango.FontDescription.from_string(self.FONT)
            self._cell: Optional[tuple[int, int, int]] = None
            self._layouts: dict[str, tuple] = {}

        def set_text(self, text: str) -> None:
            if text == self.text:
                return
            self.text = text
            self.lines = text.split("\n")
            self.queue_resize()
            self.queue_draw()

        def cell(self) -> tuple[int, int, int]:
            """Breite, Hoehe und Grundlinie einer Zelle in Pixeln."""
            if self._cell is None:
                layout = self.create_pango_layout("M" * 100)
                layout.set_font_description(self._font)
                _ink, logical = layout.get_pixel_extents()
                self._cell = (max(1, round(logical.width / 100)),
                              max(1, logical.height),
                              layout.get_baseline() // Pango.SCALE)
            return self._cell

        def _glyph(self, char: str) -> tuple:
            """Layout, Breite und Grundlinie eines Zeichens - je Zeichen
            einmal gebaut. Breite und Grundlinie sind die der Schrift, aus
            der es tatsaechlich kommt, auch wenn das eine Ersatzschrift ist."""
            if char not in self._layouts:
                layout = self.create_pango_layout(char)
                layout.set_font_description(self._font)
                _ink, logical = layout.get_pixel_extents()
                self._layouts[char] = (layout, logical.width,
                                       layout.get_baseline() // Pango.SCALE)
            return self._layouts[char]

        def do_measure(self, orientation, _for_size):
            width, height, _base = self.cell()
            if orientation == Gtk.Orientation.HORIZONTAL:
                columns = max((len(line) for line in self.lines), default=0)
                size = columns * width + 2 * self.PAD
            else:
                size = len(self.lines) * height + 2 * self.PAD
            return size, size, -1, -1

        def do_snapshot(self, snapshot) -> None:
            width, height, baseline = self.cell()
            color = self.get_color()
            for row, line in enumerate(self.lines):
                top = self.PAD + row * height
                for column, char in enumerate(line):
                    if char == " ":
                        continue
                    left = self.PAD + column * width
                    rects = cell_rects(char, width, height)
                    if rects is not None:
                        for x, y, w, h, alpha in rects:
                            shade = color.copy()
                            shade.alpha = color.alpha * alpha
                            snapshot.append_color(
                                shade, Graphene.Rect().init(left + x, top + y,
                                                            w, h))
                        continue
                    layout, glyph_width, glyph_base = self._glyph(char)
                    snapshot.save()
                    if glyph_width > width:
                        # Breiter als die Zelle (Ersatzschrift): in die
                        # Zelle stauchen statt die Nachbarn zu verdecken
                        snapshot.translate(Graphene.Point().init(
                            left, top + baseline - glyph_base))
                        snapshot.scale(width / glyph_width, 1.0)
                    else:
                        snapshot.translate(Graphene.Point().init(
                            left + (width - glyph_width) / 2,
                            top + baseline - glyph_base))
                    snapshot.append_layout(layout, color)
                    snapshot.restore()

    def guarded(method):
        """Fängt Ausnahmen aus Ereignisbehandlern ab.

        Ohne das verschluckt GTK den Fehler: das Fenster bleibt stehen, ohne
        dass jemand erfährt, warum. Jetzt landet er in der Meldungsliste und
        zusätzlich auf der Standardfehlerausgabe, damit er beim Start aus
        einem Terminal sichtbar ist.
        """
        import functools
        import traceback

        @functools.wraps(method)
        def wrapper(self, *args, **kwargs):
            try:
                return method(self, *args, **kwargs)
            except Exception as error:              # noqa: BLE001
                traceback.print_exc()
                self.state.say(f"{type(error).__name__}: {error}", Level.ERROR)
                try:
                    self.refresh()
                except Exception:                   # noqa: BLE001
                    traceback.print_exc()
                return None

        return wrapper


    class FieldRow:
        """Ein Feld: Beschriftung, Eingabe, Zähler, Herkunft."""

        def __init__(self, window: "ReleaserWindow", view: FieldView):
            self.window = window
            self.view = view
            #: was zuletzt aus dem Modell hier hineinkam - nur eine Abweichung
            #: davon ist eine Eingabe
            self.shown = view.value

            self.multiline = view.spec.kind == "lines"
            if self.multiline:
                # Notizen und Gruppennachrichten sind mehrzeilig - eine
                # einzeilige Eingabe mit Ersatzzeichen war unbrauchbar.
                self.textview = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                             monospace=True)
                self.textview.get_buffer().set_text(view.value)
                self.entry = Gtk.ScrolledWindow(hexpand=True,
                                                min_content_height=90)
                self.entry.set_child(self.textview)
            else:
                self.textview = None
                self.entry = Gtk.Entry(hexpand=True)
                self.entry.set_text(view.value)
            if view.width and not self.multiline:
                # Die eigentliche Leistung der Vorlage: das Eingabefeld ist so
                # breit wie der Platz im NFO.
                self.entry.set_width_chars(min(view.width, 60))
                self.entry.set_max_width_chars(min(view.width, 60))
            if view.width:
                self.entry.set_tooltip_text(
                    f"{view.width} Zeichen Platz in der Vorlage")
            if view.spec.hint and not self.multiline:
                self.entry.set_placeholder_text(view.spec.hint)

            self.counter = Gtk.Label(xalign=1.0)
            self.counter.add_css_class("dim-label")
            self.origin = Gtk.Label(label=view.origin_label, xalign=0.0)
            self.origin.add_css_class("dim-label")

            if self.multiline:
                self.textview.get_buffer().connect("changed", self._on_changed)
                focus = Gtk.EventControllerFocus()
                focus.connect("leave", lambda *_: self._commit())
                self.textview.add_controller(focus)
            else:
                self.entry.connect("changed", self._on_changed)
                self.entry.connect("activate", self._commit)
                focus = Gtk.EventControllerFocus()
                focus.connect("leave", lambda *_: self._commit())
                self.entry.add_controller(focus)

            self._update_counter()

        def text(self) -> str:
            if self.multiline:
                buffer = self.textview.get_buffer()
                return buffer.get_text(buffer.get_start_iter(),
                                       buffer.get_end_iter(), False)
            return self.entry.get_text()

        def set_text(self, value: str) -> None:
            if self.multiline:
                self.textview.get_buffer().set_text(value)
            else:
                self.entry.set_text(value)

        def show(self, value: str) -> None:
            """Übernimmt den Wert aus dem Modell - ohne den Cursor in einem
            Feld zu versetzen, das ihn schon zeigt."""
            self.shown = value
            if self.text() != value:
                self.set_text(value)
            self._update_counter()

        # -- Anzeige -------------------------------------------------------

        def _update_counter(self) -> None:
            # So lang, wie der Wert in der .nfo wird: "ü" steht dort als "ue"
            length = len(nfo_form(self.view.spec, self.text()))
            if self.view.width and not self.view.wraps:
                self.counter.set_text(f"{length}/{self.view.width}")
                too_long = length > self.view.width
                self.counter.set_tooltip_text(
                    "wird im NFO abgeschnitten" if too_long else "")
                target = self.textview if self.multiline else self.entry
                for widget in (target, self.counter):
                    if too_long:
                        widget.add_css_class("error")
                    else:
                        widget.remove_css_class("error")
            else:
                self.counter.set_text(str(length) if length else "")

        def _on_changed(self, *_args) -> None:
            self._update_counter()

        def _commit(self, *_args) -> None:
            # Wird das Formular gerade abgeraeumt, ist dieses Widget bereits
            # auf dem Weg nach draussen. Dann darf nichts mehr geschrieben
            # werden, sonst baut sich das Formular aus sich selbst heraus neu.
            if self.window._rebuilding:
                return

            self.window._skip_form = True
            try:
                self._write_back()
            finally:
                self.window._skip_form = False

        def _write_back(self) -> None:
            # Artist und Album stehen in mehreren Gruppen. Wer nur durch die
            # zweite Zeile hindurchging, schrieb deren alten Wert über die
            # Eingabe in der ersten.
            if self.text() == self.shown:
                return
            state = self.window.state
            if not state.set_field(self.view.spec.name, self.text()):
                # Abgelehnt - alten Wert zurückschreiben, damit Anzeige und
                # Modell nicht auseinanderlaufen.
                self.set_text(self.shown)
            else:
                value = field_text(state.release, self.view.spec)
                for row in self.window.rows:
                    if row.view.spec.name == self.view.spec.name:
                        row.show(value)
                # Herkunft direkt an dieser Zeile nachziehen, statt das ganze
                # Formular neu zu bauen.
                from ..provenance import Origin

                origin = self.window.state.origins.get(self.view.spec.name)
                if origin is not Origin.UNKNOWN:
                    self.origin.set_text(origin.label)
            self._update_counter()

    class ReleaserWindow(Gtk.ApplicationWindow):
        def __init__(self, application: Gtk.Application, state: AppState):
            from .. import __version__

            # Mit Fassung, wie die Kopfzeile im Web
            super().__init__(application=application,
                             title=f"mp3releaser {__version__}",
                             default_width=1100, default_height=720)
            self.state = state
            self.state.on_change = self.refresh
            self.buttons: dict[Action, Gtk.Button] = {}
            #: was zuletzt in die Liste gezeichnet wurde
            self._rendered: Optional[tuple] = None
            #: laeuft gerade ein Neuaufbau des Formulars?
            self._rebuilding = False
            #: waehrend einer Feldaenderung darf das Formular nicht neu
            #: gebaut werden - siehe _refresh_form
            self._skip_form = False
            #: Referenzen auf die Zeilen, damit sie nicht eingesammelt werden
            self.rows: list = []
            #: Eingabefelder der Dateinamen im Reiter "Namen" und was zuletzt
            #: darin stand - siehe _refresh_file_rows
            self.file_rows: list = []
            self._file_rows_key: Optional[tuple] = None
            self._file_row_data: list = []
            self._rebuilding_files = False

            self.set_titlebar(self._build_header())

            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.set_child(outer)

            paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL,
                              position=340, vexpand=True)
            paned.set_start_child(self._build_browser())
            paned.set_end_child(self._build_form())
            outer.append(paned)
            outer.append(self._build_footer())

            self.state.show_start()
            self.refresh()

        # ------------------------------------------------------ Aufbau

        def _build_header(self) -> Gtk.HeaderBar:
            header = Gtk.HeaderBar()

            open_button = Gtk.Button(label="Einlesen")
            open_button.connect("clicked", self._on_load)
            header.pack_start(open_button)
            self.buttons[Action.OPEN] = open_button

            template_button = Gtk.Button(label="Vorlage…")
            template_button.connect("clicked", self._on_choose_template)
            header.pack_start(template_button)

            save_button = Gtk.Button(icon_name="document-save-symbolic")
            save_button.set_tooltip_text(
                "Als Standard speichern: Vorlage, Gruppe, Verzeichnis, "
                "Muster und Schreibweisen")
            save_button.connect("clicked", self._on_save_defaults)
            header.pack_start(save_button)

            undo_button = Gtk.Button(icon_name="edit-undo-symbolic")
            undo_button.set_tooltip_text(
                "Letzte Umbenennung oder letzten Tag-Lauf zuruecknehmen")
            undo_button.connect("clicked", self._on_undo)
            header.pack_start(undo_button)

            check_button = Gtk.Button(label="Prüfen")
            check_button.set_tooltip_text("Das eingelesene Release pruefen")
            check_button.connect("clicked", self._on_check_release)
            header.pack_end(check_button)

            # Die Einzelschritte im Menü daneben - wer nur umbenennen oder
            # nur Tags schreiben will, findet sie dort, mit Vorschau.
            steps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                            margin_top=6, margin_bottom=6,
                            margin_start=6, margin_end=6)
            single = Gtk.MenuButton(icon_name="view-more-symbolic")
            single.set_tooltip_text("Einzelschritte: Tags, Umbenennen, "
                                    "Dateien erzeugen")
            popover = Gtk.Popover()
            popover.set_child(steps)
            single.set_popover(popover)
            for action, handler in (
                (Action.PREVIEW_TAGS, self._on_tags),
                (Action.PREVIEW_RENAME, self._on_rename),
                (Action.BUILD, self._on_build),
            ):
                button = Gtk.Button(label=action.label.replace(" vorschauen", "…"))
                button.add_css_class("flat")
                button.connect("clicked", lambda _b, h=handler: (
                    popover.popdown(), h()))
                steps.append(button)
                self.buttons[action] = button
            header.pack_end(single)

            # Ein Knopf für das fertige Release: Tags, Umbenennen und
            # Begleitdateien in einem Schritt - vorher drei Knöpfe.
            produce = Gtk.Button(label=Action.PRODUCE.label)
            produce.add_css_class("suggested-action")
            produce.set_tooltip_text(
                "Tags schreiben, umbenennen und .nfo, .sfv, .m3u erzeugen - "
                "in einem Schritt")
            produce.connect("clicked", self._on_produce)
            header.pack_end(produce)
            self.buttons[Action.PRODUCE] = produce

            return header

        def _build_browser(self) -> Gtk.Widget:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                          margin_top=6, margin_bottom=6,
                          margin_start=6, margin_end=6)

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            # Direkt zur obersten Ebene - wie im Web
            home = Gtk.Button(icon_name="go-home-symbolic")
            home.set_tooltip_text("Zurück zur obersten Ebene")
            home.connect("clicked", lambda *_: self.state.show_roots())
            top.append(home)
            up = Gtk.Button(icon_name="go-up-symbolic")
            up.set_tooltip_text("Eine Ebene nach oben")
            up.connect("clicked", lambda *_: self.state.go_up())
            top.append(up)
            self.path_label = Gtk.Label(xalign=0.0, hexpand=True,
                                        ellipsize=3)  # PANGO_ELLIPSIZE_END
            top.append(self.path_label)
            box.append(top)

            self.listbox = Gtk.ListBox()
            # Ohne das loest schon ein einfacher Klick "row-activated" aus -
            # man waehlt dann nicht aus, sondern oeffnet sofort.
            self.listbox.set_activate_on_single_click(False)
            self.listbox.connect("row-activated", self._on_row_activated)
            self.listbox.connect("row-selected", self._on_row_selected)
            scroller = Gtk.ScrolledWindow(vexpand=True)
            scroller.set_child(self.listbox)
            box.append(scroller)

            self.scope_label = Gtk.Label(xalign=0.0, wrap=True)
            self.scope_label.add_css_class("dim-label")
            box.append(self.scope_label)
            return box

        def _build_form(self) -> Gtk.Widget:
            self.form_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                    spacing=12, margin_top=12, margin_bottom=12,
                                    margin_start=12, margin_end=12)
            fields = Gtk.ScrolledWindow(vexpand=True)
            fields.set_child(self.form_box)

            notebook = Gtk.Notebook()
            notebook.append_page(fields, Gtk.Label(label="Felder"))
            notebook.append_page(self._build_names(), Gtk.Label(label="Namen"))
            notebook.append_page(self._build_nfo(), Gtk.Label(label="NFO"))
            # Je Reiter, wo der Cursor stand, als er verlassen wurde
            self._page_focus: dict[int, Optional[tuple]] = {}
            notebook.connect("switch-page", self._on_switch_page)
            return notebook

        def _on_switch_page(self, notebook, page, number: int) -> None:
            """Der Reiter öffnet sich so, wie er verlassen wurde.

            Beim Klick auf einen Reiter reicht GTK den Fokus durch dessen
            Felder und setzt ihn am Ende auf die letzte Gruppe - die Liste
            sprang jedes Mal ans Ende. Deshalb scrollt sie während des
            Wechsels nicht mit, und der Cursor kommt danach zurück.
            """
            leaving = notebook.get_current_page()
            old, focus = notebook.get_nth_page(leaving), self.get_focus()
            place = None
            if focus is not None and old is not None and focus.is_ancestor(old):
                bounds = None
                if isinstance(focus, Gtk.Editable):
                    # Die Markierung beginnt an ihrem anderen Ende, damit der
                    # Cursor wieder auf derselben Seite steht
                    cursor = focus.get_position()
                    marked = focus.get_selection_bounds()
                    start, end = marked[-2:] if marked else (cursor, cursor)
                    bounds = (end if cursor == start else start, cursor)
                place = (focus, bounds)
            self._page_focus[leaving] = place

            viewport = page.get_child() if isinstance(
                page, Gtk.ScrolledWindow) else None
            if not isinstance(viewport, Gtk.Viewport):
                viewport = None
            else:
                viewport.set_scroll_to_focus(False)

            def settle() -> bool:
                self._restore_focus(notebook, page, number)
                if viewport is not None:
                    viewport.set_scroll_to_focus(True)
                return GLib.SOURCE_REMOVE

            # Nach GTKs eigenen Schritten, aber noch vor dem Zeichnen
            GLib.idle_add(settle, priority=GLib.PRIORITY_HIGH_IDLE)

        def _restore_focus(self, notebook, page, number: int) -> None:
            if number not in self._page_focus:
                return                       # zum ersten Mal geöffnet
            focus = self.get_focus()
            if focus is None or not focus.is_ancestor(page):
                # Mit den Pfeiltasten durch die Reiter: der Fokus liegt auf
                # dem Reiter selbst und gehört dorthin
                return
            widget, bounds = self._page_focus[number] or (None, None)
            # Das Formular kann inzwischen neu gebaut sein
            if (widget is None or not widget.is_ancestor(page)
                    or not widget.get_mapped()):
                notebook.grab_focus()
                return
            widget.grab_focus()
            if bounds is not None:
                widget.select_region(*bounds)

        def _build_nfo(self) -> Gtk.Widget:
            """Die fertige .nfo, die sich beim Tippen mitaendert."""
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                          margin_top=12, margin_bottom=12,
                          margin_start=12, margin_end=12)

            # Kein Textfeld, sondern ein festes Zeichenraster - siehe
            # NfoView. Kein Zeilenumbruch: die Vorlage ist spaltengenau.
            self.nfo_view = NfoView()
            scroller = Gtk.ScrolledWindow(vexpand=True)
            scroller.set_child(self.nfo_view)
            box.append(scroller)

            bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.nfo_status = Gtk.Label(xalign=0.0, wrap=True, hexpand=True)
            self.nfo_status.add_css_class("dim-label")
            bottom.append(self.nfo_status)

            copy = Gtk.Button(label="Text kopieren")
            copy.set_tooltip_text("Die .nfo als Text in die Zwischenablage")
            copy.connect("clicked", self._on_copy_nfo)
            bottom.append(copy)

            check = Gtk.Button(label="Vorlage prüfen")
            check.set_tooltip_text(
                "Prüft die geladene .skl auf zu schmale Felder, fehlende Tags "
                "und Tippfehler")
            check.connect("clicked", self._on_check_template)
            bottom.append(check)
            box.append(bottom)
            return box

        def _build_names(self) -> Gtk.Widget:
            """Reiter mit den Namensmustern und der Vorschau."""
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                          margin_top=12, margin_bottom=12,
                          margin_start=12, margin_end=12)

            grid = Gtk.Grid(column_spacing=10, row_spacing=6)
            self.pattern_entries: dict[str, Gtk.Entry] = {}
            rows = (
                ("dir", "Verzeichnismuster", self.state.naming.dir_pattern),
                ("file", "Dateimuster", self.state.naming.file_pattern),
                ("group", "Gruppe", self.state.naming.group),
            )
            for index, (key, label, value) in enumerate(rows):
                entry = Gtk.Entry(hexpand=True, text=value)
                entry.connect("activate", self._on_pattern, key)
                focus = Gtk.EventControllerFocus()
                focus.connect("leave", lambda *_a, k=key: self._on_pattern(
                    self.pattern_entries[k], k))
                entry.add_controller(focus)
                grid.attach(Gtk.Label(label=label, xalign=0.0), 0, index, 1, 1)
                grid.attach(entry, 1, index, 1, 1)
                self.pattern_entries[key] = entry

            # Verzeichnis und Dateien getrennt: in der Szene ist der Ordner
            # oft gross und die Dateien klein geschrieben.
            self.case_dropdowns: dict[str, Gtk.DropDown] = {}
            for offset, (key, label, scope) in enumerate(
                    (("case_dir", "Schreibweise Verzeichnis", Scope.DIRECTORY),
                     ("case_file", "Schreibweise Dateien", Scope.FILENAME))):
                # Angezeigt die Bezeichnungen wie im Web ("Wörter Groß"),
                # ausgewertet ueber die Position in CASE_NAMES
                dropdown = Gtk.DropDown.new_from_strings(
                    [CHARCASE_LABELS[name] for name in CASE_NAMES])
                # Aus dem Zustand ablesen statt festzulegen - sonst zeigt die
                # Auswahl etwas anderes an, als tatsaechlich gilt.
                current = self.state.naming.charcase.get(
                    scope, CharCase.UNCHANGED).value
                dropdown.set_selected(CASE_NAMES.index(current))
                dropdown.connect("notify::selected", self._on_case, key)
                grid.attach(Gtk.Label(label=label, xalign=0.0),
                            0, 3 + offset, 1, 1)
                grid.attach(dropdown, 1, 3 + offset, 1, 1)
                self.case_dropdowns[key] = dropdown

            self.prefix_check = Gtk.CheckButton(
                label="Begleitdateien mit „00-“ beginnen "
                      "(.nfo, .sfv, .m3u und Bild)")
            self.prefix_check.set_active(
                bool(self.state.naming.companion_prefix))
            self.prefix_check.connect("toggled", self._on_prefix)
            grid.attach(self.prefix_check, 1, 5, 1, 1)

            # Wohin "Release erstellen" das fertige Release schiebt
            output_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                                 spacing=8)
            self.output_entry = Gtk.Entry(
                hexpand=True, text=self.state.output_path or "",
                placeholder_text="leer – das Release bleibt, wo es ist")
            self.output_entry.set_tooltip_text(
                "„Release erstellen“ schiebt das fertige Release zum Schluss "
                "hierher. Liegt dort schon ein gleichnamiges, ändert sich "
                "gar nichts. ↶ holt es zurück.")
            self.output_entry.connect("activate", self._on_output)
            focus = Gtk.EventControllerFocus()
            focus.connect("leave", lambda *_a: self._on_output(
                self.output_entry))
            self.output_entry.add_controller(focus)
            output_box.append(self.output_entry)
            choose = Gtk.Button(label="Wählen …")
            choose.connect("clicked", self._on_choose_output)
            output_box.append(choose)
            grid.attach(Gtk.Label(label="Ausgabeordner", xalign=0.0),
                        0, 6, 1, 1)
            grid.attach(output_box, 1, 6, 1, 1)
            box.append(grid)

            hint = Gtk.Label(
                label="Verfügbare Tags: #Artist #Album #Year #Source #Fmt "
                      "#Grp #Typ #Catnr · Dateien: #N #Trk #Cd\n"
                      "#Fmt setzt FLAC, AAC oder ATMOS ein - bei MP3 nichts.\n"
                      "Ein Verzeichnisname ohne Tags wird wörtlich übernommen.\n"
                      "Dateinamen lassen sich unten einzeln von Hand ändern "
                      "(Eingabetaste übernimmt); leer lassen oder ↺ nimmt "
                      "wieder das Muster.",
                xalign=0.0, wrap=True)
            hint.add_css_class("dim-label")
            box.append(hint)

            box.append(Gtk.Separator())

            dir_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            dir_box.append(Gtk.Label(label="Verzeichnis", xalign=0.0))
            self.dirname_entry = Gtk.Entry(hexpand=True)
            self.dirname_entry.set_tooltip_text(
                "Von Hand änderbar - der Text wird wörtlich übernommen")
            self.dirname_entry.connect("activate", self._on_dirname)
            # Auch beim Verlassen: Wer nach dem Tippen gleich auf "Release
            # erstellen" klickte, bekam den Namen aus dem Muster
            focus = Gtk.EventControllerFocus()
            focus.connect("leave", lambda *_a: self._on_dirname(
                self.dirname_entry))
            self.dirname_entry.add_controller(focus)
            dir_box.append(self.dirname_entry)
            box.append(dir_box)

            self.companions_label = Gtk.Label(xalign=0.0, wrap=True)
            self.companions_label.add_css_class("dim-label")
            box.append(self.companions_label)

            # Verzeichnis alt -> neu, darunter je Datei ein Eingabefeld: der
            # Name aus dem Muster steht vorgefüllt da und lässt sich von Hand
            # überschreiben.
            self.dir_line = Gtk.Label(xalign=0.0, selectable=True, wrap=True)
            self.dir_line.add_css_class("monospace")
            box.append(self.dir_line)

            self.files_grid = Gtk.Grid(column_spacing=8, row_spacing=4,
                                       margin_top=4, margin_bottom=4)
            scroller = Gtk.ScrolledWindow(vexpand=True, min_content_height=220)
            scroller.set_child(self.files_grid)
            box.append(scroller)

            self.collisions_label = Gtk.Label(xalign=0.0, wrap=True)
            self.collisions_label.add_css_class("error")
            box.append(self.collisions_label)
            return box

        def _build_footer(self) -> Gtk.Widget:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                          margin_start=12, margin_end=12, margin_bottom=8)
            self.status_label = Gtk.Label(xalign=0.0)
            box.append(self.status_label)

            self.messages_view = Gtk.TextView(editable=False, monospace=True,
                                              cursor_visible=False)
            scroller = Gtk.ScrolledWindow(min_content_height=120)
            scroller.set_child(self.messages_view)
            expander = Gtk.Expander(label="Meldungen")
            expander.set_child(scroller)
            box.append(expander)
            self.messages_expander = expander
            return box

        # --------------------------------------------------- Aktualisieren

        def refresh(self) -> None:
            self._refresh_browser()
            self._refresh_form()
            self._refresh_names()
            self._refresh_nfo()
            self._refresh_footer()
            self._refresh_actions()

        def _refresh_names(self) -> None:
            if not self._widget_has_focus(self.output_entry):
                self.output_entry.set_text(self.state.output_path or "")
            preview = self.state.preview_names()
            if preview["directory"] is None:
                self.dirname_entry.set_text("")
                self.dir_line.set_text("Kein Release geladen.")
                self.collisions_label.set_text("")
                # Sonst stand nach dem Zuruecknehmen noch "Erzeugt: …" des
                # vorigen Releases da
                self.companions_label.set_text("")
                self._refresh_file_rows([])
                return

            old_dir, new_dir = preview["directory"]
            if not self._widget_has_focus(self.dirname_entry):
                self.dirname_entry.set_text(new_dir)

            # Auch die Musterfelder nachziehen: wer den Verzeichnisnamen von
            # Hand setzt, aendert damit das Muster - das Feld zeigte sonst
            # weiter das alte an.
            for key, value in (("dir", self.state.naming.dir_pattern),
                               ("file", self.state.naming.file_pattern),
                               ("group", self.state.naming.group)):
                entry = self.pattern_entries[key]
                if (not self._widget_has_focus(entry)
                        and entry.get_text() != value):
                    entry.set_text(value)

            companions = self.state.companion_preview()
            covers = self.state.covers()
            text = "Erzeugt: " + ", ".join(companions) if companions else ""
            if covers:
                text += f"   ·   Bild erkannt: {covers[0].name}"
            self.companions_label.set_text(text)

            self.dir_line.set_text(printable(f"{old_dir}  ->  {new_dir}"))
            self._refresh_file_rows(preview["rows"])
            self.collisions_label.set_text(
                "Kollision: " + ", ".join(preview["collisions"])
                if preview["collisions"] else "")

        # -- Dateinamen von Hand ----------------------------------------

        def _widget_has_focus(self, widget) -> bool:
            """Steht der Cursor in ``widget``? Bei einer ``Gtk.Entry`` liegt
            der Fokus auf ihrem inneren Textfeld, nicht auf ihr selbst."""
            focus = self.get_focus()
            return focus is not None and (focus == widget
                                          or focus.is_ancestor(widget))

        def _refresh_file_rows(self, rows: list) -> None:
            """Baut die Zeilen nur neu, wenn sich die Dateien geändert haben.

            Sonst werden nur Texte nachgezogen. Ein Neuaufbau zerstört die
            Eingabefelder; hätte eines davon den Fokus, meldete es beim
            Abräumen "leave" und schriebe in einen Zustand, der gerade neu
            gezeichnet wird - derselbe Absturz wie früher im Formular.
            """
            key = tuple((row["folder"], row["old"], row["suffix"])
                        for row in rows)
            if key != self._file_rows_key:
                self._file_rows_key = key
                self._rebuilding_files = True
                try:
                    self._build_file_rows(rows)
                finally:
                    self._rebuilding_files = False
            self._file_row_data = rows
            for widgets, row in zip(self.file_rows, rows):
                entry = widgets["entry"]
                if (not self._widget_has_focus(entry)
                        and entry.get_text() != row["stem"]):
                    entry.set_text(row["stem"])
                widgets["mark"].set_text("von Hand" if row["manual"] else "")
                widgets["reset"].set_sensitive(row["manual"])
                if row["collision"]:
                    entry.add_css_class("error")
                else:
                    entry.remove_css_class("error")

        def _build_file_rows(self, rows: list) -> None:
            while (child := self.files_grid.get_first_child()) is not None:
                self.files_grid.remove(child)
            self.file_rows = []
            if not rows:
                return
            for column, title in enumerate(("Bisher", "Neuer Name")):
                header = Gtk.Label(label=title, xalign=0.0)
                header.add_css_class("dim-label")
                self.files_grid.attach(header, column, 0, 1, 1)

            for row in rows:
                line = row["index"] + 1
                old = Gtk.Label(label=printable(
                                    (f"{row['folder']}/" if row["folder"]
                                     else "") + row["old"]),
                                xalign=0.0, selectable=True)
                old.add_css_class("dim-label")
                old.add_css_class("monospace")

                entry = Gtk.Entry(hexpand=True, text=row["stem"])
                entry.set_tooltip_text(
                    "CUE-Image - behält seinen Namen, das CUE verweist darauf"
                    if row.get("locked") else
                    "Name ohne Endung - Eingabetaste übernimmt, "
                    "leer lassen nimmt wieder das Muster")
                entry.set_editable(not row.get("locked"))
                index = row["index"]
                entry.connect("activate",
                              lambda e, i=index: self._on_file_name(e, i))
                focus = Gtk.EventControllerFocus()
                focus.connect("leave", lambda *_a, e=entry, i=index:
                              self._on_file_name(e, i))
                entry.add_controller(focus)

                suffix = Gtk.Label(label=row["suffix"], xalign=0.0)
                suffix.add_css_class("monospace")
                mark = Gtk.Label(xalign=0.0)
                mark.add_css_class("dim-label")
                reset = Gtk.Button(label="↺")
                reset.set_tooltip_text("wieder den Namen aus dem Muster nehmen")
                reset.connect("clicked",
                              lambda _b, i=index: self._on_file_reset(i))

                for column, widget in enumerate((old, entry, suffix, mark, reset)):
                    self.files_grid.attach(widget, column, line, 1, 1)
                self.file_rows.append({"entry": entry, "mark": mark,
                                       "reset": reset})

        @guarded
        def _on_file_name(self, entry, index: int) -> None:
            if self._rebuilding_files:
                return
            rows = self._file_row_data
            if index >= len(rows) or entry.get_text() == rows[index]["stem"]:
                return
            # Ein Dateiname ändert nichts am Formular - es muss dafür nicht
            # neu gebaut werden.
            self._skip_form = True
            try:
                self.state.set_file_name(index, entry.get_text())
            finally:
                self._skip_form = False
            # Das Feld hatte beim Neuzeichnen den Fokus und wurde deshalb
            # nicht angefasst - den bereinigten Namen jetzt hineinschreiben.
            rows = self._file_row_data
            if index < len(rows):
                entry.set_text(rows[index]["stem"])

        @guarded
        def _on_file_reset(self, index: int) -> None:
            self._skip_form = True
            try:
                self.state.set_file_name(index, "")
            finally:
                self._skip_form = False

        def _refresh_actions(self) -> None:
            enabled = self.state.enabled()
            for action, value in enabled.items():
                button = self.buttons.get(action)
                if button is not None:
                    button.set_sensitive(value)
            build = self.buttons.get(Action.BUILD)
            if build is not None and not enabled.get(Action.BUILD):
                build.set_tooltip_text(
                    "Erst eine Vorlage laden - oder ein Release einlesen."
                    if self.state.template is None
                    else "Erst ein Release einlesen.")
            elif build is not None:
                build.set_tooltip_text(
                    "Erzeugt .nfo, .sfv und .m3u im Releaseverzeichnis")
            produce = self.buttons.get(Action.PRODUCE)
            if produce is not None:
                produce.set_tooltip_text(
                    "Tags schreiben, umbenennen und .nfo, .sfv, .m3u "
                    "erzeugen - in einem Schritt"
                    if enabled.get(Action.PRODUCE) else
                    "Erst ein Release einlesen." if self.state.release is None
                    else "Erst eine Vorlage laden." if self.state.template is None
                    else "Dieser Ordner ist nur lesend eingehängt.")

        def _refresh_browser(self) -> None:
            # Der Ordner, den die Liste zeigt - nicht das eingelesene Release
            self.path_label.set_text(
                display_path(self.state.listed_path or "(Wurzel)"))
            self.scope_label.set_text(
                f"Sichtbar: {self.state.source.description}")

            # Nur neu zeichnen, wenn sich der Inhalt geaendert hat. Sonst
            # verlöre ein Klick seine eigene Auswahl: Auswählen loest ein
            # Neuzeichnen aus, und das Neuzeichnen wirft die Auswahl weg.
            key = (self.state.current_path,
                   tuple(e.path for e in self.state.entries))
            if key != self._rendered:
                self._rendered = key
                # Vor dem Leeren merken: Wegnehmen der ausgewaehlten Zeile
                # meldet "nichts ausgewaehlt" und loeschte die Auswahl im
                # Zustand.
                selected = self.state.selected_path
                while (row := self.listbox.get_first_child()) is not None:
                    self.listbox.remove(row)
                for entry in self.state.entries:
                    self.listbox.append(self._entry_row(entry))
                if any(e.path == selected for e in self.state.entries):
                    self.state.selected_path = selected
            self._show_selection()

        def _show_selection(self) -> None:
            """Markiert die Zeile, die der Zustand als ausgewählt führt.

            Etwa nach dem Zurücknehmen: Das Release, das wieder im Eingang
            liegt, steht dort markiert - "Einlesen" ist ein Klick.
            """
            wanted = self.state.selected_path
            row = self.listbox.get_selected_row()
            if wanted is None or getattr(row, "entry", None) is not None \
                    and row.entry.path == wanted:
                return
            child = self.listbox.get_first_child()
            while child is not None:
                entry = getattr(child, "entry", None)
                if entry is not None and entry.path == wanted:
                    self.listbox.select_row(child)
                    return
                child = child.get_next_sibling()

        def _entry_row(self, entry: Entry) -> Gtk.Widget:
            row = Gtk.ListBoxRow()
            row.entry = entry                      # für die Auswahl gemerkt
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
                          margin_top=4, margin_bottom=4,
                          margin_start=6, margin_end=6)
            box.append(Gtk.Image(icon_name=KIND_ICONS.get(entry.kind,
                                                          "text-x-generic-symbolic")))
            box.append(Gtk.Label(label=entry.name, xalign=0.0, hexpand=True,
                                 ellipsize=3))
            if entry.audio_files:
                count = Gtk.Label(label=f"{entry.audio_files}")
                count.add_css_class("dim-label")
                box.append(count)
            row.set_child(box)
            return row

        def _refresh_form(self) -> None:
            # Zwei Absicherungen gegen denselben Absturz: Wird das Formular
            # neu gebaut, waehrend ein Eingabefeld den Fokus hat, zerstoert
            # GTK dieses Widget - sein Fokus-Controller loest daraufhin
            # "leave" aus, das wieder hier landet. Ein Neuaufbau mitten im
            # Neuaufbau greift auf bereits freigegebene Widgets zu und laesst
            # das Programm abstuerzen, nicht bloss eine Ausnahme werfen.
            if self._rebuilding:
                return
            # Eine reine Wertaenderung aendert weder Gruppen noch Breiten -
            # das Formular muss dafuer gar nicht neu gebaut werden.
            if self._skip_form:
                return

            self._rebuilding = True
            try:
                self._build_form_contents()
            finally:
                self._rebuilding = False

        @contextmanager
        def _form_stays(self):
            """Für Eingaben, die beim Verlassen ihres Felds gelten.

            Der Fokus ist dann schon unterwegs - beim Wechsel zum Reiter
            „Felder“ in eine Zeile des Formulars. Würde es dabei neu gebaut,
            suchte GTK den Weg zu einem Feld, das es nicht mehr gibt, und
            das Programm stand für immer. Namen und Ausgabeordner ändern am
            Aufbau nichts, höchstens an den Werten.
            """
            self._skip_form = True
            try:
                yield
            finally:
                self._skip_form = False
            if self.state.release is not None:
                for row in self.rows:
                    row.show(field_text(self.state.release, row.view.spec))

        def _build_form_contents(self) -> None:
            self.rows = []
            while (child := self.form_box.get_first_child()) is not None:
                self.form_box.remove(child)

            if self.state.release is None:
                placeholder = Gtk.Label(
                    label="Links einen Ordner wählen und auf „Einlesen“ klicken.")
                placeholder.add_css_class("dim-label")
                self.form_box.append(placeholder)
                return

            if self.state.template is None:
                hint = Gtk.Label(
                    label="Keine Vorlage geladen: ohne .skl entstehen nur "
                          ".sfv und .m3u, und die Feldbreiten fehlen. "
                          "Oben auf „Vorlage…“ klicken.",
                    xalign=0.0, wrap=True)
                hint.add_css_class("dim-label")
                self.form_box.append(hint)

            groups = self.state.field_groups()
            for title, views in groups:
                grid = Gtk.Grid(column_spacing=12, row_spacing=6,
                                margin_top=6, margin_start=6, margin_end=6)
                for index, view in enumerate(views):
                    row = FieldRow(self, view)
                    self.rows.append(row)
                    grid.attach(Gtk.Label(label=view.spec.label, xalign=0.0),
                                0, index, 1, 1)
                    grid.attach(row.entry, 1, index, 1, 1)
                    grid.attach(row.counter, 2, index, 1, 1)
                    grid.attach(row.origin, 3, index, 1, 1)

                expander = Gtk.Expander(label=f"{title} ({len(views)})")
                expander.set_child(grid)
                # Unbenutzte Felder bleiben sichtbar, aber eingeklappt - die
                # Vorlage kann sich jederzeit ändern. Ohne geladene Vorlage
                # steckt allerdings fast alles in dieser Gruppe, dann waere
                # Einklappen das Gegenteil von hilfreich.
                expander.set_expanded(title != "nicht verwendet"
                                      or self.state.template is None)
                self.form_box.append(expander)

        def _refresh_nfo(self) -> None:
            self.nfo_view.set_text(self.state.nfo_preview())

            if self.state.template is None or self.state.release is None:
                self.nfo_status.set_text("")
                return
            lines, width = self.state.nfo_dimensions()
            overflows = self.state.overflows()
            text = (f"{lines} Zeilen, breiteste {width} Zeichen · Vorlage: "
                    f"{self.state.template_path.name}")
            if overflows:
                text += f"   ·   {len(overflows)} Feld(er) werden abgeschnitten"
            cut = self.state.truncated_tracks()
            if cut:
                text += (f"   ·   {len(cut)} Tracktitel werden abgeschnitten "
                         "(die Vorlage hat keine Fortsetzungszeile)")
            self.nfo_status.set_text(text)

        def _refresh_footer(self) -> None:
            self.status_label.set_text(self.state.status())
            buffer = self.messages_view.get_buffer()
            buffer.set_text(printable("\n".join(
                f"{LEVEL_PREFIX[m.level]}{m.text}"
                for m in self.state.messages)))
            errors = sum(1 for m in self.state.messages if m.level is Level.ERROR)
            warnings = sum(1 for m in self.state.messages
                           if m.level is Level.WARNING)
            label = "Meldungen"
            if errors or warnings:
                label += f" ({errors} Fehler, {warnings} Hinweise)"
            self.messages_expander.set_label(label)
            if errors:
                self.messages_expander.set_expanded(True)

        # ------------------------------------------------------ Ereignisse

        @guarded
        def _on_row_selected(self, _listbox, row) -> None:
            entry = getattr(row, "entry", None) if row is not None else None
            self.state.selected_path = entry.path if entry is not None else None
            self._refresh_actions()

        def _selected_entry(self) -> Optional[Entry]:
            row = self.listbox.get_selected_row()
            return getattr(row, "entry", None) if row is not None else None

        @guarded
        def _on_row_activated(self, _listbox, row) -> None:
            entry = getattr(row, "entry", None)
            if entry is not None and entry.is_dir:
                self.state.navigate(entry.path)

        @guarded
        def _on_pattern(self, entry, key) -> None:
            value = entry.get_text()
            current = {"dir": self.state.naming.dir_pattern,
                       "file": self.state.naming.file_pattern,
                       "group": self.state.naming.group}[key]
            if value != current:
                with self._form_stays():
                    self.state.set_pattern(key, value)

        @guarded
        def _on_case(self, dropdown, _param, key="case") -> None:
            self.state.set_pattern(key, CASE_NAMES[dropdown.get_selected()])

        @guarded
        def _on_prefix(self, check) -> None:
            self.state.set_companion_prefix(
                "00-" if check.get_active() else "", include_all=True)

        @guarded
        def _on_output(self, entry) -> None:
            value = entry.get_text().strip()
            if value != (self.state.output_path or ""):
                with self._form_stays():
                    self.state.set_output(value)
                # Was übernommen wurde, nicht was getippt war: Nach Enter
                # bleibt der Cursor im Feld, und ein abgelehnter Ordner
                # stand weiter da - beim Verlassen des Felds kam dieselbe
                # Fehlermeldung dann ein zweites Mal.
                entry.set_text(self.state.output_path or "")

        @guarded
        def _on_choose_output(self, *_args) -> None:
            def chosen(path):
                if path:
                    self.state.set_output(path)
                    self.refresh()

            _open_folder_dialog(self, "Ausgabeordner wählen", chosen)

        @guarded
        def _on_dirname(self, entry) -> None:
            shown = self.state.preview_names()["directory"]
            if shown is None or entry.get_text() == shown[1]:
                return
            with self._form_stays():
                self.state.set_literal_dirname(entry.get_text())
            # Was daraus geworden ist, nicht was getippt war
            entry.set_text(self.state.preview_names()["directory"][1])

        @guarded
        def _on_check_release(self, *_args) -> None:
            report = self.state.check_release()
            if report is not None:
                _inform(self, "Release geprüft", report.render())
            self.refresh()

        @guarded
        def _on_undo(self, *_args) -> None:
            entry = self.state.undo_candidate()
            if entry is None:
                self.state.say(self.state.nothing_to_undo(), Level.WARNING)
                self.refresh()
                return
            from ..undo import detail

            note = self.state.undo_note()
            _confirm(self, "Zurücknehmen",
                     entry.describe() + "\n\n" + detail(entry)
                     + (f"\n\n{note}" if note else ""),
                     lambda: self.state.undo_last(expected=entry.timestamp))

        @guarded
        def _on_copy_nfo(self, *_args) -> None:
            self.get_clipboard().set(self.nfo_view.text)
            self.state.say("NFO-Text in die Zwischenablage kopiert")
            self.refresh()

        @guarded
        def _on_check_template(self, *_args) -> None:
            report = self.state.check_template()
            if report is None:
                self.refresh()
                return
            _inform(self, "Vorlage geprüft", report.render())

        @guarded
        def _on_save_defaults(self, *_args) -> None:
            """Speichert die aktuellen Einstellungen als Standard.

            Beim naechsten Start sind Vorlage, Gruppe, Verzeichnis, Muster
            und Schreibweisen gesetzt. Die Bestaetigung kommt als Fenster:
            In der eingeklappten Meldungsliste sah man vorher gar nicht,
            dass etwas passiert war.
            """
            target = save_defaults(self.state)
            self.state.say(f"Standard gespeichert: {target}")
            self.refresh()
            _inform(self, "Als Standard gespeichert",
                    defaults_summary(self.state, target))

        @guarded
        def _on_load(self, *_args) -> None:
            entry = self._selected_entry()
            if entry is None:
                self.state.say("Kein Ordner ausgewählt.", Level.WARNING)
                self.refresh()
                return
            self.state.load(entry.path)

        @guarded
        def _on_choose_template(self, *_args) -> None:
            def chosen(path: Optional[str]) -> None:
                if path:
                    self.state.load_template(path)

            _open_file_dialog(self, "SKL-Vorlage wählen", chosen)

        @guarded
        def _on_tags(self, *_args) -> None:
            plan = self.state.preview_tags()
            if plan is None or not plan.changes:
                self.refresh()
                return
            _confirm(self, "Tags schreiben",
                     format_tag_plan(plan, self.state.root),
                     lambda: self.state.apply_tags(self.state.plan_id(plan)))

        @guarded
        def _on_rename(self, *_args) -> None:
            plan = self.state.preview_rename()
            if plan is None or not plan.changes:
                self.refresh()
                return
            text = format_rename_plan(plan, self.state.root)
            if not plan.is_safe:
                _inform(self, "Umbenennen nicht möglich", text)
                return
            def rename_then_hint():
                if self.state.apply_rename(self.state.plan_id(plan)):
                    self.state.say("Umbenannt. Die Begleitdateien entstehen "
                                   "erst mit „Dateien erzeugen“.")
                    self.refresh()

            _confirm(self, "Umbenennen", text, rename_then_hint)

        @guarded
        def _on_produce(self, *_args) -> None:
            """Ein Klick, das fertige Release. Kein Zwischendialog: Was
            entsteht, zeigen die Reiter „Namen“ und „NFO“ schon vorher, und
            alles Riskante prüft AppState.produce, bevor es etwas anfasst."""
            before = len(self.state.messages)
            done = self.state.produce()
            if done is not None:
                from ..undo import produce_hint

                moved = any(line.startswith("Verschoben") for line in done)
                _inform(self, "Release erstellt", "\n".join(done) + "\n\n"
                        "Zurücknehmen mit ↶ - " + produce_hint(moved) + ".")
                return
            reasons = [f"{LEVEL_PREFIX[m.level]}{m.text}"
                       for m in self.state.messages[before:]
                       if m.level is not Level.INFO]
            _inform(self, "Release nicht erstellt", "\n".join(reasons))

        @guarded
        def _on_build(self, *_args) -> None:
            created = self.state.build()
            if created:
                _inform(self, "Erzeugt",
                        "\n".join(str(p.name) for p in created))

    # ----------------------------------------------------------- Dialoge

    def _scrolled_text(text: str) -> Gtk.Widget:
        view = Gtk.TextView(editable=False, monospace=True, cursor_visible=False)
        view.get_buffer().set_text(text)
        scroller = Gtk.ScrolledWindow(min_content_width=680,
                                      min_content_height=380)
        scroller.set_child(view)
        return scroller

    def _dialog(parent, title: str) -> Gtk.Window:
        window = Gtk.Window(transient_for=parent, modal=True, title=title,
                            default_width=720, default_height=460)
        return window

    def _inform(parent, title: str, text: str) -> None:
        window = _dialog(parent, title)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        box.append(_scrolled_text(printable(text)))
        close = Gtk.Button(label="Schließen", halign=Gtk.Align.END)
        close.connect("clicked", lambda *_: window.close())
        box.append(close)
        window.set_child(box)
        window.present()

    def _confirm(parent, title: str, text: str, on_accept) -> None:
        """Zeigt den Plan und führt ihn erst auf Bestätigung aus."""
        window = _dialog(parent, title)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        box.append(_scrolled_text(printable(text)))

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
                          halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Abbrechen")
        cancel.connect("clicked", lambda *_: window.close())
        accept = Gtk.Button(label="Ausführen")
        accept.add_css_class("destructive-action")

        def run(*_args):
            window.close()
            on_accept()

        accept.connect("clicked", run)
        buttons.append(cancel)
        buttons.append(accept)
        box.append(buttons)
        window.set_child(box)
        window.present()

    def _open_file_dialog(parent, title: str, callback) -> None:
        """Dateiauswahl - GTK 4.10 brachte eine neue Schnittstelle mit."""
        if hasattr(Gtk, "FileDialog"):
            dialog = Gtk.FileDialog(title=title)

            def done(source, result):
                try:
                    chosen = source.open_finish(result)
                except GLib.Error:
                    return
                callback(chosen.get_path() if chosen else None)

            dialog.open(parent, None, done)
            return

        chooser = Gtk.FileChooserNative(title=title, transient_for=parent,
                                        action=Gtk.FileChooserAction.OPEN)

        def responded(source, response):
            if response == Gtk.ResponseType.ACCEPT:
                chosen = source.get_file()
                callback(chosen.get_path() if chosen else None)
            source.destroy()

        chooser.connect("response", responded)
        chooser.show()


    def _open_folder_dialog(parent, title: str, callback) -> None:
        """Ordnerauswahl - wie :func:`_open_file_dialog`, nur fuer Ordner."""
        if hasattr(Gtk, "FileDialog"):
            dialog = Gtk.FileDialog(title=title)

            def done(source, result):
                try:
                    chosen = source.select_folder_finish(result)
                except GLib.Error:
                    return
                callback(chosen.get_path() if chosen else None)

            dialog.select_folder(parent, None, done)
            return

        chooser = Gtk.FileChooserNative(
            title=title, transient_for=parent,
            action=Gtk.FileChooserAction.SELECT_FOLDER)

        def responded(source, response):
            if response == Gtk.ResponseType.ACCEPT:
                chosen = source.get_file()
                callback(chosen.get_path() if chosen else None)
            source.destroy()

        chooser.connect("response", responded)
        chooser.show()


# ------------------------------------------------------------- Einstiegspunkt


def run(state: Optional[AppState] = None) -> int:
    """Startet die Oberfläche. Setzt voraus, dass GTK vorhanden ist."""
    if not GTK_AVAILABLE:
        print(requirements_hint(), file=sys.stderr)
        return 3

    from gi.repository import Gio, Gtk

    # Ohne uebergebenen Zustand - so startet das AppImage per Doppelklick -
    # gelten dieselben gespeicherten Einstellungen wie bei "releaser gui".
    # Vorher entstand hier ein leerer Zustand: Gespeichertes kam nie an.
    app_state = state if state is not None else build_state()
    application = Gtk.Application(application_id=APP_ID,
                                  flags=Gio.ApplicationFlags.FLAGS_NONE)

    def activate(app):
        ReleaserWindow(app, app_state).present()

    application.connect("activate", activate)
    return application.run([])


def main(argv: Optional[list[str]] = None) -> int:
    """Eigenständiger Einstiegspunkt, auch ohne die Kommandozeile nutzbar."""
    import argparse

    parser = argparse.ArgumentParser(prog="releaser-gui",
                                     description="mp3releaser, grafisch")
    parser.add_argument("--start", help="Startverzeichnis der Auswahl")
    parser.add_argument("--mounts", help="eingehaengte Verzeichnisse statt "
                                         "des ganzen Dateisystems")
    parser.add_argument("--template", help="SKL-Vorlage gleich laden")
    parser.add_argument("--group", help="Gruppenkuerzel")
    args = parser.parse_args(argv)

    if not GTK_AVAILABLE:
        print(requirements_hint(), file=sys.stderr)
        return 3

    state = build_state(start=args.start, mounts=args.mounts,
                        template=args.template, group=args.group)
    return run(state)


def save_defaults(state: AppState, path: Optional[Path] = None) -> Path:
    """Schreibt Vorlage, Gruppe, Verzeichnis, Muster und Schreibweisen.

    Ergaenzt die vorhandene Konfiguration, statt sie zu ersetzen. Frueher
    entstand die Datei jedes Mal neu - ein von Hand gepflegter Abschnitt
    ``[tags]`` oder Schluessel wie ``audio_crc`` gingen beim Speichern
    verloren. Ohne GTK testbar.

    Geschrieben wird in die Datei, aus der die Einstellungen beim Start
    kamen: Laege dort eine ``mp3releaser.toml`` im Arbeitsverzeichnis und
    ginge das Speichern nach ``~/.config``, gewaenne beim naechsten Start
    wieder die alte Datei.

    Ist die vorhandene Datei nicht lesbar, wird sie nicht ueberschrieben:
    der ``ConfigError`` geht an den Aufrufer, die Oberflaeche zeigt ihn an.
    """
    from ..config import Config, load, save, user_config_path
    from ..service import naming_settings, template_setting

    target = Path(path) if path else (state.config_path or user_config_path())
    config = load(target) if target.is_file() else Config()

    config.naming = dict(config.naming)
    config.naming.update(naming_settings(state.default_naming))
    # case_dir/case_file stehen jetzt ausdruecklich da - ein allgemeines
    # "case" wuerde beim Lesen nicht mehr gebraucht, aber verwirren
    config.naming.pop("case", None)
    config.build = dict(config.build)
    if state.template_path:
        config.build["template"] = template_setting(state.template_path)
    # Das Verzeichnis, das die Auswahl zeigt. An der Wurzel gibt es keins -
    # dann startet auch das naechste Mal an der Wurzel.
    output = state.output_dir()
    if output is not None:
        config.build["output_dir"] = str(output)
    else:
        config.build.pop("output_dir", None)
    config.gui = dict(config.gui)
    if state.listed_path:
        config.gui["start"] = state.listed_path
    else:
        config.gui.pop("start", None)
    return save(config, target)


def _case_label(case: CharCase) -> str:
    """Wie im Auswahlfeld, dahinter der Wert der Konfigurationsdatei."""
    return f"{CHARCASE_LABELS[case.value]} ({case.value})"


def defaults_summary(state: AppState, target: Path) -> str:
    """Was gespeichert wurde - fuer die Bestaetigung nach dem Speichern."""
    from ..service import template_label

    naming = state.default_naming
    prefix = naming.companion_prefix
    lines = [
        f"Gespeichert in {target}",
        "",
        f"Vorlage              {template_label(state.template_path)}",
        f"Gruppe               {naming.group or '(keine)'}",
        f"Verzeichnis          {state.listed_path or '(Wurzel)'}",
        f"Ausgabeordner        {state.output_path or '(keiner)'}",
        f"Verzeichnismuster    {naming.dir_pattern}",
        f"Dateimuster          {naming.file_pattern}",
        "Schreibweise Ordner  "
        + _case_label(naming.charcase.get(Scope.DIRECTORY, CharCase.UNCHANGED)),
        "Schreibweise Dateien "
        + _case_label(naming.charcase.get(Scope.FILENAME, CharCase.UNCHANGED)),
        "Begleitdateien       "
        + (f"beginnen mit „{prefix}“" if prefix else "ohne Vorsilbe"),
        "",
        "Beim nächsten Start ist das wieder eingestellt.",
    ]
    return "\n".join(lines)


def build_state(start: Optional[str] = None, mounts: Optional[str] = None,
                template: Optional[str] = None,
                group: Optional[str] = None,
                config=None) -> AppState:
    """Baut den Anfangszustand - ohne GTK, deshalb auch hier testbar.

    Was nicht ausdruecklich uebergeben wird, kommt aus der gespeicherten
    Konfiguration. Beim Start ist damit alles gesetzt, was beim letzten Mal
    gespeichert wurde.
    """
    from ..browse import from_environment
    from ..config import Config, ConfigError, load as load_config
    from ..service import (build_options_from_config, bundled_template,
                           find_template, naming_from_config, tags_from_config)

    problems: list[str] = []
    settings = config
    if settings is None:
        try:
            settings = load_config()
        except ConfigError as exc:
            # Das AppImage startet per Doppelklick ohne Terminal - ein
            # Abbruch waere unsichtbar. Also mit der Voreinstellung starten
            # und im Fenster sagen, warum.
            problems.append(f"Gespeicherte Einstellungen nicht lesbar: {exc}")
            settings = Config()
    try:
        profile = naming_from_config(settings, group=group or None)
        tag_profile = tags_from_config(settings)
        build_options = build_options_from_config(settings)
    except ConfigError as exc:
        problems.append(f"Gespeicherte Einstellungen nicht verwendbar: {exc}")
        settings = Config(source=settings.source)
        profile = naming_from_config(settings, group=group or None)
        tag_profile = tags_from_config(settings)
        build_options = build_options_from_config(settings)
    naming_cfg = settings.section("naming")
    build_cfg = settings.section("build")
    gui_cfg = settings.section("gui")

    start_dir = start or gui_cfg.get("start") or None
    source = from_environment(mounts) if mounts else LocalSource(start_dir)
    # [tags] und [build] gelten hier genauso wie auf der Kommandozeile -
    # frueher nahm die Desktop-Anwendung fest die Voreinstellungen.
    state = AppState(source=source, naming=profile, tags=tag_profile,
                     build_options=build_options)
    state.config_path = settings.source
    for problem in problems:
        state.say(problem, Level.ERROR)
    if start_dir:
        # Lokal ist der virtuelle Pfad der echte - absolut, damit "Nach
        # oben" und die Anzeige stimmen. Eingehaengt gilt er wie gespeichert.
        state.start_path = (str(Path(start_dir).expanduser().absolute())
                            if isinstance(source, LocalSource)
                            else str(start_dir))

    if build_options.output_dir is not None:
        # Leise, solange es klappt; fehlt der Ordner, steht es in den Meldungen
        state.set_output(str(build_options.output_dir), announce=False)

    prefix = naming_cfg.get("companion_prefix", NamingProfile.companion_prefix)
    if prefix:
        state.set_companion_prefix(
            prefix, include_all=naming_cfg.get("prefix_all", True))

    # Reihenfolge: ausdruecklich angegeben, gespeichert, mitgeliefert. Ohne
    # die letzte Stufe waere "Vorlage waehlen" der erste Klick jeder
    # Vorfuehrung. Fehlt die angegebene Vorlage, wird ebenfalls die
    # mitgelieferte geladen - mit Hinweis, statt ganz ohne Vorlage.
    chosen = template or build_cfg.get("template")
    found = find_template(chosen) if chosen else None
    if chosen and found is None:
        found = bundled_template()
        state.say(f"Vorlage nicht gefunden: {chosen}"
                  + (" - stattdessen die mitgelieferte geladen"
                     if found else ""), Level.WARNING)
    elif not chosen:
        found = bundled_template()
    if found is not None:
        state.load_template(found)
    return state
