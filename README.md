# Piano Pages

Convert a solo piano recording or a single YouTube video into a performance MIDI file or a two-staff PDF score. The native SwiftUI app runs the transcription models locally on Apple Silicon.

[Build the macOS app](mac/BUILD.md) · [Original video pipeline](UPSTREAM.md)

## Using the app

1. Choose a local MP3, WAV or MP4, or paste a YouTube link for a video you have permission to download.
2. Select ByteDance for piano-specific recognition or Basic Pitch for faster processing.
3. Keep MIDI selected for performance timing, or choose PDF score and optionally enter a title.
4. Choose a destination. Follow the conversion steps and progress bar, then open the result or reveal it in Finder.

The app saves only the selected format. Local files stay on your machine. YouTube input requires internet access.

## Command line

With the Python environment and FFmpeg configured, run the following from the repository root.

```sh
python transcribe.py input.mp3 --audio-only --engine bytedance --out output/piano.pdf
python transcribe.py input.mp3 --audio-only --engine basic-pitch --out output/fast.pdf
python audit.py output/piano
python test_notation.py
```

The CLI writes MIDI, MusicXML and PDF together. Audio-only mode skips camera and keyboard detection. For keyboard videos, omit both engine and audio-only flags to use the upstream vision workflow.

The score estimates hand positions, pulse, key and meter. Check bar lines, pedal tails, overlapping voices and hand crossings before performance. Use MusicXML for editing. The audit compares attack counts by pitch against MIDI, excluding tie continuations. It cannot detect recognition errors in the source MIDI.

Based on [cryptomachia/piano-video-to-sheet](https://github.com/cryptomachia/piano-video-to-sheet) under the [MIT license](LICENSE). Third-party models and dependencies retain their respective licenses.
