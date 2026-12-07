# Changelog

## 0.2.0: Installable package
- Packaged for PyPI as `flippy-cli` with a `flippy` command (the code moved
  to a `flippy` package; `python -m flippy` works too). Requires flipnote 0.3.0.
- `signature.valid` in `flippy meta` is now a real result instead of `null`
- `--initial-step-index` is applied (KWZ audio); track numbers are validated
- gzip-compressed files are detected and read
- `extract frames` asks before overwriting existing frames unless `--force`
- Malformed, unsupported or missing files give a one-line error and exit
  code 1 instead of a traceback
- KWZ detection checks the section magic instead of only a leading `K`
- `--silence-warnings` / `--silence-notices` are removed: this version prints
  no warnings or notices
- Add tests and CI

## 0.1.0: Initial commit
- CLI for parsing and extraction
- Metadata output as JSON (pretty-printed by default, `--minified` flag)
- Audio extraction to WAV (PPM IMA ADPCM, KWZ variable-width ADPCM, track mixing)
- Thumbnail and frame extraction to BMP
- Overwrite confirmation with `--force` flag
