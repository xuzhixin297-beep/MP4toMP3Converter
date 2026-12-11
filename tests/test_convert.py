"""自动化测试：无需第三方库，直接运行 `python -m unittest discover -s tests -v`。

需要本机安装 ffmpeg/ffprobe；测试会在临时目录生成 1 秒的合成视频，不会读写仓库文件。
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mp4_to_mp3 as conv  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def make_video(path: Path, seconds: float = 1.0, with_audio: bool = True) -> None:
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10",
    ]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                "-t", str(seconds), "-c:v", "mpeg4", "-c:a", "aac"]
    else:
        cmd += ["-t", str(seconds), "-c:v", "mpeg4"]
    cmd.append(str(path))
    subprocess.run(cmd, check=True, capture_output=True)


def audio_codec(path: Path) -> str:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return out


@unittest.skipUnless(FFMPEG and FFPROBE, "需要 ffmpeg/ffprobe")
class ConvertTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.args = conv.parse_args(["placeholder.mp4"])

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_build_cmd_has_expected_flags(self) -> None:
        cmd = conv.build_cmd("ffmpeg", Path("in.mp4"), Path("out.mp3"),
                             "320k", 44100, True, False)
        self.assertIn("-vn", cmd)
        self.assertIn("libmp3lame", cmd)
        self.assertIn("320k", cmd)
        self.assertIn("44100", cmd)
        self.assertIn("-y", cmd)
        self.assertEqual(cmd[-1], "out.mp3")

    def test_collect_jobs_scans_directory(self) -> None:
        (self.tmp / "sub").mkdir()
        for name in ("a.mp4", "b.MP4", "ignore.txt"):
            (self.tmp / name).write_bytes(b"x")
        (self.tmp / "sub" / "c.mp4").write_bytes(b"x")

        errors = []
        flat = conv.collect_jobs([str(self.tmp)], None, False, errors)
        self.assertEqual(len(flat), 2)
        self.assertEqual(errors, [])

        errors = []
        deep = conv.collect_jobs([str(self.tmp)], None, True, errors)
        self.assertEqual(len(deep), 3)
        self.assertTrue(all(j.dst.suffix == ".mp3" for j in deep))

    def test_collect_jobs_reports_missing(self) -> None:
        errors = []
        jobs = conv.collect_jobs([str(self.tmp / "nope.mp4")], None, False, errors)
        self.assertEqual(jobs, [])
        self.assertEqual(len(errors), 1)

    def test_convert_makes_valid_mp3(self) -> None:
        src = self.tmp / "sample.mp4"
        make_video(src)
        dst = self.tmp / "sample.mp3"

        res = conv.convert_one(conv.Job(src, dst), FFMPEG, FFPROBE,
                               self.args, show_progress=False)
        self.assertEqual(res.status, "converted", res.detail)
        self.assertGreater(dst.stat().st_size, 0)
        self.assertEqual(audio_codec(dst), "mp3")

        # 时长应接近源文件
        probed = conv.probe(FFPROBE, dst)
        self.assertIsNotNone(probed.duration)
        self.assertAlmostEqual(probed.duration, 1.0, delta=0.2)

    def test_skip_existing_then_overwrite(self) -> None:
        src = self.tmp / "sample.mp4"
        make_video(src)
        dst = self.tmp / "sample.mp3"
        dst.write_bytes(b"old")

        res = conv.convert_one(conv.Job(src, dst), FFMPEG, FFPROBE,
                               self.args, show_progress=False)
        self.assertEqual(res.status, "skipped")
        self.assertEqual(dst.read_bytes(), b"old")

        self.args.overwrite = True
        res = conv.convert_one(conv.Job(src, dst), FFMPEG, FFPROBE,
                               self.args, show_progress=False)
        self.assertEqual(res.status, "converted", res.detail)
        self.assertEqual(audio_codec(dst), "mp3")

    def test_no_audio_is_failed_not_empty_output(self) -> None:
        src = self.tmp / "silent.mp4"
        make_video(src, with_audio=False)
        dst = self.tmp / "silent.mp3"

        res = conv.convert_one(conv.Job(src, dst), FFMPEG, FFPROBE,
                               self.args, show_progress=False)
        self.assertEqual(res.status, "failed")
        self.assertIn("音频", res.detail)
        self.assertFalse(dst.exists())

    def test_same_input_and_output_refused(self) -> None:
        path = self.tmp / "same.mp3"
        path.write_bytes(b"x")
        self.args.overwrite = True
        res = conv.convert_one(conv.Job(path, path), FFMPEG, FFPROBE,
                               self.args, show_progress=False)
        self.assertEqual(res.status, "failed")
        self.assertEqual(path.read_bytes(), b"x")

    def test_main_batch_creates_expected_outputs(self) -> None:
        srcdir = self.tmp / "videos"
        outdir = self.tmp / "music"
        srcdir.mkdir()
        make_video(srcdir / "one.mp4")
        make_video(srcdir / "two.mp4")

        code = conv.main([str(srcdir), "-o", str(outdir), "-j", "2", "-q"])
        self.assertEqual(code, 0)
        self.assertEqual(
            sorted(p.name for p in outdir.glob("*.mp3")),
            ["one.mp3", "two.mp3"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
