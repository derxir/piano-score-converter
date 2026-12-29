# Piano Pages

Convert a solo piano recording or a single YouTube video into a performance MIDI file or a two-staff PDF score. The native SwiftUI app runs the transcription models locally on Apple Silicon.

<img src="docs/piano-pages.png" width="550" alt="Piano Pages on macOS with local file input, ByteDance recognition and MIDI export selected">

## Download and run

On an Apple Silicon Mac, download the [v1.0.0 release](https://github.com/derxir/piano-score-converter/releases/tag/v1.0.0) or run these commands in Terminal. The ZIP includes Python, FFmpeg and the piano model. No separate setup is needed for the app.

```bash
mkdir -p "$HOME/Downloads/Piano-Pages-1.0.0"
cd "$HOME/Downloads/Piano-Pages-1.0.0"
base=https://github.com/derxir/piano-score-converter/releases/download/v1.0.0
file=Piano-Pages-1.0.0-macOS-arm64.zip
curl -fLO "$base/$file" && curl -fL -o "$file.sha256" "$base/$file.sha256?download=1" &&
  shasum -a 256 -c "$file.sha256" &&
  ditto -x -k "$file" . &&
  open "Piano Pages.app"
```

The app is ad hoc signed and has no Apple notarization. macOS may block the downloaded app. You can also build it locally using the commands below.

## Build and run from source

Use an Apple Silicon Mac with Xcode Command Line Tools and [uv](https://docs.astral.sh/uv/). If needed, run `xcode-select --install` and finish installation, then install uv with `brew install uv` if you use Homebrew.

```bash
git clone https://github.com/derxir/piano-score-converter.git
cd piano-score-converter
bash mac/build.sh
open "dist/Piano Pages.app"
```

The build downloads a managed Python 3.11, pinned dependencies and the ByteDance checkpoint. It runs the notation test, compiles Swift with optimizations and verifies the app signature. To create a ZIP and SHA-256 checksum in `dist/`, run `bash mac/package.sh`. See [build details](mac/BUILD.md).

## Using the app

1. Choose a local MP3, WAV or MP4, or paste a YouTube link for a video you have permission to download.
2. Select ByteDance for piano-specific recognition or Basic Pitch for faster processing.
3. Keep MIDI selected for performance timing, or choose PDF score and optionally enter a title.
4. Choose a destination. Follow the conversion steps and progress bar, then open the result or reveal it in Finder.

The app saves only the selected format. Local files stay on your machine. YouTube input requires internet access.

## Command line

After building, run these commands from the repository root. Replace `input.mp3` with the path to your recording.

```sh
source .build/venv/bin/activate
export PIANO_CHECKPOINT="$PWD/.build/model.pth"
ln -sf "$(python -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')" .build/venv/bin/ffmpeg
python transcribe.py input.mp3 --audio-only --engine bytedance --out output/piano.pdf
python transcribe.py input.mp3 --audio-only --engine basic-pitch --out output/fast.pdf
python audit.py output/piano
python test_notation.py
```

The CLI writes MIDI, MusicXML and PDF together. Audio-only mode skips camera and keyboard detection. For keyboard videos, omit both engine and audio-only flags to use the upstream vision workflow.

The score estimates hand positions, pulse, key and meter. Check bar lines, pedal tails, overlapping voices and hand crossings before performance. Use MusicXML for editing. The audit compares attack counts by pitch against MIDI, excluding tie continuations. It cannot detect recognition errors in the source MIDI.

Based on [cryptomachia/piano-video-to-sheet](https://github.com/cryptomachia/piano-video-to-sheet) ([upstream guide](UPSTREAM.md)) under the [MIT license](LICENSE). Third-party models and dependencies retain their respective licenses.
