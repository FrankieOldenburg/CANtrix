#!/usr/bin/env python3
"""Trixie fragen: Suche in der Hilfe (README.md bzw. README_en.md) und in den Menübefehlen.

`help_sections` zerlegt die README mit `markdown_runs` (wie das Hilfefenster) in Abschnitte je Überschrift
`##`/`###`; die Nummer eines Abschnitts ist die Nummer seiner Überschrift im Hilfefenster
(`InfoWindow.show_section`). `search(question, sections, commands)` bewertet Abschnitte und Befehle nach
den Wörtern der Frage (ohne Füllwörter, Wortstämme als Wortanfang, lange auch innerhalb eines Worts) und
liefert die besten zuerst. `AskWindow` ist das Fenster dazu.

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import math
import os
import re
import tkinter as tk
from tkinter import ttk

from CAN_Common import C, Theme, apply_appearance, attach_dialog
from CAN_CommandPalette import SEPARATOR, menu_commands
from CAN_Info import README_EN_PATH, README_PATH, markdown_runs
from CAN_Language import language, set_text, tr

MAX_RESULTS = 30
SNIPPET_LENGTH = 260  # characters of the preview
SPEAK_DELAY_MS = 500  # Trixie names the best result when typing pauses this long
WORD_RE = re.compile(r'[0-9a-zäöüß]+')
UMLAUTS = (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('ß', 'ss'))
SUFFIXES = ('ungen', 'ung', 'en', 'er', 'es', 'e', 'n', 's')

STOPWORDS = set('''
    a ab alle als am an auch auf aus bei bin bis bitte da damit dann das dass dem den denn der des die dies diese
    dieser dir doch du ein eine einem einen einer eines es etwas gibt geht hab habe hat ich ihr im in ist ja kann
    kannst man mich mit muss nach nicht noch nur ob oder sich sie sind so soll um und uns von vom was welche
    welcher welches wenn wer wie wieso wo woher wohin wir wird werden wurde zu zum zur trixie mal gerne fuer
    moechte koennen muss machen mache
    an and are be by can do does for from how i in is it me my of on or should the this to what when where
    which who why will with you your please
'''.split())
# Other words for the same thing (normalized stems): a stem also counts where one of these occurs.
ALIASES = {
    'nehm': ('aufzeichn', 'aufnahm', 'record'), 'aufnehm': ('aufzeichn', 'aufnahm', 'record'),
    'aufnahm': ('aufzeichn', 'record'), 'aufzeichn': ('aufnahm', 'record'), 'record': ('aufzeichn',),
    'kommentar': ('bemerkung', 'comment'), 'bemerkung': ('kommentar', 'comment'), 'comment': ('bemerkung',),
    'oeffn': ('lad', 'open'), 'lade': ('oeffn', 'open'), 'lad': ('oeffn', 'open'), 'load': ('open',),
    'speicher': ('save',), 'sicher': ('speicher', 'save'), 'dunkel': ('dark',), 'hell': ('dark',),
    'sprach': ('language',), 'englisch': ('english', 'sprach'), 'deutsch': ('sprach',),
    'grafik': ('graph', 'kurv'), 'kurv': ('graph', 'grafik'), 'diagramm': ('graph', 'grafik'),
    'nachricht': ('botschaft', 'message', 'frame'), 'botschaft': ('nachricht', 'message'),
    'datenbank': ('datenbas', 'dbc'), 'database': ('datenbas', 'dbc'), 'sende': ('generator',),
    'send': ('generator',), 'aktualisier': ('update',), 'version': ('update',),
}


def normalize(word):
    word = word.lower()
    for umlaut, plain in UMLAUTS:
        word = word.replace(umlaut, plain)
    return word


def stem(word):
    """Word without a common German/English ending, so that 'Datenbasen' finds 'Datenbasis'."""
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[:-len(suffix)]
    return word


def words_of(text):
    return [normalize(word) for word in WORD_RE.findall(text.lower())]


def question_stems(question):
    """Search stems of a question: no filler words, each stem once."""
    stems = []
    for word in words_of(question):
        if word in STOPWORDS or (len(word) < 2 and not word.isdigit()):
            continue
        word = stem(word)
        if word not in stems:
            stems.append(word)
    return stems


def readme_path():
    return README_EN_PATH if language() == 'en' and os.path.isfile(README_EN_PATH) else README_PATH


def help_sections(path=None):
    """Sections of the README: dicts with number (heading order in the help window), title, chapter and
    lines (plain text, one per paragraph or list item). The introduction has number None."""
    try:
        with open(path or readme_path(), encoding='utf-8') as handle:
            content = handle.read()
    except OSError:
        return []
    sections = []
    current = {'number': None, 'title': tr('Einleitung'), 'chapter': '', 'lines': []}
    line = []
    chapter = ''
    count = 0

    def flush():
        text = ''.join(line).strip().lstrip('•').strip()
        if text:
            current['lines'].append(' '.join(text.split()))
        del line[:]

    for chunk, tags in markdown_runs(content):
        if tags and tags[0] == 'image':
            continue
        if 'h1' in tags:
            continue
        if 'h2' in tags or 'h3' in tags:
            flush()
            sections.append(current)
            title = chunk.strip()
            if 'h2' in tags:
                chapter = title
            current = {'number': count, 'title': title, 'chapter': '' if 'h2' in tags else chapter, 'lines': []}
            count += 1
            continue
        if chunk.endswith('\n'):
            line.append(chunk.replace('\t', ' '))
            flush()
        else:
            line.append(chunk.replace('\t', ' '))
    flush()
    sections.append(current)
    for section in sections:
        section['title_words'] = words_of(section['title'])
        section['chapter_words'] = words_of(section['chapter'])
        section['words'] = [words_of(text) for text in section['lines']]
    return [section for section in sections if section['lines'] or section['number'] is not None]


def _hits(stem_, words):
    """How often a stem (or one of its ALIASES, counted a little less) occurs in a word list."""
    best = _plain_hits(stem_, words)
    for alias in ALIASES.get(stem_, ()):
        best = max(best, 0.8 * _plain_hits(alias, words))
    return best


def _plain_hits(stem_, words):
    """How often a stem occurs in a word list: as word start, long stems (>= 5) also inside a word
    (half, for compounds such as 'Zeitschieber')."""
    # A word ending in digits is another thing ('trace' is not 'trace32'): counts half, unless the stem has digits.
    plain = not any(char.isdigit() for char in stem_)
    full = sum(0.5 if plain and word[-1].isdigit() else 1 for word in words if word.startswith(stem_))
    inner = sum(1 for word in words if not word.startswith(stem_) and stem_ in word) if len(stem_) >= 5 else 0
    return full + inner * 0.5


def _score(stems, title_words, other_words, body_lines):
    """(score, matched stems): title counts most, then chapter/menu path, then the text (saturating)."""
    score = 0.0
    matched = 0
    for item in stems:
        title = _hits(item, title_words)
        other = _hits(item, other_words)
        body = sum(_hits(item, words) for words in body_lines)
        if title or other or body:
            matched += 1
        score += 6 * min(title, 1) + 2 * min(other, 1) + (2 + math.log(body) if body >= 1 else body)
    if not matched:
        return 0.0, 0
    return score * (matched / float(len(stems))) ** 2, matched


def snippet(section, stems, length=SNIPPET_LENGTH):
    """The line of a section with most of the stems, shortened around the first hit."""
    best, best_hits = None, -1
    for text, words in zip(section['lines'], section['words']):
        hits = sum(1 for item in stems if _hits(item, words))
        if hits > best_hits:
            best, best_hits = text, hits
    if best is None:
        return ''
    if len(best) <= length:
        return best
    lower = normalize(best)
    candidates = [term for item in stems for term in (item,) + ALIASES.get(item, ())]
    positions = [lower.find(term) for term in candidates if lower.find(term) >= 0]
    start = max(0, min(positions) - length // 4) if positions else 0
    start = best.rfind(' ', 0, start) + 1 if start else 0
    text = best[start:start + length]
    if start + length < len(best):
        text = text[:text.rfind(' ')] + ' …'
    return ('… ' if start else '') + text


def search(question, sections, commands=()):
    """Results for a question, best first: dicts with kind ('help' or 'command'), title, where, score and
    section or command."""
    stems = question_stems(question)
    if not stems:
        return []
    results = []
    for section in sections:
        score, matched = _score(stems, section['title_words'], section['chapter_words'], section['words'])
        if score > 0:
            results.append({'kind': 'help', 'title': section['title'], 'where': section['chapter'],
                            'score': score, 'matched': matched, 'section': section})
    for command in commands:
        score, matched = _score(stems, words_of(command['label']), words_of(command['path']), [])
        # A command only fits when all words of the question are in its label or menu path.
        if score > 0 and matched == len(stems):
            results.append({'kind': 'command', 'title': command['label'], 'where': command['path'],
                            'score': score * 1.5, 'matched': matched, 'command': command})
    results.sort(key=lambda result: -result['score'])
    return results[:MAX_RESULTS]


class AskWindow(object):
    """Window 'Trixie fragen': question field, results (help sections and menu commands), preview.
    Enter or double-click shows the section in the help (show_help(number, stems)) or runs the command.
    trixie.say gets the best result; on_close() when the window goes away."""

    def __init__(self, parent, menubar, show_help, trixie=None, skip=(), on_close=None):
        self.menubar, self.skip, self.show_help, self.trixie, self.on_close = menubar, skip, show_help, trixie, on_close
        self.sections = help_sections()
        self.commands = menu_commands(menubar, skip)
        self.results = []
        self._speak_job = None
        window = self.window = tk.Toplevel(parent)
        apply_appearance(window)
        window.title(tr('Trixie fragen'))
        window.configure(background=C.APP_BG)
        window.minsize(460, 320)
        attach_dialog(window, parent)
        theme = self.theme = Theme(window)
        body = tk.Frame(window, background=C.APP_BG, padx=12, pady=12)
        body.pack(fill=tk.BOTH, expand=True)
        tk.Label(body, text=tr('Was möchtest du wissen? Ich suche in der Hilfe und in den Menüs.'),
                 background=C.APP_BG, foreground=C.INK, font=theme.font_text, anchor=tk.W).pack(fill=tk.X)
        self.query = tk.StringVar()
        entry = self.entry = ttk.Entry(body, textvariable=self.query, font=theme.font_text)
        entry.pack(fill=tk.X, pady=(6, 0))
        self.hint = tk.StringVar()
        tk.Label(body, textvariable=self.hint, background=C.APP_BG, foreground=C.MUTED, font=theme.font_axis,
                 anchor=tk.W).pack(fill=tk.X, pady=(4, 6))
        split = ttk.PanedWindow(body, orient=tk.VERTICAL)
        split.pack(fill=tk.BOTH, expand=True)
        frame = ttk.Frame(split)
        tree = self.tree = ttk.Treeview(frame, columns=('where',), show='tree', selectmode='browse', height=10)
        tree.column('#0', width=300, stretch=True)
        tree.column('where', width=240, stretch=True)
        tree.tag_configure('command', foreground=C.ACCENT_HOVER)
        tree.tag_configure('disabled', foreground=C.SUBTLE)
        scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        preview = self.preview = tk.Text(split, height=5, wrap=tk.WORD, borderwidth=0, highlightthickness=1,
                                         highlightbackground=C.LINE, highlightcolor=C.LINE, padx=10, pady=8,
                                         background=C.SURFACE, foreground=C.INK, font=theme.font_text,
                                         cursor='arrow', insertbackground=C.SURFACE)
        preview.tag_configure('found', background=C.ACCENT_SELECT)
        preview.tag_configure('title', font=theme.font_heading)
        preview.configure(state=tk.DISABLED)
        split.add(frame, weight=3)
        split.add(preview, weight=1)
        buttons = tk.Frame(body, background=C.APP_BG)
        buttons.pack(fill=tk.X, pady=(8, 0))
        self.open_button = ttk.Button(buttons, text=tr('In der Hilfe zeigen'), style='Accent.TButton',
                                      command=self.run)
        self.open_button.pack(side=tk.RIGHT)
        ttk.Button(buttons, text=tr('Schließen'), command=self.close).pack(side=tk.RIGHT, padx=(0, 8))
        self.query.trace_add('write', lambda *args: self.render())
        for sequence in ('<Down>', '<Up>', '<Next>', '<Prior>'):
            entry.bind(sequence, self.move)
        for widget in (entry, tree):
            widget.bind('<Return>', lambda event: self.run())
            widget.bind('<KP_Enter>', lambda event: self.run())
        tree.bind('<<TreeviewSelect>>', lambda event: self.show_preview())
        tree.bind('<Double-Button-1>', lambda event: self.run())
        window.bind('<Escape>', lambda event: self.close())
        window.protocol('WM_DELETE_WINDOW', self.close)
        self.render()
        self._place(parent)
        entry.focus_set()

    def _place(self, parent):
        window = self.window
        window.update_idletasks()
        top = parent.winfo_toplevel()
        width = max(window.winfo_reqwidth(), 620)
        x = top.winfo_rootx() + (top.winfo_width() - width) // 2
        y = top.winfo_rooty() + max(40, top.winfo_height() // 6)
        window.geometry('%dx%d+%d+%d' % (width, 460, max(0, x), max(0, y)))
        window.lift()
        window.focus_force()

    def ask(self, question):
        """Put a question into the field (and search)."""
        self.query.set(question)
        self.entry.icursor(tk.END)

    def render(self):
        tree = self.tree
        tree.delete(*tree.get_children())
        question = self.query.get()
        self.results = search(question, self.sections, self.commands)
        for number, result in enumerate(self.results):
            if result['kind'] == 'command':
                tags = ('command',) if result['command']['enabled'] else ('command', 'disabled')
                label = '▶ ' + result['title']
                where = tr('Menü') + SEPARATOR + result['where']
            else:
                tags = ()
                label = result['title']
                where = tr('Hilfe') + (SEPARATOR + result['where'] if result['where'] else '')
            tree.insert('', tk.END, iid=str(number), text=label, values=(where,), tags=tags)
        if self.results:
            tree.selection_set('0')
            tree.see('0')
            set_text(self.hint, 'Enter: anzeigen bzw. ausführen · Pfeiltasten: wählen · Esc: schließen')
        elif question_stems(question):
            set_text(self.hint, 'Dazu habe ich nichts gefunden.')
        else:
            set_text(self.hint, 'Zum Beispiel: „Wie nehme ich einen Trace auf?“')
        self.show_preview()
        self._schedule_speak()

    def _schedule_speak(self):
        if self._speak_job is not None:
            self.window.after_cancel(self._speak_job)
        self._speak_job = self.window.after(SPEAK_DELAY_MS, self._speak)

    def _speak(self):
        self._speak_job = None
        if self.trixie is None or not question_stems(self.query.get()):
            return
        if not self.results:
            self.trixie.say(tr('Dazu finde ich nichts. Frag mich mit anderen Worten!'))
        elif self.results[0]['kind'] == 'command':
            self.trixie.say(tr('Das geht über das Menü: %s') % (
                self.results[0]['where'] + SEPARATOR + self.results[0]['title']))
        else:
            self.trixie.say(tr('Schau mal in der Hilfe unter „%s“.') % self.results[0]['title'])

    def selected(self):
        selection = self.tree.selection()
        return self.results[int(selection[0])] if selection else None

    def show_preview(self):
        result = self.selected()
        preview = self.preview
        preview.configure(state=tk.NORMAL)
        preview.delete('1.0', tk.END)
        if result is None:
            self.open_button.state(['disabled'])
        elif result['kind'] == 'command':
            command = result['command']
            preview.insert(tk.END, result['where'] + SEPARATOR + result['title'], ('title',))
            if command['accelerator']:
                preview.insert(tk.END, '   ' + command['accelerator'])
            if not command['enabled']:
                preview.insert(tk.END, '\n' + tr('Zurzeit nicht verfügbar.'))
            self.open_button.configure(text=tr('Ausführen'))
            self.open_button.state(['!disabled'] if command['enabled'] else ['disabled'])
        else:
            stems = question_stems(self.query.get())
            preview.insert(tk.END, result['title'] + '\n', ('title',))
            preview.insert(tk.END, snippet(result['section'], stems))
            self._mark(preview, stems)
            self.open_button.configure(text=tr('In der Hilfe zeigen'))
            self.open_button.state(['!disabled'])
        preview.configure(state=tk.DISABLED)

    @staticmethod
    def _mark(text, stems):
        """Highlight the words of the question in a Text widget."""
        for item in [term for item in stems for term in (item,) + ALIASES.get(item, ())]:
            pattern = re.escape(item)
            for umlaut, plain in UMLAUTS:
                pattern = pattern.replace(plain, '(?:%s|%s)' % (plain, umlaut))
            start = '1.0'
            while True:
                count = tk.IntVar()
                position = text.search(pattern, start, tk.END, regexp=True, nocase=True, count=count)
                if not position or not count.get():
                    break
                end = '%s+%dc' % (position, count.get())
                text.tag_add('found', position, end)
                start = end

    def move(self, event):
        if not self.results:
            return 'break'
        selection = self.tree.selection()
        current = int(selection[0]) if selection else 0
        step = {'Down': 1, 'Up': -1, 'Next': 10, 'Prior': -10}.get(event.keysym, 0)
        target = min(max(current + step, 0), len(self.results) - 1)
        self.tree.selection_set(str(target))
        self.tree.see(str(target))
        return 'break'

    def run(self):
        result = self.selected()
        if result is None:
            return
        if result['kind'] == 'command':
            command = result['command']
            if not command['enabled']:
                set_text(self.hint, '„%s“ ist zurzeit nicht verfügbar.', command['label'])
                return
            menu, index = command['menu'], command['index']
            self.close()
            menu.after_idle(lambda: menu.invoke(index))
            return
        terms = [term for item in question_stems(self.query.get()) for term in (item,) + ALIASES.get(item, ())]
        self.show_help(result['section']['number'], terms)

    def language_changed(self):
        """Other README, other menu texts: search again."""
        self.sections = help_sections()
        self.commands = menu_commands(self.menubar, self.skip)
        self.render()

    def close(self):
        if self._speak_job is not None:
            try:
                self.window.after_cancel(self._speak_job)
            except tk.TclError:
                pass
            self._speak_job = None
        try:
            self.window.destroy()
        except tk.TclError:
            pass
        if self.on_close is not None:
            self.on_close()
