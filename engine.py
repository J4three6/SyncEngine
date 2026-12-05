"""Full-audiobook EPUB synchronization with absolute word timestamps."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from math import ceil
import os
from pathlib import Path
import re
import tempfile

from alignment import align_words
from m4b_export import encode_m4b
from media import (
    audio_chapters, audio_clip, configure_cuda_dlls, epub_chapters, ffprobe,
    fingerprint, normalize, recognize,
)

CHUNK_SECONDS = 60
CHUNK_CONTEXT = 3


class SyncCancelled(Exception):
    """The user stopped the run."""


def narration_label(metadata, custom=''):
    tags = {key.lower(): value for key, value in metadata.get('format', {}).get('tags', {}).items()}
    return (custom.strip() or tags.get('narrator') or tags.get('performer') or '').strip()[:120]


def narration_slug(label):
    return re.sub(r'[^\w]+', '-', label, flags=re.UNICODE).strip('-_')[:80].rstrip('-')


def output_path(epub_path, label=''):
    path = Path(epub_path)
    slug = narration_slug(label)
    suffix = f'.sync-v2-{slug}.json' if slug else '.sync-v2.json'
    return path.with_suffix(suffix)


def m4b_output_path(epub_path, label=''):
    path = Path(epub_path)
    slug = narration_slug(label)
    return path.with_name(f'{path.stem} - {slug}.m4b') if slug else path.with_suffix('.m4b')


def transcribe_full(model, audio, duration, language, scratch, check, on_chunk):
    """Each minute owns its words; extra context protects both cut edges."""
    transcript = []
    clip = scratch / 'chunk.wav'

    def decode(start, end, context):
        check()
        left, right = max(0, start - context), min(duration, end + context)
        audio_clip(audio, left, right - left, clip)
        check()
        words = []
        for word in recognize(model, clip, language):
            first = max(0, left + word['start'])
            last = min(duration, left + word['end'])
            if first < last and start <= (first + last) / 2 < end:
                words.append({**word, 'start': first, 'end': last})
        return words

    for seconds in range(0, ceil(duration), CHUNK_SECONDS):
        end = min(duration, seconds + CHUNK_SECONDS)
        words = decode(seconds, end, CHUNK_CONTEXT)
        # Music and introductions can cause Whisper to skip a spoken passage.
        # Retry long gaps in smaller windows without replacing words already found.
        cursor = seconds
        recovered = []
        for first, last in [(w['start'], w['end']) for w in words] + [(end, end)]:
            if first - cursor >= 8:
                gap_start = cursor
                while gap_start < first:
                    gap_end = min(first, gap_start + 8)
                    recovered.extend(decode(gap_start, gap_end, 2))
                    gap_start = gap_end
            cursor = max(cursor, last)
        for word in sorted(words + recovered, key=lambda item: item['start']):
            start, stop = word['start'], word['end']
            if transcript and start < transcript[-1]['start']:
                start = transcript[-1]['start']
                if stop <= start:
                    continue
            if (transcript and word['normalized'] == transcript[-1]['normalized']
                    and min(stop, transcript[-1]['end']) - start >= .5 * (stop - start)):
                continue
            transcript.append({**word, 'start': start, 'end': stop})
        on_chunk(end, len(transcript))
    return transcript


def studio_anchors(chapter, timings, manual, cap=120):
    """Expose a bounded set of exact word starts to existing Studio versions."""
    if not timings:
        return []
    step = max(1, ceil(len(timings) / (cap - 2)))
    selected = {row[0]: row for row in timings[::step]}
    selected[timings[-1][0]] = timings[-1]
    if manual:
        selected[manual['wordIndex']] = next(row for row in timings if row[0] == manual['wordIndex'])
    anchors = []
    for index, start, _ in sorted(selected.values()):
        confirmed = manual is not None and index == manual['wordIndex']
        text = chapter['words'][index]['text']
        anchors.append({'wordStart': index, 'wordEnd': index + 1,
                        'fraction': (index + .5) / len(chapter['words']), 'text': text,
                        'match': {'startMs': start, 'endMs': start, 'confidence': 1.0,
                                  'recognizedText': manual['audioWord'] if confirmed else text,
                                  'source': 'user_verified' if confirmed else 'full_alignment'},
                        'status': 'matched'})
    return anchors


def export_chapters(chapters, transcript, matches, audio_parts, calibration, check):
    entries = []
    offset = 0
    for chapter in chapters:
        check()
        words = chapter['alignmentWords']
        timings = []
        matched = 0
        first, last = None, None
        for i, word in enumerate(words):
            link = matches.get(offset + i)
            if link is None:
                continue
            matched += 1
            start = round(transcript[link[0]]['start'] * 1000)
            end = max(start + 1, round(transcript[link[1]]['end'] * 1000))
            first = start if first is None else min(first, start)
            last = end if last is None else max(last, end)
            if word['index'] is not None:
                timings.append([word['index'], start, end])
        offset += len(words)
        entry = {'epubChapter': chapter['index'], 'epubHref': chapter['href'],
                 'epubItemId': chapter['itemId'], 'epubTitle': chapter['title'],
                 'epubSpineIndex': chapter['spineIndex'],
                 'epubWordCount': len(chapter['words']), 'wordTimings': timings,
                 'alignmentWordCount': len(words), 'alignmentMatchedWordCount': matched,
                 'status': 'word_aligned' if timings else 'unverified', 'anchors': []}
        if first is not None:
            entry.update(audioStartMs=first, audioEndMs=last)
            part = next((p for p in audio_parts if p['start'] <= first / 1000 < p['end']), None)
            if part is not None:
                entry.update(audioChapter=part['index'], audioTitle=part['title'])
        manual = None
        if calibration and chapter is calibration[0]:
            _, wi, word = calibration
            start = round(word['start'] * 1000)
            manual = {'wordIndex': wi, 'audioTimeMs': start, 'narrationStartMs': start,
                      'epubWord': chapter['words'][wi]['text'], 'audioWord': word['text'],
                      'source': 'user_verified'}
            entry.update(manualCalibration=manual, narrationStartMs=start)
        entry['anchors'] = studio_anchors(chapter, timings, manual)
        entries.append(entry)

    # Adjacent sections can straddle a single ASR token. Avoid an ambiguous
    # active section in applications that use the chapter's half-open bounds.
    aligned = [entry for entry in entries if entry['wordTimings']]
    for entry, following in zip(aligned, aligned[1:]):
        if entry['audioStartMs'] < following['audioStartMs'] < entry['audioEndMs']:
            entry['audioEndMs'] = following['audioStartMs']
    return entries


def write_result(destination, result):
    """Publish a complete snapshot without overwriting an existing export."""
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.tmp', mode='w',
                                     encoding='utf-8', delete=False) as output:
        staged = Path(output.name)
        try:
            json.dump(result, output, ensure_ascii=False, separators=(',', ':'))
            output.write('\n')
            output.close()
            publish_file(staged, destination)
        finally:
            output.close()
            staged.unlink(missing_ok=True)


def publish_file(staged, destination):
    # Windows rename fails if the target already exists.
    if os.name == 'nt':
        staged.rename(destination)
    else:
        os.link(staged, destination)


def write_outputs(destination, result, audio, m4b, duration_ms, check):
    if m4b is None:
        result['audio'] = {**fingerprint(audio), 'path': str(audio.absolute())}
        check()
        write_result(destination, result)
        return
    with tempfile.TemporaryDirectory(prefix='.readlisten-', dir=destination.parent) as temp:
        staged = Path(temp) / m4b.name
        marks = encode_m4b(audio, staged, result['chapters'], duration_ms)
        check()
        result['audio'] = {**fingerprint(staged), 'path': str(m4b.absolute())}
        for entry in result['chapters']:
            if 'audioStartMs' not in entry:
                continue
            index = max(i for i, (start, _) in enumerate(marks) if start <= entry['audioStartMs'])
            entry.update(audioChapter=index + 1, audioTitle=marks[index][1])
        check()
        try:
            publish_file(staged, m4b)
        except FileExistsError as exc:
            raise ValueError(f'Ya existe el M4B de salida: {m4b}') from exc
        try:
            write_result(destination, result)
        except BaseException:
            m4b.unlink()
            raise


def generate(epub_path, audio_path, *, device, progress, cancel_event=None,
             pause_checkpoint=None, export_m4b=False, narration_name=''):
    """Align the full book and report language-neutral progress events."""
    epub, audio = Path(epub_path), Path(audio_path)
    if not epub.is_file() or not audio.is_file():
        raise FileNotFoundError(epub if not epub.is_file() else audio)

    def check():
        if pause_checkpoint is not None:
            pause_checkpoint()
        if cancel_event is not None and cancel_event.is_set():
            raise SyncCancelled()

    try:
        check()
        progress('prepare', 0, 0)
        metadata = ffprobe(audio)
        label = narration_label(metadata, narration_name)
        destination = output_path(epub, label)
        if destination.exists():
            raise FileExistsError(destination)
        m4b = m4b_output_path(epub, label) if export_m4b and audio.suffix.lower() == '.mp3' else None
        if m4b is not None and m4b.exists():
            raise FileExistsError(m4b)
        check()
        chapters = epub_chapters(epub)
        check()
        parts = audio_chapters(audio, metadata)
        duration = float(metadata['format']['duration'])
        chunks = ceil(duration / CHUNK_SECONDS)
        tasks = chunks + 2 + int(m4b is not None)
        progress('model', 0, tasks)
        if device.kind == 'cuda':
            configure_cuda_dlls()
        from faster_whisper import WhisperModel
        model = WhisperModel('base', device=device.kind, device_index=device.index,
                             compute_type=device.compute_type)
        check()
        progress('audio', 0, tasks)
        with tempfile.TemporaryDirectory(prefix='readlisten_v3_') as temp:
            spoken = transcribe_full(
                model, audio, duration, '', Path(temp), check,
                lambda end, count: progress('audio', ceil(end / CHUNK_SECONDS), tasks,
                                            round(end), round(duration), count))
        check()
        progress('align', chunks, tasks)
        book = [word for section in chapters for word in section['alignmentWords']]
        matches = align_words(book, spoken, normalize, check)
        entries = export_chapters(chapters, spoken, matches, parts, None, check)
        progress('m4b' if m4b is not None else 'save', chunks + 1, tasks)
        result = {'schemaVersion': '2.0-word-alignment', 'createdUtc': datetime.now(timezone.utc).isoformat(),
                  'epub': fingerprint(epub),
                  'configuration': {'model': 'base', 'device': device.kind, 'deviceIndex': device.index,
                                    'computeType': device.compute_type, 'language': 'auto',
                                    'alignmentMode': 'full_book'},
                  'status': 'full_audio_processed' if matches else 'no_alignment',
                  'wordTimingFormat': ['wordIndex', 'startMs', 'endMs'],
                  'statistics': {'epubWords': len(book), 'matchedEpubWords': len(matches),
                                 'recognizedAudioWords': len(spoken), 'processedAudioMs': round(duration * 1000)},
                  'chapters': entries}
        if label:
            result['narration'] = {'label': label}
        check()
        write_outputs(destination, result, audio, m4b, round(duration * 1000), check)
        progress('done', tasks, tasks, len(matches), len(book))
        return destination
    except SyncCancelled:
        return None
