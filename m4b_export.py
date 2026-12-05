"""Write an AAC audiobook with chapter times derived from EPUB alignment."""
import re
import shutil
import subprocess

from media import _no_console, ffprobe


def chapter_marks(entries, duration_ms):
    marks = []
    for entry in entries:
        timings = entry['wordTimings']
        count = entry['epubWordCount']
        if not timings or len(timings) < min(12, count):
            continue
        start = timings[0][1]
        if 0 <= start < duration_ms and (not marks or start > marks[-1][0]):
            marks.append((start, entry['epubTitle']))
    if not marks:
        raise ValueError('No se encontraron comienzos de secciones alineados para crear los capítulos del M4B.')
    if marks[0][0] >= 1000:
        marks.insert(0, (0, 'Intro'))
    else:
        marks[0] = (0, marks[0][1])
    return marks


def encode_m4b(source, destination, entries, duration_ms):
    executable = shutil.which('ffmpeg')
    if not executable:
        raise RuntimeError('No se encontró ffmpeg.')
    marks = chapter_marks(entries, duration_ms)
    metadata = destination.with_suffix('.ffmetadata')
    lines = [';FFMETADATA1']
    for (start, title), (end, _) in zip(marks, marks[1:] + [(duration_ms, '')]):
        title = re.sub(r'([\\=;#])', r'\\\1', ' '.join(title.split()))
        lines.extend(('[CHAPTER]', 'TIMEBASE=1/1000', f'START={start}', f'END={end}', f'title={title}'))
    metadata.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    result = subprocess.run(
        [executable, '-nostdin', '-hide_banner', '-loglevel', 'error',
         '-i', str(source), '-f', 'ffmetadata', '-i', str(metadata),
         '-map', '0:a:0', '-map_metadata', '0', '-map_chapters', '1',
         '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', str(destination)],
        capture_output=True, text=True, encoding='utf-8', errors='replace', **_no_console())
    if result.returncode:
        raise RuntimeError('FFmpeg: ' + result.stderr.strip())
    probe = ffprobe(destination)
    actual = [round(float(chapter['start_time']) * 1000) for chapter in probe.get('chapters', [])]
    if actual != [start for start, _ in marks]:
        raise RuntimeError('Los capítulos del M4B no coinciden con los tiempos del EPUB.')
    if abs(round(float(probe['format']['duration']) * 1000) - duration_ms) > 500:
        raise RuntimeError('La duración del M4B difiere de la del MP3. No se publicó la sincronización.')
    return marks
