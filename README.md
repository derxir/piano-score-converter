# piano-video-to-sheet

Transcribe a video of someone playing piano into an engraved PDF score. For
videos that show the keyboard and the player's hands (Synthesia / "falling
notes" style), it uses computer vision to put each note on the correct hand
instead of guessing by pitch.

## Install

Requires Python 3.11+ and ffmpeg on the PATH.

```
pip install -r requirements.txt
```

The first vision run downloads a ~170 MB piano-transcription model to
`~/piano_transcription_inference_data/`.

## Quick start

Set the `VIDEO` path at the top of `run.py`, then:

```
python run.py
```

It writes a PDF (and a playback mp4) next to your video.

## Command line

```
python transcribe.py "video.mp4"                 # PDF next to the video
python transcribe.py "video.mp4" --video --jpg   # also an mp4 + page JPGs
python transcribe.py "video.mp4" --title "..." --bpm 140
python transcribe.py "song.mp3" --audio-only     # any audio, no vision
```

Outputs land next to the input (or pass `--out PATH`): `.pdf`, `.mid` (two-track
RH/LH), `.musicxml`, and optionally `.playback.mp4` and page JPGs.

## How it works

Default mode is for videos that show the keyboard and hands:

1. Notes are transcribed with a high-resolution piano model (ByteDance,
   ~0.97 note F1).
2. The on-screen keyboard is calibrated from a temporal-median frame: the code
   finds the strike line and the black-key grid and builds a pixel-to-pitch map.
3. Both hands are tracked across the video with MediaPipe.
4. Each note is assigned to whichever hand is over its key, so each staff holds
   the notes that hand actually plays. Where no hand is visible it falls back to
   a pitch split.
5. Tempo is estimated by fitting note onsets to a sixteenth-note grid.

If the video is not a keyboard video, calibration is skipped and hands are split
by pitch.

## Batch from YouTube

`youtube_to_sheets.py` takes a CSV (`year,genre,rank,title,artist`), finds a
piano cover on YouTube for each row, downloads it, transcribes it, and writes a
`.source.txt` with the link next to each PDF.

```
python youtube_to_sheets.py songs.csv --out-dir out --mode vision --workers 2 --limit 20
```

Transcription is CPU-bound, so throughput scales with cores, not worker count.
Use `--mode audio` for a faster, lighter pass and `--limit` to process in chunks.

## Files

```
transcribe.py         CLI, transcription, tempo, orchestration
vision.py             keyboard calibration, hand tracking, note-to-hand fusion
sheet.py              MIDI -> MusicXML -> PDF, PDF -> JPG, playback mp4
youtube_to_sheets.py  batch: find a cover, download, transcribe
compile_report.py     build a PDF/CSV report from per-year ranking JSON
run.py                one-line runner
```

## Limitations

Automatic transcription is not note-perfect (about 97% note accuracy, rhythm
quantized to a sixteenth grid). It works on solo piano; full mixes with vocals
and drums will not produce clean sheet music. The MusicXML is written so you can
correct the result in MuseScore or another editor.

## Dependencies

ffmpeg, piano_transcription_inference, torch, basic-pitch, mediapipe, opencv,
music21, verovio, svglib, reportlab, librosa, pretty_midi, pypdfium2, soundfile.

## License

MIT
