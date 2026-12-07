#!/usr/bin/env python3
"""
flippy - Command-line tool for Nintendo Flipnote Studio animations.

Uses flipnote.py for parsing and libugomemo (via ctypes) for performance.
"""

import sys
import os
import gzip
import json
import struct
import wave
import argparse
import warnings

import flipnote
from flipnote.ppm import Parser as PPMParser
from flipnote.kwz import Parser as KWZParser

from flippy import __version__ as VERSION
from flippy.meta import ppm_meta_json, kwz_meta_json

KWZ_SECTION_MAGICS = (b"KFH", b"KTN", b"KSN", b"KMI", b"KMC")


class CLIError(Exception):
    """A problem to report to the user as one line on stderr (exit code 1)."""


def _confirm_overwrite(path, force=False):
    if force or not os.path.exists(path):
        return True
    try:
        response = input(f"Overwrite {path}? (y/N) ").strip().lower()
        return response == "y"
    except (EOFError, KeyboardInterrupt):
        print("", file=sys.stderr)
        return False


def detect_format(path):
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic[:2] == b"\x1f\x8b":
        # gzip-compressed flipnote: look at the start of the decompressed data
        try:
            with gzip.open(path, "rb") as f:
                magic = f.read(4)
            if magic[:2] == b"\x1f\x8b":       # compressed twice
                with gzip.open(gzip.open(path, "rb"), "rb") as f:
                    magic = f.read(4)
        except (OSError, EOFError):
            return None
    if magic[:4] == b"PARA":
        return "ppm"
    elif magic[:3] in KWZ_SECTION_MAGICS:
        return "kwz"
    elif magic[:4] == b"UGAR":
        ext = os.path.splitext(path)[1].lower()
        return ext.lstrip(".")
    elif magic[:4] == b"KPCF" or magic[:4] == b"KDER":
        return "kwzpcf"
    else:
        ext = os.path.splitext(path)[1].lower()
        if ext in (".lst", ".pls"):
            return ext.lstrip(".")
        return None


def open_parser(path):
    """Returns (parser, format). Raises CLIError if the file is not a PPM or KWZ."""
    fmt = detect_format(path)
    if fmt == "ppm":
        return PPMParser.open(path), fmt
    elif fmt == "kwz":
        return KWZParser.open(path), fmt
    elif fmt is None:
        raise CLIError(f"Not a recognised Flipnote file: {path}")
    else:
        raise CLIError(f"Unsupported format ({fmt}): {path}")


def _json_dumps(obj, minified=False):
    if minified:
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(obj, ensure_ascii=False, indent=4)


def cmd_meta(args):
    parser, fmt = open_parser(args.input)
    with parser:
        file_size = os.path.getsize(args.input)
        if fmt == "ppm":
            result = ppm_meta_json(parser, args.input, file_size)
        else:
            result = kwz_meta_json(parser, args.input, file_size)

    print(_json_dumps(result, minified=args.minified))
    return 0


def _parse_track(value, fmt):
    if value == "mix":
        if fmt != "kwz":
            raise CLIError("Track mixing is only supported for KWZ files")
        return value
    try:
        track = int(value)
    except ValueError:
        raise CLIError(f"Invalid track {value!r}: expected a number or 'mix'") from None
    last = 3 if fmt == "ppm" else 4
    if not 0 <= track <= last:
        raise CLIError(f"Invalid track {track}: {fmt.upper()} files have tracks 0-{last}")
    return track


def cmd_extract_audio(args):
    parser, fmt = open_parser(args.input)
    with parser:
        track = _parse_track(args.track, fmt)

        step_index = args.initial_step_index
        if step_index is not None:
            if fmt != "kwz":
                raise CLIError("--initial-step-index only applies to KWZ files")
            if not 0 <= step_index <= 79:
                raise CLIError("--initial-step-index must be between 0 and 79")
        decode_args = () if step_index is None else (step_index,)

        if track == "mix":
            import numpy as np
            tracks = [parser.decode_audio_track(i, *decode_args)
                      for i in range(5) if parser.has_audio_track(i)]
            if not tracks:
                raise CLIError("No audio tracks have data")
            mixed = np.zeros(max(len(t) for t in tracks), dtype=np.int32)
            for t in tracks:
                mixed[:len(t)] += t.astype(np.int32)
            mixed = mixed // len(tracks)
            samples = np.clip(mixed, -32768, 32767).astype(np.int16)
        else:
            samples = parser.decode_audio_track(track, *decode_args)
            if len(samples) == 0:
                raise CLIError(f"Track {track} has no data")
        sample_rate = 8192 if fmt == "ppm" else 16364

    if not _confirm_overwrite(args.output, args.force):
        return 0

    with wave.open(args.output, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(samples.astype("<i2").tobytes())

    print(f"Wrote {len(samples)} samples to {args.output}", file=sys.stderr)
    return 0


def cmd_extract_thumbnail(args):
    parser, fmt = open_parser(args.input)
    with parser:
        thumb = parser.decode_thumbnail() if fmt == "ppm" else parser.get_thumbnail()

    if not _confirm_overwrite(args.output, args.force):
        return 0

    if fmt == "ppm":
        _write_bmp(args.output, thumb)       # 64x48 BMP
    else:
        with open(args.output, "wb") as f:   # the embedded JPEG, as stored
            f.write(thumb)

    print(f"Wrote thumbnail to {args.output}", file=sys.stderr)
    return 0


def cmd_extract_frames(args):
    parser, fmt = open_parser(args.input)
    with parser:
        paths = [os.path.join(args.output_dir, f"{i + 1:04d}.bmp") for i in range(parser.frame_count)]

        existing = [p for p in paths if os.path.exists(p)]
        if existing and not args.force:
            try:
                response = input(f"Overwrite {len(existing)} existing frame(s) in "
                                 f"{args.output_dir}? (y/N) ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("", file=sys.stderr)
                response = ""
            if response != "y":
                return 0

        os.makedirs(args.output_dir, exist_ok=True)
        for i, path in enumerate(paths):
            _write_bmp(path, parser.decode_frame(i))

    print(f"Extracted {len(paths)} frames to {args.output_dir}/", file=sys.stderr)
    return 0


def _write_bmp(path, pixels):
    import numpy as np
    height, width = pixels.shape[:2]
    row_size = width * 3
    padding = (4 - (row_size % 4)) % 4
    image_size = (row_size + padding) * height

    header = struct.pack("<2sIHHI", b"BM",
                         14 + 40 + image_size, 0, 0, 14 + 40)
    dib = struct.pack("<IiiHHIIiiII", 40,
                      width, height, 1, 24, 0, image_size, 0, 0, 0, 0)

    # Bottom-up rows, BGR order, each row padded to a multiple of 4 bytes
    rows = np.zeros((height, row_size + padding), dtype=np.uint8)
    rows[:, :row_size] = pixels[::-1, :, ::-1].reshape(height, row_size)

    with open(path, "wb") as f:
        f.write(header)
        f.write(dib)
        f.write(rows.tobytes())


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="flippy",
        description="Command-line tool for Nintendo Flipnote Studio animations",
    )
    native = (f"libugomemo {flipnote.NATIVE_LIBRARY_VERSION}" if flipnote.NATIVE_AVAILABLE
              else "pure Python")
    parser.add_argument("--version", action="version",
                        version=f"flippy {VERSION} (flipnote {flipnote.__version__}, {native})")

    subparsers = parser.add_subparsers(dest="command")

    # meta
    p_meta = subparsers.add_parser("meta", help="Display file metadata as JSON")
    p_meta.add_argument("input", help="Input file (.ppm or .kwz, optionally gzip-compressed)")
    p_meta.add_argument("--minified", action="store_true", help="Output minified JSON")

    # extract
    p_extract = subparsers.add_parser("extract", help="Extract data from flipnote files")
    extract_sub = p_extract.add_subparsers(dest="extract_cmd")

    p_audio = extract_sub.add_parser("audio", help="Extract audio track to WAV")
    p_audio.add_argument("--track", required=True,
                         help="Track number (PPM: 0-3, KWZ: 0-4; 0 is the BGM) or 'mix' (KWZ only)")
    p_audio.add_argument("--initial-step-index", type=int, default=None,
                         help="KWZ only: initial ADPCM step index, 0-79 (default 0)")
    p_audio.add_argument("--force", action="store_true", help="Overwrite without confirmation")
    p_audio.add_argument("input", help="Input file")
    p_audio.add_argument("output", help="Output WAV file")

    p_thumb = extract_sub.add_parser("thumbnail", help="Extract thumbnail (PPM: BMP, KWZ: the embedded JPEG)")
    p_thumb.add_argument("--force", action="store_true", help="Overwrite without confirmation")
    p_thumb.add_argument("input", help="Input file")
    p_thumb.add_argument("output", help="Output file")

    p_frames = extract_sub.add_parser("frames", help="Extract all frames as BMP")
    p_frames.add_argument("--force", action="store_true", help="Overwrite without confirmation")
    p_frames.add_argument("input", help="Input file")
    p_frames.add_argument("output_dir", help="Output directory")

    return parser, p_extract


def _dispatch(args, parser, p_extract):
    if args.command == "meta":
        return cmd_meta(args)
    if args.command == "extract":
        if args.extract_cmd == "audio":
            return cmd_extract_audio(args)
        elif args.extract_cmd == "thumbnail":
            return cmd_extract_thumbnail(args)
        elif args.extract_cmd == "frames":
            return cmd_extract_frames(args)
        p_extract.print_help()
        return 1
    parser.print_help()
    return 1


def main(argv=None):
    parser, p_extract = build_arg_parser()
    args = parser.parse_args(argv)

    # A file libugomemo rejects is still decoded in pure Python; say so briefly
    warnings.showwarning = lambda message, *a, **k: print(f"flippy: warning: {message}", file=sys.stderr)

    try:
        return _dispatch(args, parser, p_extract)
    except CLIError as e:
        print(f"flippy: {e}", file=sys.stderr)
    except flipnote.FlipnoteFormatError as e:
        print(f"flippy: {getattr(args, 'input', 'input')}: {e}", file=sys.stderr)
    except OSError as e:
        print(f"flippy: {e.filename or getattr(args, 'input', '')}: {e.strerror or e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
