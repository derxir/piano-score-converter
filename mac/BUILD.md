From this repository root in work/repo, use a Mac with Swift and uv.
Run uv venv ../.venv --python 3.11 and uv pip install --python ../.venv/bin/python -r mac-arm64.lock
Then uv pip install --python ../.venv/bin/python --target ../youtube nodejs-wheel==24.19.0 yt-dlp-ejs==0.9.0
Use the bundled FFmpeg binary from imageio_ffmpeg on PATH.
Run PIANO_CHECKPOINT="$PWD/../model.pth" ../.venv/bin/python transcribe.py input.mp3 --audio-only --engine bytedance --out output/bytedance.pdf
Run bash mac/build.sh to assemble the local application in ../../outputs.
For the alternate engine use --engine basic-pitch. Run ../.venv/bin/python test_notation.py and ../.venv/bin/python audit.py output/bytedance to verify.
