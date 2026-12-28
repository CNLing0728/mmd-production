"""Test delivery checks with actual PNG streams and deterministic media tool replies."""
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import mmd_delivery as check
sys.path.pop(0)


def chunk(kind, data=b""):
    checksum = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)


def png(width=3, height=2, bits=8, color=2, sample=3, compressed=None, extra=b""):
    head = struct.pack(">IIBBBBB", width, height, bits, color, 0, 0, 0)
    stride = width * (3 if color == 2 else 4) * (bits // 8)
    if compressed is None:
        compressed = zlib.compress((b"\0" + bytes([sample])*stride)*height)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + extra +
            chunk(b"IDAT", compressed[:3]) + chunk(b"IDAT", compressed[3:]) + chunk(b"IEND"))


def run(*args):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = check.main(list(map(str, args)))
    return code, json.loads(out.getvalue())


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)


class FrameTests(DirectoryTest):
    def save(self, frame, data=None):
        path = self.root / f"{frame:06d}.png"
        path.write_bytes(png() if data is None else data)
        return path

    def manifest(self, files, scene=b"scene"):
        doc = {"settings": {"sha256": hashlib.sha256(scene).hexdigest()},
               "frames": {p.name: check.digest(p) for p in files}}
        (self.root / ".mmd-render.json").write_text(json.dumps(doc), encoding="utf-8")

    def frames(self, first, last, *args):
        return run("frames", self.root, "--start", first, "--end", last, *args)

    def test_rgb_rgba_and_split_idat_with_16_bit_rows_across_buffers(self):
        for b, c in ((8, 2), (8, 6), (16, 2), (16, 6)):
            data = png(1024, 350, b, c)
            shape, digest = check.inspect_png(self.save(1, data))
            self.assertEqual(shape, (1024, 350, b, c))
            self.assertEqual(digest, hashlib.sha256(data).hexdigest())

    def test_missing_only_matches_blender_frame_syntax(self):
        self.manifest([self.save(n) for n in (61, 63, 66, 67)])
        code, report = self.frames(61, 67, "--size", "3x2", "--require-manifest")
        self.assertEqual(code, 1)
        self.assertEqual(report["ranges"], {"missing": "62,64-65"})
        self.assertEqual((report["expected"], report["readable_png"]), (7, 4))
        self.assertEqual(self.frames(60, 68)[1]["ranges"]["missing"], "60,62,64-65,68")

    def test_matching_sequence_and_scene_then_changed_and_unregistered(self):
        scene = self.root / "demo.blend"
        scene.write_bytes(b"scene")
        self.manifest([self.save(n) for n in (0, 1, 2)])
        code, report = self.frames(0, 2, "--size", "3×2", "--blend", scene)
        self.assertEqual((code, report["status"]), (0, "passed"))
        self.save(2, png(sample=42))
        self.save(3)
        scene.write_bytes(b"edited")
        code, report = self.frames(0, 3, "--blend", scene)
        self.assertEqual((code, report["status"]), (1, "failed"))
        self.assertEqual(report["ranges"], {"changed": "2", "unregistered": "3"})
        self.assertIn("SHA-256", " ".join(report["errors"]))

    def test_bad_signature_crc_zlib_rows_and_end_do_not_count_as_missing(self):
        crc = bytearray(png())
        crc[30] ^= 1
        bad = [b"", b"not png", crc, png()[:-1], png()+b"extra",
               png(compressed=b"corrupt"), png(compressed=zlib.compress(bytes(19))),
               png(compressed=zlib.compress(bytes(21))),
               png(compressed=zlib.compress(b"\x05"+bytes(19))),
               png(compressed=zlib.compress(bytes(20))+b"trailer"),
               png(extra=chunk(b"acTL", bytes(8))), png(extra=chunk(b"PLTE", b"x"))]
        for n, data in enumerate(bad):
            self.save(n, data)
        code, report = self.frames(0, len(bad))
        self.assertEqual(code, 1)
        self.assertEqual(report["ranges"], {"invalid_png": f"0-{len(bad)-1}", "missing": str(len(bad))})
        self.assertEqual(len(report["details"]), len(bad))

    def test_non_regular_and_inconsistent_dimensions_or_format(self):
        self.save(0)
        (self.root / "000001.png").mkdir()
        self.save(2, png(width=5))
        self.save(3, png(bits=16))
        self.save(4, png(color=6))
        code, report = self.frames(0, 4, "--size", "3x2")
        self.assertEqual(code, 1)
        self.assertEqual(report["ranges"], {"non_regular": "1", "size_or_format": "2-4"})

    def test_manifest_optional_required_or_malformed(self):
        self.save(1)
        self.assertEqual(self.frames(1, 1)[1]["status"], "review")
        self.assertEqual(self.frames(1, 1, "--require-manifest")[0], 1)
        for text in ("broken", "[]", '{"frames":[],"settings":{}}'):
            (self.root / ".mmd-render.json").write_text(text, encoding="utf8")
            self.assertEqual(self.frames(1, 1)[0], 1)
        self.assertEqual(self.frames(3, 2)[0], 1)

    def test_json_matches_stdout_and_existing_report_is_untouched(self):
        dest = self.root / "实测.json"
        _, report = self.frames(4, 4, "--json", dest)
        original = dest.read_text(encoding="utf8")
        self.assertEqual(json.loads(original), report)
        with self.assertRaises(SystemExit):
            self.frames(2, 2, "--json", dest)
        self.assertEqual(dest.read_text(encoding="utf8"), original)


VIDEO = dict(index=3, codec_type="video", codec_name="h264", width=320, height=180,
             pix_fmt="yuv420p", avg_frame_rate="30000/1001", nb_frames="30",
             start_time="0", duration="1.001")
AUDIO = dict(index=5, codec_type="audio", channels=2, sample_rate="48000",
             start_time="0", duration="1.001")
COVER = dict(index=0, codec_type="video", disposition={"attached_pic": 1})
PROGRESS = "frame=8\nprogress=continue\nframe=30\ndrop_frames=0\ndup_frames=0\nprogress=end\n"


class VideoTests(DirectoryTest):
    def setUp(self):
        super().setUp()
        self.video = self.root / "镜头 01.mp4"
        self.video.write_bytes(b"test input for mocked ffprobe and ffmpeg")

    def audit(self, *args, streams=(VIDEO, AUDIO), progress=PROGRESS, log=""):
        replies = [(json.dumps({"streams": streams}), ""), (progress, log)]
        with patch.object(check, "run_media", side_effect=replies) as media:
            result = run("video", self.video, *args)
        self.calls = media.call_args_list
        return result

    def test_exact_rational_rate_decode_count_and_stream_selection(self):
        code, report = self.audit("--size", "320x180", "--fps", "30000/1001", "--frames", 30,
                                  "--audio", "required", "--channels", 2, "--sample-rate", 48000,
                                  "--pix-fmt", "yuv420p", streams=[COVER, VIDEO, AUDIO])
        self.assertEqual((code, report["status"], report["decoded_frames"]), (0, "passed", 30))
        self.assertEqual(report["sha256"], check.digest(self.video))
        self.assertEqual(report["audio_minus_video_s"], {"start": 0, "end": 0})
        for item in self.calls:
            cmd = item.args[1]
            self.assertEqual(cmd[cmd.index("-protocol_whitelist")+1], "file")
        cmd = self.calls[-1].args[1]
        self.assertIn("0:3", cmd)
        self.assertIn("0:5", cmd)
        self.assertNotIn("0:0", cmd)
        self.assertIn("-xerror", cmd)
        self.assertIn("passthrough", cmd)

    def test_cover_cannot_replace_picture(self):
        self.assertEqual(self.audit(streams=[COVER, AUDIO])[0], 1)
        self.assertEqual(len(self.calls), 1)

    def test_audio_contract_and_mismatched_stream_parameters(self):
        self.assertEqual(self.audit("--audio", "forbidden", streams=[VIDEO])[1]["status"], "passed")
        self.assertEqual(self.audit("--audio", "forbidden")[0], 1)
        self.assertEqual(self.audit("--audio", "required", streams=[VIDEO])[0], 1)
        self.assertEqual(self.audit("--channels", 2, streams=[VIDEO])[0], 1)
        code, report = self.audit("--size", "1280x720", "--fps", 30, "--frames", 31,
                                  "--channels", 1, "--sample-rate", 44100, "--pix-fmt", "rgb24")
        self.assertEqual((code, len(report["errors"])), (1, 6))

    def test_incomplete_decode_drop_or_error_log_fails_even_when_scanning(self):
        for progress in ("", "frame=30\nprogress=continue", PROGRESS.replace("30", "29"),
                         PROGRESS.replace("drop_frames=0", "drop_frames=1")):
            self.assertEqual(self.audit(progress=progress)[0], 1)
        self.assertEqual(self.audit(log="corrupt packet")[0], 1)
        self.assertEqual(self.audit("--scan", log="[h264 @ 0123] [error] corrupt packet")[0], 1)
        self.assertEqual(self.audit("--scan", log="[fatal] invalid timestamps")[0], 1)

    def test_scan_event_times_are_review_hints_including_open_ended_freeze(self):
        log = "\n".join(["[info] title: black_start:9", "[blackdetect @ abc] [info] black_start:0 black_end:0.44",
                         "[Parsed_freezedetect_1 @ 123] lavfi.freezedetect.freeze_start: 1.5",
                         "[silencedetect @ 234] silence_start: 2.0",
                         "[silencedetect @ 234] silence_end: 3.25 | silence_duration: 1.25"])
        code, report = self.audit("--scan", log=log)
        self.assertEqual((code, report["status"]), (0, "review"))
        self.assertEqual(report["events"], [
            {"kind": "black", "start_s": 0, "end_s": .44},
            {"kind": "freeze", "start_s": 1.5, "end_s": None},
            {"kind": "silence", "start_s": 2, "end_s": 3.25}])

    def test_unknown_audio_duration_and_late_audio_warn(self):
        for audio in (dict(AUDIO, duration="N/A"), dict(AUDIO, start_time=".15")):
            self.assertEqual(self.audit(streams=[VIDEO, audio])[1]["status"], "review")

    def test_missing_binary_or_decode_failure_is_reported(self):
        with patch.object(check, "executable", return_value=None):
            code, report = run("video", self.video)
        self.assertEqual(code, 1)
        self.assertIn("MMD_FFPROBE", report["errors"][0])
        with patch.object(check, "run_media", side_effect=ValueError("truncated")):
            self.assertEqual(run("video", self.video)[1]["errors"], ["truncated"])


if __name__ == "__main__":
    unittest.main()
