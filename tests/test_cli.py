import gzip
import json
import struct
import wave

import pytest

from flippy.cli import detect_format, main
from synth import make_kwz, make_ppm


@pytest.fixture
def files(tmp_path):
    ppm = tmp_path / "a.ppm"
    ppm.write_bytes(make_ppm(frame_count=3))
    kwz = tmp_path / "a.kwz"
    kwz.write_bytes(make_kwz(frame_count=3))
    return tmp_path, str(ppm), str(kwz)


def test_meta_ppm(files, capsys):
    _, ppm, _ = files
    assert main(["meta", ppm]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["meta"]["frame_count"] == 3
    assert out["meta"]["current"]["username"] == "Tester"
    assert out["meta"]["timestamp"] == 946684800 + 86400
    assert out["signature"]["valid"] is False
    assert out["sound"]["bgm"]["size"] == 44


def test_meta_kwz_minified(files, capsys):
    _, _, kwz = files
    assert main(["meta", "--minified", kwz]) == 0
    text = capsys.readouterr().out
    assert "\n" not in text.strip()
    out = json.loads(text)
    assert out["meta"]["frame_count"] == 3
    assert out["signature"]["valid"] is False
    assert out["sound"]["bgm"] == {"encoded_size": 200} and out["sound"]["se1"] is None


def test_gzip_input(files, capsys):
    tmp, ppm, _ = files
    gz = tmp / "a.ppm.gz"
    gz.write_bytes(gzip.compress(open(ppm, "rb").read()))
    assert detect_format(str(gz)) == "ppm"
    assert main(["meta", str(gz)]) == 0
    assert json.loads(capsys.readouterr().out)["meta"]["frame_count"] == 3


def test_extract_audio(files):
    tmp, ppm, kwz = files
    for src, track, rate in ((ppm, "0", 8192), (kwz, "0", 16364), (kwz, "mix", 16364)):
        out = tmp / "out.wav"
        assert main(["extract", "audio", "--track", track, "--force", src, str(out)]) == 0
        with wave.open(str(out)) as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (rate, 1, 2)
            assert w.getnframes() > 0


def test_initial_step_index_changes_kwz_audio(files):
    tmp, _, kwz = files
    a, b = tmp / "a.wav", tmp / "b.wav"
    assert main(["extract", "audio", "--track", "0", kwz, str(a)]) == 0
    assert main(["extract", "audio", "--track", "0", "--initial-step-index", "40", kwz, str(b)]) == 0
    assert a.read_bytes() != b.read_bytes()


@pytest.mark.parametrize("args", [
    ["--track", "9"], ["--track", "x"], ["--track", "1"],           # out of range, not a number, empty track
    ["--track", "0", "--initial-step-index", "99"],
])
def test_extract_audio_errors(files, capsys, args):
    tmp, _, kwz = files
    out = tmp / "out.wav"
    assert main(["extract", "audio", *args, kwz, str(out)]) == 1
    assert capsys.readouterr().err.startswith("flippy: ")
    assert not out.exists()


def test_ppm_rejects_mix_and_step_index(files, capsys):
    tmp, ppm, _ = files
    assert main(["extract", "audio", "--track", "mix", ppm, str(tmp / "o.wav")]) == 1
    assert main(["extract", "audio", "--track", "0", "--initial-step-index", "3", ppm, str(tmp / "o.wav")]) == 1


def test_extract_thumbnail(files):
    tmp, ppm, kwz = files
    bmp, jpg = tmp / "t.bmp", tmp / "t.jpg"
    assert main(["extract", "thumbnail", ppm, str(bmp)]) == 0
    assert bmp.read_bytes()[:2] == b"BM" and bmp.stat().st_size == 54 + 64 * 48 * 3
    assert main(["extract", "thumbnail", kwz, str(jpg)]) == 0
    assert jpg.read_bytes().startswith(b"\xff\xd8")


def test_extract_frames(files):
    tmp, ppm, kwz = files
    for src, (w, h) in ((ppm, (256, 192)), (kwz, (320, 240))):
        out = tmp / ("frames_" + src[-3:])
        assert main(["extract", "frames", src, str(out)]) == 0
        frames = sorted(p.name for p in out.iterdir())
        assert frames == ["0001.bmp", "0002.bmp", "0003.bmp"]
        data = (out / "0001.bmp").read_bytes()
        assert struct.unpack_from("<ii", data, 18) == (w, h) and len(data) == 54 + w * h * 3


def test_existing_output_is_kept_without_force(files, monkeypatch):
    tmp, ppm, _ = files
    out = tmp / "out.wav"
    out.write_bytes(b"keep")
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert main(["extract", "audio", "--track", "0", ppm, str(out)]) == 0
    assert out.read_bytes() == b"keep"
    frames = tmp / "frames"
    frames.mkdir()
    (frames / "0001.bmp").write_bytes(b"keep")
    assert main(["extract", "frames", ppm, str(frames)]) == 0
    assert (frames / "0001.bmp").read_bytes() == b"keep"


@pytest.mark.parametrize("content", [b"", b"hello world, not a flipnote", b"PARA", b"KFH\x14" + bytes(40),
                                     b"\x1f\x8b\x08\x00garbage"])
def test_bad_files_fail_cleanly(tmp_path, capsys, content):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(content)
    assert main(["meta", str(bad)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("flippy: ") and "Traceback" not in captured.err


def test_missing_file(tmp_path, capsys):
    assert main(["meta", str(tmp_path / "nope.ppm")]) == 1
    assert capsys.readouterr().err.startswith("flippy: ")


def test_no_command_prints_help(capsys):
    assert main([]) == 1
    assert "usage: flippy" in capsys.readouterr().out
