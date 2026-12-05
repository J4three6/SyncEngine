"""Bilingual desktop interface for full-book synchronization."""
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import locale
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText
import traceback

from devices import available_devices
from engine import generate, m4b_output_path, narration_label, output_path
from media import ffprobe
from pairing import pairs_for
from run_control import RunControl
from windows_file_drop import WindowsFileDrop


AUDIO_FORMATS = (".m4b", ".m4a", ".mp3", ".mp4", ".wav", ".flac", ".ogg", ".opus", ".aac", ".wma", ".aiff", ".aif")


TEXT = {
    'subtitle': ('Align an entire audiobook with its EPUB.', 'Alinea el audiolibro completo con su EPUB.'),
    'language': ('Language', 'Idioma'),
    'epub': ('EPUB files', 'Archivos EPUB'),
    'audio_file': ('Audio files', 'Archivos de audio'),
    'browse': ('Add files…', 'Añadir archivos…'),
    'pair_selected': ('Pair selected files', 'Vincular archivos seleccionados'),
    'drop_hint': ('Drop EPUBs and audio here to pair them by title.',
                  'Suelta archivos EPUB y de audio aquí para emparejarlos por título.'),
    'drop_busy': ('Wait until the queue stops before dropping files.',
                  'Espera a que termine o se cancele la cola para soltar archivos.'),
    'drop_ignored': ('Skipped unsupported input: {0}', 'Archivo omitido por formato: {0}'),
    'drop_error': ('File drop unavailable: {0}', 'No se pudo habilitar el arrastre de archivos: {0}'),
    'drag_hint': ('Drag across EPUB rows to select. Delete removes them. Drag an audio name to reassign it.',
                  'Arrastra en la columna EPUB para seleccionar. Supr quita la selección. Arrastra el nombre del audio para reasignarlo.'),
    'waiting_pair': ('Unpaired', 'Sin pareja'),
    'batch_error': ('The queue stopped unexpectedly. See the console.', 'La cola se detuvo por un error. Consulta la consola.'),
    'remove': ('Remove selection', 'Quitar selección'),
    'estimate': ('Estimated left', 'Restante estimado'),
    'elapsed': ('Elapsed', 'Tiempo real'),
    'remaining_total': ('Total estimated time left  {0}', 'Tiempo restante total estimado  {0}'),
    'device': ('Processing device (CPU or GPU)', 'Dispositivo de procesamiento (CPU o GPU)'),
    'detect': ('Detecting devices…', 'Detectando dispositivos…'),
    'no_device': ('No usable CPU or GPU detected. Open the console for details.',
                  'No se detectó una CPU o GPU utilizable. Abre la consola para ver los detalles.'),
    'start': ('Synchronize', 'Sincronizar'),
    'cancel': ('Cancel', 'Cancelar'),
    'compact': ('Compact view', 'Vista ultracompacta'),
    'restore': ('Restore window', 'Restaurar ventana'),
    'dark': ('Dark mode', 'Modo oscuro'),
    'pause': ('Pause', 'Pausar'),
    'resume': ('Resume', 'Reanudar'),
    'paused': ('Paused.', 'En pausa.'),
    'pausing': ('Pausing after the current operation…', 'Pausando al terminar la operación en curso…'),
    'show': ('Show console', 'Mostrar consola'),
    'hide': ('Hide console', 'Ocultar consola'),
    'ready': ('Select EPUB and audio files, then choose a device.',
              'Selecciona archivos EPUB y de audio, y elige un dispositivo.'),
    'selected_files': ('{0} files selected', '{0} archivos seleccionados'),
    'queue': ('{0} books ready · {1} files unpaired', '{0} libros listos · {1} archivos sin pareja'),
    'no_pairs': ('No clear matches. Select one EPUB and one audio row to pair them.',
                 'No hay coincidencias claras. Selecciona una fila de EPUB y otra de audio para vincularlas.'),
    'pair': ('{0} → {1}', '{0} → {1}'),
    'unpaired': ('Unpaired: {0}', 'Sin pareja: {0}'),
    'book': ('Book {0}/{1} · {2}', 'Libro {0}/{1} · {2}'),
    'book_done': ('{0} · finished in {1}', '{0} · completado en {1}'),
    'book_failed': ('{0} · failed after {1}', '{0} · falló después de {1}'),
    'book_skipped': ('{0} · skipped in {1} because a JSON already exists',
                     '{0} · omitido en {1} porque ya existe un JSON'),
    'book_cancelled': ('{0} · cancelled after {1}', '{0} · cancelado después de {1}'),
    'batch_done': ('Queue finished · {0} completed, {1} skipped, {2} failed · {3}',
                   'Cola finalizada · {0} completados, {1} omitidos, {2} con error · {3}'),
    'prepare': ('Reading the EPUB and audio metadata…', 'Leyendo los metadatos del EPUB y el audio…'),
    'model': ('Loading Whisper base…', 'Cargando Whisper base…'),
    'audio': ('Transcribing the audiobook…', 'Transcribiendo el audiolibro…'),
    'audio_detail': ('Audio: {0}/{1} s · {2} words recognized', 'Audio: {0}/{1} s · {2} palabras reconocidas'),
    'align': ('Aligning the full transcript with the EPUB…', 'Alineando la transcripción completa con el EPUB…'),
    'finalizing': ('Finishing...', 'Finalizando...'),
    'narration_name': ('Narration name (optional, applies to the batch)', 'Nombre de la narración (opcional, para todo el lote)'),
    'export_m4b': ('Create chapterized M4B from MP3', 'Crear M4B con capítulos a partir del MP3'),
    'm4b': ('Creating the M4B with EPUB chapters…', 'Creando el M4B con capítulos del EPUB…'),
    'm4b_saved': ('M4B saved to {0}', 'M4B guardado en {0}'),
    'save': ('Saving the synchronization JSON…', 'Guardando el JSON de sincronización…'),
    'done': ('Finished · {0:,} of {1:,} EPUB words aligned', 'Terminado · {0:,} de {1:,} palabras del EPUB alineadas'),
    'saved': ('Saved to {0}', 'Guardado en {0}'),
    'cancelling': ('Cancelling…', 'Cancelando…'),
    'cancelled': ('Cancelled.', 'Cancelado.'),
    'error': ('Synchronization failed. See the console for details.', 'Falló la sincronización. Consulta la consola.'),
    'exists': ('An export already exists. Rename it to run again.', 'Ya existe una exportación. Renómbrala para repetir el proceso.'),
    'estimating': ('Estimating…', 'Calculando…'),
    'files': ('All files', 'Todos los archivos'),
    'running_on': ('Processing on {0} ({1})', 'Procesando en {0} ({1})'),
}


def clock(elapsed):
    seconds = max(0, int(elapsed))
    return f'{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}'


class Application(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Read & Listen — Sync Engine 3')
        self.minsize(720, 490)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        system_language = locale.getlocale()[0] or ''
        self.language = tk.StringVar(value='Español' if system_language.lower().startswith(('es', 'spanish')) else 'English')
        self.paths = {kind: () for kind in ('epub', 'audio_file')}
        self.path_labels = {kind: tk.StringVar() for kind in self.paths}
        self.pairs = []
        self.unpaired = []
        self.unpaired_rows = {}
        self.manual_pairs = {}
        self.held_unpaired = set()
        self.audio_drag = None
        self.selection_anchor = ''
        self.drop_row = ''
        self.active_book = None
        self.book_number = self.batch_size = 0
        self.durations = []
        self.book_elapsed = {}
        self.rate = None
        self.sample_time = self.sample_audio = 0.0
        self.audio_started = None
        self.eta_timestamp = None
        self.active_remaining = None
        self.events = Queue()
        self.devices = []
        self.running = False
        self.console_visible = False
        self.compact_view = False
        self.dark_mode = tk.BooleanVar(value=False)
        self.styles = ttk.Style(self)
        self.light_theme = self.styles.theme_use()
        self.light_background = self.cget('background')
        popup = tk.Listbox(self)
        self.light_popup = {key: popup.cget(key.lower()) for key in
                            ('background', 'foreground', 'selectBackground', 'selectForeground')}
        popup.destroy()
        self.log_entries = []
        self.status = ('detect', ())
        self.percent = tk.DoubleVar()
        self.export_m4b = tk.BooleanVar(value=False)
        self.narration_name = tk.StringVar()
        self.labels = {}

        self.form = form = ttk.Frame(self, padding=18)
        form.grid(sticky='nsew')
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text='Sync Engine 3', font=('Segoe UI', 21, 'bold')).grid(row=0, column=0, columnspan=2, sticky='w')
        language_bar = ttk.Frame(form)
        language_bar.grid(row=0, column=2, sticky='e')
        self.labels['language'] = ttk.Label(language_bar)
        self.labels['language'].pack(side='left', padx=(0, 6))
        language = ttk.Combobox(language_bar, textvariable=self.language, values=('English', 'Español'),
                                state='readonly', width=10)
        language.pack(side='left')
        language.bind('<<ComboboxSelected>>', lambda _: self.translate())
        self.labels['subtitle'] = ttk.Label(form)
        self.labels['subtitle'].grid(row=1, column=0, columnspan=3, sticky='w', pady=(2, 14))
        self.browse_buttons = {}
        for row, kind in enumerate(self.paths, 2):
            self.labels[kind] = ttk.Label(form)
            self.labels[kind].grid(row=row, column=0, sticky='w', padx=(0, 10))
            ttk.Entry(form, textvariable=self.path_labels[kind], state='readonly').grid(row=row, column=1, sticky='ew', pady=4)
            button = ttk.Button(form, command=lambda k=kind: self.browse(k))
            button.grid(row=row, column=2, sticky='w', padx=(8, 0))
            self.browse_buttons[kind] = button
        self.labels['drop_hint'] = ttk.Label(form, wraplength=650)
        self.labels['drop_hint'].grid(row=4, column=0, columnspan=3, sticky='w', pady=(2, 2))
        self.labels['device'] = ttk.Label(form)
        self.labels['device'].grid(row=5, column=0, columnspan=3, sticky='w', pady=(10, 2))
        self.device = ttk.Combobox(form, state='disabled')
        self.device.grid(row=6, column=0, columnspan=3, sticky='ew')
        queue_frame = ttk.Frame(form)
        queue_frame.grid(row=7, column=0, columnspan=3, sticky='nsew', pady=(12, 0))
        queue_frame.columnconfigure(0, weight=1)
        queue_frame.rowconfigure(0, weight=1)
        form.rowconfigure(7, weight=1)
        self.queue_view = ttk.Treeview(queue_frame, columns=('epub', 'audio_file', 'estimate', 'elapsed'),
                                       show='headings', selectmode='extended', height=6)
        for column, width in [('epub', 220), ('audio_file', 220), ('estimate', 115), ('elapsed', 90)]:
            self.queue_view.column(column, width=width, stretch=column in ('epub', 'audio_file'))
        self.queue_view.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(queue_frame, orient='vertical', command=self.queue_view.yview)
        scrollbar.grid(row=0, column=1, sticky='ns')
        self.queue_view.configure(yscrollcommand=scrollbar.set)
        self.queue_view.bind('<<TreeviewSelect>>', lambda _: self.update_remove())
        self.queue_view.bind('<ButtonPress-1>', self.begin_audio_drag, add='+')
        self.queue_view.bind('<B1-Motion>', self.move_audio_drag, add='+')
        self.queue_view.bind('<ButtonRelease-1>', self.end_audio_drag, add='+')
        self.queue_view.bind('<Delete>', self.delete_selection)
        self.queue_view.tag_configure('drop_target', background='#bfdded', foreground='#13232d')
        queue_actions = ttk.Frame(queue_frame)
        queue_actions.grid(row=1, column=0, sticky='e', pady=(4, 0))
        self.labels['remove'] = ttk.Button(queue_actions, command=self.remove_selected, state='disabled')
        self.labels['remove'].pack(side='right')
        self.labels['pair_selected'] = ttk.Button(queue_actions, command=self.pair_selected, state='disabled')
        self.labels['pair_selected'].pack(side='right', padx=(0, 6))
        self.labels['drag_hint'] = ttk.Label(queue_frame, wraplength=660)
        self.labels['drag_hint'].grid(row=2, column=0, sticky='w', pady=(3, 0))
        ttk.Progressbar(form, variable=self.percent, maximum=100).grid(row=8, column=0, columnspan=3, sticky='ew', pady=(12, 4))
        self.status_label = ttk.Label(form, wraplength=515)
        self.status_label.grid(row=9, column=0, columnspan=3, sticky='w')
        self.eta_label = ttk.Label(form)
        self.eta_label.grid(row=10, column=0, columnspan=3, sticky='w', pady=(2, 8))
        actions = ttk.Frame(form)
        self.labels['narration_name'] = ttk.Label(form)
        self.labels['narration_name'].grid(row=11, column=0, sticky='w', padx=(0, 10))
        self.narration_entry = ttk.Entry(form, textvariable=self.narration_name)
        self.narration_entry.grid(row=11, column=1, columnspan=2, sticky='ew', pady=(0, 6))
        self.labels['export_m4b'] = ttk.Checkbutton(form, variable=self.export_m4b)
        self.labels['export_m4b'].grid(row=12, column=0, columnspan=3, sticky='w', pady=(0, 8))
        actions.grid(row=13, column=0, columnspan=3, sticky='ew')
        self.labels['start'] = ttk.Button(actions, command=self.start, state='disabled')
        self.labels['start'].pack(side='left')
        self.labels['cancel'] = ttk.Button(actions, command=self.cancel, state='disabled')
        self.labels['cancel'].pack(side='left', padx=6)
        self.pause_button = ttk.Button(actions, command=self.toggle_pause, state='disabled')
        self.pause_button.pack(side='left')
        self.console_button = ttk.Button(actions, command=self.toggle_console)
        self.console_button.pack(side='right')
        self.console = ScrolledText(self, height=11, wrap='word', state='disabled', font=('Consolas', 9))
        self.light_console = {key: self.console.cget(key) for key in
                              ('background', 'foreground', 'insertbackground', 'selectbackground', 'selectforeground')}
        self.labels['dark'] = ttk.Checkbutton(form, variable=self.dark_mode, command=self.apply_theme)
        self.labels['dark'].grid(row=12, column=2, sticky='e', pady=(0, 8))
        self.labels['compact'] = ttk.Button(actions, command=self.toggle_compact, state='disabled')
        self.labels['compact'].pack(side='left', padx=6)

        self.mini = ttk.Frame(self, padding=10)
        self.mini.columnconfigure(0, weight=1)
        self.mini_status = ttk.Label(self.mini, wraplength=410)
        self.mini_status.grid(row=0, column=0, sticky='w')
        ttk.Progressbar(self.mini, variable=self.percent, maximum=100).grid(
            row=1, column=0, sticky='ew', pady=(5, 3))
        self.mini_eta = ttk.Label(self.mini)
        self.mini_eta.grid(row=2, column=0, sticky='w')
        mini_actions = ttk.Frame(self.mini)
        mini_actions.grid(row=3, column=0, sticky='ew', pady=(6, 0))
        self.mini_pause = ttk.Button(mini_actions, command=self.toggle_pause, state='disabled')
        self.mini_pause.pack(side='left')
        self.mini_cancel = ttk.Button(mini_actions, command=self.cancel, state='disabled')
        self.mini_cancel.pack(side='left', padx=4)
        self.labels['restore'] = ttk.Button(mini_actions, command=self.toggle_compact)
        self.labels['restore'].pack(side='right')
        self.translate()
        self.after(100, self.poll)
        self.after_idle(self.enable_file_drop)
        Thread(target=self.detect, daemon=True).start()

    def text(self, key, *args):
        return TEXT[key][self.language.get() == 'Español'].format(*args)

    def translate(self):
        for key, label in self.labels.items():
            label.configure(text=self.text(key))
        for button in self.browse_buttons.values():
            button.configure(text=self.text('browse'))
        self.console_button.configure(text=self.text('hide' if self.console_visible else 'show'))
        for column in ('epub', 'audio_file', 'estimate', 'elapsed'):
            self.queue_view.heading(column, text=self.text(column))
        for row in self.unpaired_rows:
            self.queue_view.set(row, 'estimate', self.text('waiting_pair'))
        self.update_path_labels()
        self.refresh_status()
        if self.console_visible:
            self.refresh_console()

    def detect(self):
        try:
            self.events.put(('devices', available_devices()))
        except Exception:
            self.events.put(('devices', ([], [traceback.format_exc()])))

    def enable_file_drop(self):
        try:
            self.file_drop = WindowsFileDrop(
                self, lambda paths: self.events.put(('file_drop', paths)),
                lambda error: self.events.put(('file_drop_error', error)))
        except (OSError, RuntimeError) as exc:
            self.labels['drop_hint'].grid_remove()
            self.log('drop_error', str(exc))

    def browse(self, kind):
        types = [('EPUB', '*.epub')] if kind == 'epub' else [
            (self.text('audio_file'), ' '.join('*' + suffix for suffix in AUDIO_FORMATS))]
        paths = filedialog.askopenfilenames(parent=self, title=self.text(kind),
                                            filetypes=[*types, (self.text('files'), '*.*')])
        if paths:
            self.add_files({kind: paths})

    def add_files(self, grouped):
        for kind, paths in grouped.items():
            candidates = (*self.paths[kind], *(Path(path).resolve() for path in paths))
            self.paths[kind] = tuple(dict.fromkeys(candidates))
        if grouped:
            self.rebuild_queue()

    def add_dropped_files(self, paths):
        if self.running:
            self.log('drop_busy')
            if not self.console_visible:
                self.toggle_console()
            return
        grouped = {}
        ignored = []
        for value in paths:
            path = Path(value)
            suffix = path.suffix.lower()
            if path.is_file() and suffix == '.epub':
                grouped.setdefault('epub', []).append(path)
            elif path.is_file() and suffix in AUDIO_FORMATS:
                grouped.setdefault('audio_file', []).append(path)
            else:
                ignored.append(path.name)
        self.add_files(grouped)
        for name in ignored:
            self.log('drop_ignored', name)
        if ignored and not self.console_visible:
            self.toggle_console()

    def rebuild_queue(self):
        self.update_path_labels()
        manual_audios = set(self.manual_pairs.values())
        epubs = [path for path in self.paths['epub'] if path not in self.manual_pairs and path not in self.held_unpaired]
        audios = [path for path in self.paths['audio_file'] if path not in manual_audios and path not in self.held_unpaired]
        automatic, _, _ = pairs_for(epubs, audios, allow_single_override=not (self.manual_pairs or self.held_unpaired))
        paired = dict(automatic) | self.manual_pairs
        paired_audios = set(paired.values())
        self.pairs = [(epub, paired[epub]) for epub in self.paths['epub'] if epub in paired]
        epubs = [path for path in self.paths['epub'] if path not in paired]
        audios = [path for path in self.paths['audio_file'] if path not in paired_audios]
        self.unpaired = epubs + audios
        self.unpaired_rows.clear()
        self.durations = []
        self.book_elapsed.clear()
        self.queue_view.delete(*self.queue_view.get_children())
        for index, (epub, audio) in enumerate(self.pairs):
            self.queue_view.insert('', 'end', iid=str(index), values=(epub.name, audio.name, '—', '—'))
        for kind, paths in [('epub', epubs), ('audio_file', audios)]:
            for index, path in enumerate(paths):
                row = f'{kind}:{index}'
                self.unpaired_rows[row] = (kind, path)
                names = (path.name, '') if kind == 'epub' else ('', path.name)
                self.queue_view.insert('', 'end', iid=row, values=(*names, self.text('waiting_pair'), '—'))
        if all(self.paths.values()):
            self.status = ('queue', (len(self.pairs), len(self.unpaired))) if self.pairs else ('no_pairs', ())
            self.log_queue()
            if self.unpaired and not self.console_visible:
                self.toggle_console()
        else:
            self.status = ('ready', ())
        self.percent.set(0)
        self.update_buttons()

    def selected_unpaired(self):
        rows = self.queue_view.selection()
        if len(rows) == 2 and all(row in self.unpaired_rows for row in rows):
            selected = dict(self.unpaired_rows[row] for row in rows)
            if len(selected) == 2:
                return selected
        return None

    def update_remove(self):
        enabled = not self.running and bool(self.queue_view.selection())
        self.labels['remove'].configure(state='normal' if enabled else 'disabled')
        can_pair = not self.running and self.selected_unpaired() is not None
        self.labels['pair_selected'].configure(state='normal' if can_pair else 'disabled')

    def pair_selected(self):
        selected = self.selected_unpaired()
        if not self.running and selected:
            self.link_pair(selected['epub'], selected['audio_file'])

    def link_pair(self, epub, audio):
        displaced = dict(self.pairs).get(epub)
        if displaced == audio:
            return
        previous_epub = next((book for book, recording in self.pairs if recording == audio), None)
        self.held_unpaired.difference_update((epub, audio))
        if previous_epub is not None:
            self.manual_pairs.pop(previous_epub, None)
            if displaced is not None:
                self.manual_pairs[previous_epub] = displaced
            else:
                self.held_unpaired.add(previous_epub)
        elif displaced is not None:
            self.held_unpaired.add(displaced)
        self.manual_pairs[epub] = audio
        self.rebuild_queue()

    def queue_file(self, row, kind):
        if row.isdecimal():
            return self.pairs[int(row)][0 if kind == 'epub' else 1]
        entry = self.unpaired_rows.get(row)
        return entry[1] if entry and entry[0] == kind else None

    def begin_audio_drag(self, event):
        self.clear_audio_drag()
        if self.running or event.state & 0x0005:
            return
        row = self.queue_view.identify_row(event.y)
        audio = self.queue_file(row, 'audio_file')
        if audio is not None and self.queue_view.identify_column(event.x) == '#2':
            self.audio_drag = (audio, row, event.x, event.y)
        else:
            self.selection_anchor = row

    def move_audio_drag(self, event):
        if self.running:
            return
        if self.audio_drag is None:
            if self.selection_anchor:
                self.scroll_drag(event.y)
                row = self.queue_view.identify_row(event.y)
                if row:
                    rows = self.queue_view.get_children()
                    start, end = sorted((rows.index(self.selection_anchor), rows.index(row)))
                    self.queue_view.selection_set(rows[start:end + 1])
                return 'break'
            return
        _, source, start_x, start_y = self.audio_drag
        if not self.drop_row and max(abs(event.x - start_x), abs(event.y - start_y)) < 5:
            return
        self.scroll_drag(event.y)
        row = self.queue_view.identify_row(event.y)
        self.mark_drop_row(row if row != source and self.queue_file(row, 'epub') is not None else '')
        self.queue_view.configure(cursor='crosshair')
        return 'break'

    def scroll_drag(self, y):
        if y < 26:
            self.queue_view.yview_scroll(-1, 'units')
        elif y > self.queue_view.winfo_height() - 18:
            self.queue_view.yview_scroll(1, 'units')

    def mark_drop_row(self, row):
        if row == self.drop_row:
            return
        if self.drop_row and self.queue_view.exists(self.drop_row):
            self.queue_view.item(self.drop_row, tags=())
        self.drop_row = row
        if row:
            self.queue_view.item(row, tags=('drop_target',))

    def clear_audio_drag(self):
        self.audio_drag = None
        self.selection_anchor = ''
        self.mark_drop_row('')
        self.queue_view.configure(cursor='')

    def end_audio_drag(self, event):
        self.selection_anchor = ''
        if self.audio_drag is None:
            return
        audio, _, _, _ = self.audio_drag
        row = self.queue_view.identify_row(event.y)
        target = self.queue_file(row, 'epub') if row == self.drop_row else None
        self.clear_audio_drag()
        if target and not self.running:
            self.link_pair(target, audio)
            return 'break'

    def delete_selection(self, _event):
        self.remove_selected()
        return 'break'

    def remove_selected(self):
        selection = self.queue_view.selection()
        if self.running or not selection:
            return
        removed = {kind: set() for kind in self.paths}
        for row in selection:
            if row in self.unpaired_rows:
                kind, file = self.unpaired_rows[row]
                removed[kind].add(file)
            else:
                epub, audio = self.pairs[int(row)]
                self.manual_pairs.pop(epub, None)
                removed['epub'].add(epub)
                removed['audio_file'].add(audio)
        for kind, files in removed.items():
            self.held_unpaired.difference_update(files)
            self.paths[kind] = tuple(path for path in self.paths[kind] if path not in files)
        self.clear_audio_drag()
        self.rebuild_queue()

    def update_path_labels(self):
        for kind, paths in self.paths.items():
            label = paths[0].name if len(paths) == 1 else self.text('selected_files', len(paths)) if paths else ''
            self.path_labels[kind].set(label)

    def log_queue(self):
        for epub, audio in self.pairs:
            self.log('pair', epub.name, audio.name)
        for path in self.unpaired:
            self.log('unpaired', path.name)

    def update_buttons(self):
        can_start = self.devices and self.pairs and not self.running
        self.labels['start'].configure(state='normal' if can_start else 'disabled')
        self.update_remove()
        can_control = self.running and not self.cancel_event.is_set()
        self.labels['cancel'].configure(state='normal' if can_control else 'disabled')
        self.pause_button.configure(state='normal' if can_control else 'disabled')
        self.mini_pause.configure(state='normal' if can_control else 'disabled')
        self.mini_cancel.configure(state='normal' if can_control else 'disabled')
        self.labels['compact'].configure(state='normal' if self.running else 'disabled')
        self.device.configure(state='readonly' if self.devices and not self.running else 'disabled')
        self.labels['export_m4b'].configure(state='disabled' if self.running else 'normal')
        self.narration_entry.configure(state='disabled' if self.running else 'normal')
        for button in self.browse_buttons.values():
            button.configure(state='disabled' if self.running else 'normal')

    def start(self):
        index = self.device.current()
        if self.running or index < 0 or not self.pairs:
            return
        device = self.devices[index]
        self.batch_size = len(self.pairs)
        self.book_number = 0
        self.active_book = None
        self.running = True
        self.cancel_event = RunControl()
        self.durations = []
        self.book_elapsed.clear()
        self.rate = None
        self.sample_time = self.sample_audio = 0.0
        self.audio_started = self.active_remaining = self.eta_timestamp = None
        self.percent.set(0)
        self.status = ('prepare', ())
        self.log('running_on', device.label, device.compute_type)
        self.log_queue()
        if self.batch_size > 1 and not self.console_visible:
            self.toggle_console()
        self.update_buttons()
        self.refresh_status()
        Thread(target=self.run_batch,
               args=(tuple(self.pairs), device, self.cancel_event, self.export_m4b.get(), self.narration_name.get()), daemon=True).start()

    def run_batch(self, pairs, device, cancel_event, export_m4b=False, narration_name=''):
        try:
            self.process_batch(pairs, device, cancel_event, export_m4b, narration_name)
        except Exception:
            self.events.put(('batch_error', traceback.format_exc()))

    def process_batch(self, pairs, device, cancel_event, export_m4b, narration_name=''):
        now = cancel_event.now
        counts = {'book_done': 0, 'book_skipped': 0, 'book_failed': 0}
        started = now()
        durations = []
        for epub, audio in pairs:
            cancel_event.checkpoint()
            if cancel_event.is_set():
                break
            try:
                metadata = ffprobe(audio)
                label = narration_label(metadata, narration_name)
                duration = 0 if output_path(epub, label).exists() else float(metadata['format']['duration'])
                durations.append(duration if duration >= 0 and duration < float('inf') else None)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                # Let generate report file-specific diagnostics without stopping the queue.
                durations.append(None)
        self.events.put(('durations', durations))
        for number, (epub, audio) in enumerate(pairs, 1):
            cancel_event.checkpoint()
            if cancel_event.is_set():
                break
            book_start = now()
            self.events.put(('book', (number, epub.name)))
            output = diagnostic = None
            try:
                output = generate(epub, audio, device=device, cancel_event=cancel_event,
                                  pause_checkpoint=cancel_event.checkpoint, export_m4b=export_m4b,
                                  narration_name=narration_name,
                                  progress=lambda *event: self.events.put(('progress', (now(), *event))))
                outcome = 'book_done' if output is not None else 'book_cancelled'
            except FileExistsError as error:
                outcome, diagnostic = 'book_skipped', str(error)
            except Exception:
                outcome, diagnostic = 'book_failed', traceback.format_exc()
            if outcome in counts:
                counts[outcome] += 1
            if output and export_m4b and audio.suffix.lower() == '.mp3':
                self.events.put(('m4b_saved', m4b_output_path(epub, narration_label(ffprobe(audio), narration_name))))
            self.events.put(('book_result', (outcome, epub.name, clock(now() - book_start),
                                            output, diagnostic)))
        self.events.put(('finished', (cancel_event.is_set(), tuple(counts.values()), clock(now() - started))))

    def toggle_pause(self):
        if self.running:
            self.cancel_event.toggle_pause()
            self.refresh_status()

    def cancel(self):
        self.cancel_event.set()
        self.update_buttons()
        self.status = ('cancelling', ())
        self.refresh_status()

    def toggle_compact(self):
        if not self.compact_view and not self.running:
            return
        self.compact_view = not self.compact_view
        if self.compact_view:
            self.full_geometry = self.geometry()
            self.full_window_state = self.state()
            if self.full_window_state == 'zoomed':
                self.state('normal')
                self.full_geometry = self.geometry()
            self.form.grid_remove()
            self.console.grid_remove()
            self.mini.grid(row=0, column=0, sticky='ew')
            self.minsize(440, 166)
            self.geometry('440x166')
        else:
            self.mini.grid_remove()
            self.form.grid()
            if self.console_visible:
                self.console.grid(row=1, column=0, padx=18, pady=(0, 18), sticky='nsew')
            self.minsize(720, 490)
            self.geometry(self.full_geometry)
            if self.full_window_state == 'zoomed':
                self.state('zoomed')
        self.refresh_status()

    def apply_theme(self):
        if not self.dark_mode.get():
            self.styles.theme_use(self.light_theme)
            self.configure(background=self.light_background)
            self.console.configure(**self.light_console)
            for option, color in self.light_popup.items():
                self.option_add('*TCombobox*Listbox.' + option, color)
            self.queue_view.tag_configure('drop_target', background='#bfdded', foreground='#13232d')
            return

        self.styles.theme_use('clam')
        bg, surface, fg, muted, accent = '#171b23', '#252d3a', '#eef2f7', '#aab5c5', '#346992'
        self.configure(background=bg)
        self.styles.configure('.', background=bg, foreground=fg, bordercolor=surface,
                              lightcolor=surface, darkcolor=surface, troughcolor=surface)
        for name in ('TButton', 'Treeview.Heading', 'Vertical.TScrollbar'):
            self.styles.configure(name, background=surface, foreground=fg, arrowcolor=fg)
            self.styles.map(name, background=[('active', '#354255')], foreground=[('disabled', muted)])
        self.styles.configure('TCheckbutton', indicatorbackground=surface, indicatorforeground=fg)
        self.styles.map('TCheckbutton', indicatorbackground=[('selected', accent)],
                        background=[('active', bg)], foreground=[('disabled', muted)])
        for name in ('TEntry', 'TCombobox', 'Treeview'):
            self.styles.configure(name, fieldbackground=surface, background=surface, foreground=fg,
                                  insertcolor=fg, arrowcolor=fg)
            self.styles.map(name, fieldbackground=[('readonly', surface), ('disabled', surface)],
                            foreground=[('disabled', muted), ('selected', fg)],
                            background=[('selected', accent)])
        self.styles.configure('Horizontal.TProgressbar', background='#69b9ed', troughcolor=surface)
        self.option_add('*TCombobox*Listbox.background', surface)
        self.option_add('*TCombobox*Listbox.foreground', fg)
        self.option_add('*TCombobox*Listbox.selectBackground', accent)
        self.option_add('*TCombobox*Listbox.selectForeground', fg)
        self.console.configure(background='#11161e', foreground=fg, insertbackground=fg,
                               selectbackground=accent, selectforeground=fg)
        self.queue_view.tag_configure('drop_target', background=accent, foreground=fg)

    def toggle_console(self):
        self.console_visible = not self.console_visible
        if self.console_visible:
            if not self.compact_view:
                self.console.grid(row=1, column=0, padx=18, pady=(0, 18), sticky='nsew')
            self.refresh_console()
        else:
            self.console.grid_remove()
        self.console_button.configure(text=self.text('hide' if self.console_visible else 'show'))

    def log(self, key, *args):
        self.log_entries.append((datetime.now().strftime('%H:%M:%S'), key, args))
        if self.console_visible:
            stamp, key, args = self.log_entries[-1]
            line = self.text(key, *args) if key else args[0]
            self.console.configure(state='normal')
            self.console.insert('end', f'[{stamp}] {line}\n')
            self.console.see('end')
            self.console.configure(state='disabled')

    def refresh_console(self):
        content = '\n'.join(f'[{stamp}] {self.text(key, *args) if key else args[0]}'
                            for stamp, key, args in self.log_entries)
        self.console.configure(state='normal')
        self.console.delete('1.0', 'end')
        self.console.insert('1.0', content + '\n' if content else '')
        self.console.see('end')
        self.console.configure(state='disabled')

    def refresh_status(self):
        key, args = self.status
        pause_state = self.cancel_event.pause_state if self.running else None
        pause_label = self.text('resume' if pause_state else 'pause')
        self.pause_button.configure(text=pause_label)
        self.mini_pause.configure(text=pause_label)
        self.mini_cancel.configure(text=self.text('cancel'))
        if pause_state:
            key, args = pause_state, ()
        percentage = f'{self.percent.get():.1f}% · ' if self.running or key == 'batch_done' else ''
        book = self.text('book', self.book_number, self.batch_size, self.active_book) + '\n' if self.running and self.active_book else ''
        status = book + percentage + self.text(key, *args)
        self.status_label.configure(text=status)
        self.mini_status.configure(text=status)
        estimates = self.refresh_queue_times()
        pending = [value for index, value in enumerate(estimates) if index not in self.book_elapsed]
        if self.running and pending:
            total = clock(sum(pending)) if all(value is not None for value in pending) else self.text('estimating')
        else:
            total = '—'
        eta = self.text('remaining_total', total)
        self.eta_label.configure(text=eta)
        self.mini_eta.configure(text=eta)

    def refresh_queue_times(self):
        estimates = []
        for index in range(len(self.pairs)):
            elapsed = self.book_elapsed.get(index)
            estimate = None
            finalizing = self.running and elapsed is None and index == self.book_number - 1 and self.rate is not None and self.status[0] in ('align', 'save', 'm4b')
            if finalizing:
                estimate = 0
            elif self.running and elapsed is None and index < len(self.durations):
                duration = self.durations[index]
                if duration == 0:
                    estimate = 0
                elif index == self.book_number - 1 and self.active_remaining is not None:
                    estimate = max(0, self.active_remaining - (self.cancel_event.now() - self.eta_timestamp))
                elif duration is not None and self.rate is not None:
                    estimate = duration * self.rate
            estimates.append(estimate)
            pending = self.running and elapsed is None
            label = self.text('finalizing') if finalizing else (
                clock(estimate) if estimate is not None else self.text('estimating') if pending else '—'
            )
            row = str(index)
            if self.queue_view.set(row, 'estimate') != label:
                self.queue_view.set(row, 'estimate', label)
            if self.queue_view.set(row, 'elapsed') != (elapsed or '—'):
                self.queue_view.set(row, 'elapsed', elapsed or '—')
        return estimates

    def handle_progress(self, timestamp, stage, completed, total, *detail):
        if total:
            books_done = self.book_number - 1 + completed / total
            self.percent.set(100 * books_done / self.batch_size)
        if stage == 'audio' and not detail:
            self.audio_started = timestamp
        elif stage == 'audio' and detail and self.audio_started is not None:
            processed, duration, _ = detail
            seconds = self.sample_time + timestamp - self.audio_started
            audio = self.sample_audio + processed
            if audio > 0:
                self.rate = seconds / audio
                self.active_remaining = self.rate * max(0, duration - processed)
                self.eta_timestamp = timestamp
                if processed >= duration:
                    self.sample_time, self.sample_audio = seconds, audio
                    self.audio_started = None
        elif stage in ('align', 'save', 'm4b'):
            self.active_remaining = None
            self.eta_timestamp = None
        key = 'audio_detail' if stage == 'audio' and detail else stage
        self.log(key, *detail)
        if not self.cancel_event.is_set():
            self.status = (key, detail)

    def poll(self):
        try:
            for _ in range(50):
                try:
                    event, payload = self.events.get_nowait()
                except Empty:
                    break
                try:
                    self.handle_event(event, payload)
                except Exception:
                    self.log(None, traceback.format_exc())
            self.refresh_status()
        finally:
            self.after(150, self.poll)

    def handle_event(self, event, payload):
        if event == 'devices':
            self.devices, notes = payload
            self.device.configure(values=[item.label for item in self.devices])
            if self.devices:
                self.update_buttons()
                self.device.current(next((i for i, item in enumerate(self.devices) if item.kind == 'cuda'), 0))
            self.status = ('ready' if self.devices else 'no_device', ())
            for note in notes:
                self.log(None, note)
        elif event == 'file_drop':
            self.add_dropped_files(payload)
        elif event == 'file_drop_error':
            self.log('drop_error', payload)
        elif event == 'durations':
            self.durations = payload
        elif event == 'book':
            self.book_number, self.active_book = payload
            self.audio_started = self.active_remaining = self.eta_timestamp = None
            self.status = ('prepare', ()) if not self.cancel_event.is_set() else ('cancelling', ())
            self.log('book', self.book_number, self.batch_size, self.active_book)
        elif event == 'progress':
            self.handle_progress(*payload)
        elif event == 'm4b_saved':
            self.log('m4b_saved', payload)
        elif event == 'book_result':
            outcome, name, elapsed, output, diagnostic = payload
            self.book_elapsed[self.book_number - 1] = elapsed
            self.log(outcome, name, elapsed)
            if output:
                self.log('saved', output)
            if diagnostic:
                self.log(None, diagnostic)
            if outcome != 'book_cancelled':
                self.percent.set(100 * self.book_number / self.batch_size)
        elif event == 'finished':
            cancelled, counts, elapsed = payload
            self.running = False
            if not cancelled:
                self.percent.set(100)
            self.status = ('cancelled', ()) if cancelled else ('batch_done', (*counts, elapsed))
            self.update_buttons()
            key, args = self.status
            self.log(key, *args)
            if not self.console_visible:
                self.toggle_console()
        elif event == 'batch_error':
            self.running = False
            self.status = ('batch_error', ())
            self.update_buttons()
            self.log(None, payload)
            if not self.console_visible:
                self.toggle_console()


if __name__ == '__main__':
    Application().mainloop()
