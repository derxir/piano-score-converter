# Apple Silicon build

Follow the [build commands](../README.md#build-and-run-from-source) from a fresh checkout. Run scripts from the repository root. The first build requires access to Python package indexes and Zenodo.

- `bash mac/build.sh` creates the managed Python environment and model cache in `.build/`. It converts the pinned legacy checkpoint once. The resulting application runs independently of this cache.
- `open "dist/Piano Pages.app"` launches the app.
- `bash mac/package.sh` checks the signature, creates a ZIP, tests the archive and writes a SHA-256 file.
- A rebuild moves the previous app into a staging directory under `.build/`. These local build files can occupy several GB.

The release workflow builds on an Apple Silicon macOS runner. A separate publish job creates the GitHub release from the tag and uploads the ZIP and checksum. Update the version in Info.plist and the README before tagging a new release.
