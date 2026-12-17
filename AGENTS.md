# Repository Guidelines

## Project Structure

The Python package lives in `clipper/`. Start with `cli.py` for the clipping workflow and `social/cli.py` for social publishing and analytics. Keep media processing in `media.py`, transcription in `transcribe.py`, and shared data structures in `schema.py`.

Unit tests live in `tests/` and end-to-end workflows in `tests/integration/`. Benchmark scripts and fixtures live in `benchmarks/`. Use the prepared WAV files in `assets/sfx/` for sound effects. The raw recordings and editing projects live under `assets/`.

## Development Commands

Run commands from the repository root in a Python 3.10+ virtual environment.

- `python3 -m pip install -e .` installs the package and both CLI entry points for local development.
- `python3 -m pip install -e '.[faster]'` adds the optional faster-whisper backend.
- `clips --help` and `clips-social --help` show available options.
- `clips raw.mp4 -o clips.json --clips 6` requests six clips from a local video. Install FFmpeg and FFprobe and start Ollama with the required models before running the full pipeline.

## Coding Style

Use four spaces for indentation, type hints for function signatures, `snake_case` for modules and functions, `PascalCase` for classes, and `UPPER_CASE` for constants. Ruff targets Python 3.10 with a 110-character line length in `pyproject.toml`. Run `ruff check clipper tests` if Ruff is installed.

## Testing Guidelines

Use `unittest` with `test_*.py` files and `test_*` methods. Add regression tests for bug fixes. Mock model calls in unit tests and use temporary directories for generated media.

- `python3 -m unittest discover -s tests -v` runs unit tests.
- `python3 -m unittest discover -s tests/integration -v` runs integration tests with real FFmpeg and FFprobe. See `tests/integration/README.md` for optional local model checks.

## Commits and Pull Requests

Follow the recent commit pattern with a short imperative summary and an optional scope, as in `fix(b10): allow explicit trim of a verified silent intro`. Use `feat:` for features and `test:` for test changes.

In pull requests, describe the behavior change, link related issues, and list the checks you ran. For rendering changes, include a representative frame or short clip you can share.
