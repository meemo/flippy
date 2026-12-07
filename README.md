# flippy

Command-line tool for working with Nintendo Flipnote Studio animations (.ppm and .kwz formats).

Built on [flipnote.py](https://github.com/meemo/flipnote.py), which is accelerated by [libugomemo](https://github.com/meemo/libugomemo).

## Installation

```sh
pip install flippy-cli
```

This installs the `flippy` command. `flippy --version` also shows whether flipnote.py is using libugomemo or running in pure Python.

## Usage

```sh
flippy meta animation.ppm
flippy meta --minified animation.kwz

flippy extract audio --track=0 animation.ppm output.wav
flippy extract audio --track=mix animation.kwz output.wav
flippy extract audio --track=0 --initial-step-index=40 animation.kwz output.wav

flippy extract thumbnail animation.ppm thumb.bmp
flippy extract thumbnail animation.kwz thumb.jpg
flippy extract frames animation.ppm frames/
```

gzip-compressed files are read directly. Existing output files are only overwritten after confirmation, or with `--force`.

## Features

- Display metadata as JSON for PPM and KWZ files, including whether the file's signature is valid
- Extract audio tracks to WAV with ADPCM decoding (PPM tracks 0-3, KWZ tracks 0-4; `mix` averages all KWZ tracks into one file, each starting at 0:00)
- Extract thumbnails (PPM as BMP, KWZ as the embedded JPEG) and animation frames as BMP
- Malformed files give a one-line error and exit code 1

## Development

```sh
pip install -e ".[test]"
pytest
./flippy meta animation.ppm    # run from the checkout without installing
```
