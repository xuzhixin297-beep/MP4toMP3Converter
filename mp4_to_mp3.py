#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MP4 -> MP3 批量转换工具（ffmpeg 前端，零第三方依赖）。

用法示例:
    python mp4_to_mp3.py video.mp4
    python mp4_to_mp3.py video.mp4 -b 320k
    python mp4_to_mp3.py "D:\\视频" -o "D:\\音乐" --recursive -j 4
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

__version__ = "1.0.0"

# 目录批量扫描时识别的扩展名（显式传入的文件不检查扩展名）
VIDEO_EXTS = {".mp4"}
BITRATE_RE = re.compile(r"^\d{2,4}k?$", re.IGNORECASE)


# ---------------------------------------------------------------------------
# 工具链定位
# ---------------------------------------------------------------------------
def _find_tool(name: str, explicit: str | None) -> str | None:
    """查找可执行文件：显式路径 > PATH > 常见安装位置。"""
    if explicit:
        p = Path(explicit).expanduser()
        if p.is_file():
            return str(p)
        found = shutil.which(explicit)
        if found:
            return found
        raise FileNotFoundError(f"指定的 {name} 不存在：{explicit}")

    found = shutil.which(name)
    if found:
        return found

    # 便携部署：脚本所在目录下的绿色版 ffmpeg（./ffmpeg.exe、./ffmpeg/bin/、./bin/）
    base = Path(__file__).resolve().parent
    for rel in (f"{name}.exe", f"ffmpeg/bin/{name}.exe", f"bin/{name}.exe"):
        c = base / rel
        if c.is_file():
            return str(c)

    # Windows 上常见的绿色版/安装版位置
    candidates = [
        Path(f"C:/ffmpeg/bin/{name}.exe"),
        Path(f"C:/Program Files/ffmpeg/bin/{name}.exe"),
        Path(os.path.expanduser(f"~/ffmpeg/bin/{name}.exe")),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def require_ffmpeg(args: argparse.Namespace) -> str:
    try:
        exe = _find_tool("ffmpeg", args.ffmpeg)
    except FileNotFoundError as exc:
        sys.exit(f"错误：{exc}")
    if not exe:
        sys.exit(
            "错误：找不到 ffmpeg。\n"
            "  Windows 安装：winget install Gyan.FFmpeg  或从 https://ffmpeg.org/download.html 下载\n"
            "  安装后重开终端，或用 --ffmpeg 指定 ffmpeg.exe 的完整路径。"
        )
    return exe


# ---------------------------------------------------------------------------
# 探测
# ---------------------------------------------------------------------------
@dataclass
class MediaInfo:
    duration: float | None = None
    has_audio: bool | None = None  # None = 无法探测


def probe(ffprobe: str | None, path: Path) -> MediaInfo:
    """用 ffprobe 读取时长与音频流信息；ffprobe 缺失时返回空信息。"""
    info = MediaInfo()
    if not ffprobe:
        return info
    cmd = [
        ffprobe, "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type",
        "-of", "json",
        str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return info
    if proc.returncode != 0:
        return info

    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return info
    streams = data.get("streams") or []
    info.has_audio = any(s.get("codec_type") == "audio" for s in streams)
    try:
        info.duration = float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        info.duration = None
    return info


def probe_container_audio(ffprobe: str, path: Path) -> bool | None:
    """检查输出文件是否含音频流（用于转换后自检）。"""
    return probe(ffprobe, path).has_audio


# ---------------------------------------------------------------------------
# 输入收集
# ---------------------------------------------------------------------------
@dataclass
class Job:
    src: Path
    dst: Path


def collect_jobs(
    inputs: list[str],
    output_dir: Path | None,
    recursive: bool,
    errors: list[str],
) -> list[Job]:
    """把命令行参数展开成待转换任务列表。"""
    files: list[Path] = []
    seen: set[Path] = set()

    for raw in inputs:
        p = Path(raw).expanduser()
        if p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            found = sorted(
                (f for f in it if f.is_file() and f.suffix.lower() in VIDEO_EXTS),
                key=lambda f: str(f).lower(),
            )
            if not found:
                errors.append(f"目录中没有找到 MP4 文件：{p}")
            files.extend(found)
        elif p.is_file():
            files.append(p)
        else:
            errors.append(f"路径不存在：{p}")

    jobs: list[Job] = []
    planned: dict[Path, Path] = {}
    for src in files:
        src = src.resolve()
        if src in seen:
            continue
        seen.add(src)
        dst = (output_dir or src.parent) / (src.stem + ".mp3")
        prev = planned.get(dst)
        if prev is not None:
            errors.append(f"输出名冲突：{prev} 与 {src} 都会生成 {dst}，已跳过后者")
            continue
        planned[dst] = src
        jobs.append(Job(src=src, dst=dst))
    return jobs


# ---------------------------------------------------------------------------
# 转换
# ---------------------------------------------------------------------------
@dataclass
class Result:
    job: Job
    status: str  # converted | skipped | failed | planned
    detail: str = ""
    elapsed: float = 0.0
    size: int = 0
    duration: float | None = None


def build_cmd(
    ffmpeg: str,
    src: Path,
    dst: Path,
    bitrate: str,
    sample_rate: int | None,
    overwrite: bool,
    show_progress: bool,
) -> list[str]:
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel", "error",
        "-y" if overwrite else "-n",
        "-i", str(src),
        "-vn",
        "-map", "0:a:0",
        "-c:a", "libmp3lame",
        "-b:a", bitrate,
        "-map_metadata", "0",
        "-id3v2_version", "3",
    ]
    if sample_rate:
        cmd += ["-ar", str(sample_rate)]
    if show_progress:
        cmd += ["-progress", "pipe:1", "-nostats"]
    cmd.append(str(dst))
    return cmd


def convert_one(
    job: Job,
    ffmpeg: str,
    ffprobe: str | None,
    args: argparse.Namespace,
    show_progress: bool,
) -> Result:
    src, dst = job.src, job.dst
    if dst.resolve() == src.resolve():
        return Result(job, "failed", "输入与输出是同一个文件，已拒绝覆盖")
    if dst.exists() and not args.overwrite:
        return Result(job, "skipped", "输出已存在（加 --overwrite 覆盖）")

    info = probe(ffprobe, src)
    if info.has_audio is False:
        return Result(job, "failed", "源文件没有音频流")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return Result(job, "failed", f"无法创建输出目录 {dst.parent}：{exc}")

    cmd = build_cmd(ffmpeg, src, dst, args.bitrate, args.sample_rate,
                    args.overwrite, show_progress)
    start = time.monotonic()
    try:
        if show_progress:
            ok, err_text = _run_with_progress(cmd, info.duration)
        else:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")
            ok, err_text = proc.returncode == 0, (proc.stderr or "").strip()
    except OSError as exc:
        return Result(job, "failed", f"无法启动 ffmpeg：{exc}")

    elapsed = time.monotonic() - start

    if not ok:
        tail = "\n".join(err_text.splitlines()[-12:]) or "未知错误"
        return Result(job, "failed", f"ffmpeg 转换失败：\n{tail}", elapsed)

    if not dst.exists() or dst.stat().st_size == 0:
        return Result(job, "failed", "转换结束但输出文件为空", elapsed)

    # 自检：输出应含音频流（ffprobe 存在时才验证）
    if ffprobe:
        if probe_container_audio(ffprobe, dst) is False:
            return Result(job, "failed", "输出文件校验失败：没有音频流", elapsed)

    size = dst.stat().st_size
    return Result(job, "converted", "", elapsed, size, info.duration)


def _run_with_progress(cmd: list[str], duration: float | None) -> tuple[bool, str]:
    """运行 ffmpeg 并在同一行刷新百分比；返回 (成功?, 错误文本)。"""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    err_lines: list[str] = []
    last_pct: int = -1
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\r\n")
        if not line:
            continue
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                # out_time_ms 实为微秒（ffmpeg 历史命名）
                us = int(line.split("=", 1)[1])
            except ValueError:
                continue
            if duration and duration > 0:
                pct = int(us / 1_000_000 / duration * 100)
                if pct != last_pct and 0 <= pct <= 100:
                    last_pct = pct
                    bar = "#" * (pct // 4)
                    sys.stderr.write(f"\r  [{bar:<25}] {pct:3d}%")
                    sys.stderr.flush()
        elif line.startswith("progress="):
            continue
        else:
            err_lines.append(line)
    proc.wait()
    if last_pct >= 0:
        sys.stderr.write("\r" + " " * 45 + "\r")
        sys.stderr.flush()
    return proc.returncode == 0, "\n".join(err_lines)


# ---------------------------------------------------------------------------
# 命令行
# ---------------------------------------------------------------------------
def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="mp4_to_mp3.py",
        description="把 MP4 视频里的音轨转换成 MP3（基于 ffmpeg，支持批量与多线程）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python mp4_to_mp3.py video.mp4                    # 输出到同目录 video.mp3\n"
            "  python mp4_to_mp3.py a.mp4 b.mp4 -o out          # 多个文件输出到 out 目录\n"
            "  python mp4_to_mp3.py D:\\videos -o D:\\music --recursive -j 4\n"
            "  python mp4_to_mp3.py video.mp4 -b 320k --overwrite\n"
        ),
    )
    p.add_argument("inputs", nargs="+", metavar="文件或目录",
                   help="MP4 文件，或包含 MP4 的目录（可多个）")
    p.add_argument("-o", "--output", metavar="目录",
                   help="MP3 输出目录（默认与源文件同目录）")
    p.add_argument("-b", "--bitrate", default="192k", metavar="码率",
                   help="MP3 音质码率，如 128k / 192k / 320k（默认 192k）")
    p.add_argument("--sample-rate", type=int, metavar="Hz",
                   help="重采样率，如 44100（默认沿用源采样率）")
    p.add_argument("--recursive", action="store_true",
                   help="递归扫描子目录（配合目录输入）")
    p.add_argument("--overwrite", action="store_true",
                   help="覆盖已存在的 MP3（默认跳过）")
    p.add_argument("-j", "--jobs", type=int, default=1, metavar="N",
                   help="并行转换数量（默认 1）")
    p.add_argument("--dry-run", action="store_true",
                   help="只打印将要执行的任务，不转换")
    p.add_argument("-q", "--quiet", action="store_true",
                   help="只输出错误和最终统计")
    p.add_argument("--ffmpeg", metavar="路径", help="指定 ffmpeg 可执行文件")
    p.add_argument("--ffprobe", metavar="路径", help="指定 ffprobe 可执行文件")
    p.add_argument("-V", "--version", action="version",
                   version=f"%(prog)s {__version__}")

    args = p.parse_args(argv)

    args.bitrate = args.bitrate.strip().lower()
    if args.bitrate.isdigit():
        args.bitrate += "k"
    if not BITRATE_RE.match(args.bitrate):
        p.error(f"码率格式不正确：{args.bitrate}（示例：128k、192k、320k）")
    if args.sample_rate is not None and not (8000 <= args.sample_rate <= 192000):
        p.error("采样率应在 8000–192000 之间")
    if args.jobs < 1:
        p.error("--jobs 必须 >= 1")
    if args.output:
        args.output = Path(args.output).expanduser().resolve()
    return args


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _use_utf8_for_pipes() -> None:
    """输出被重定向/管道时统一使用 UTF-8，避免 Windows 默认代码页乱码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _use_utf8_for_pipes()
    args = parse_args(argv)

    ffmpeg = require_ffmpeg(args)
    try:
        ffprobe = _find_tool("ffprobe", args.ffprobe)
    except FileNotFoundError as exc:
        print(f"[提示] {exc}，将跳过转换前的音频探测。", file=sys.stderr)
        ffprobe = None

    errors: list[str] = []
    jobs = collect_jobs(args.inputs, args.output, args.recursive, errors)
    for msg in errors:
        print(f"[提示] {msg}", file=sys.stderr)

    if not jobs:
        print("没有可转换的文件。", file=sys.stderr)
        return 2

    if args.output:
        try:
            args.output.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            print(f"错误：无法使用输出目录 {args.output}：{exc}", file=sys.stderr)
            return 2

    total = len(jobs)
    if not args.quiet:
        print(f"共 {total} 个文件，输出码率 {args.bitrate}"
              f"{'（并行 ' + str(args.jobs) + '）' if args.jobs > 1 else ''}\n")

    if args.dry_run:
        for i, job in enumerate(jobs, 1):
            print(f"[{i}/{total}] {job.src}\n      -> {job.dst}")
        return 0

    use_progress = (
        not args.quiet
        and args.jobs == 1
        and sys.stderr.isatty()
        and total >= 1
    )

    results: list[Result] = [None] * total  # type: ignore[list-item]
    start = time.monotonic()

    def work(idx: int, job: Job) -> tuple[int, Result]:
        if not args.quiet:
            print(f"[{idx + 1}/{total}] {job.src.name}")
            print(f"      -> {job.dst}")
        return idx, convert_one(job, ffmpeg, ffprobe, args, use_progress)

    if args.jobs == 1:
        for idx, job in enumerate(jobs):
            i, res = work(idx, job)
            results[i] = res
            _print_result(res, args.quiet)
    else:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = [pool.submit(work, i, j) for i, j in enumerate(jobs)]
            for fut in as_completed(futures):
                i, res = fut.result()
                results[i] = res
                _print_result(res, args.quiet)

    elapsed = time.monotonic() - start
    converted = [r for r in results if r.status == "converted"]
    skipped = [r for r in results if r.status == "skipped"]
    failed = [r for r in results if r.status == "failed"]

    print()
    print("=" * 52)
    print(f"成功 {len(converted)} · 跳过 {len(skipped)} · 失败 {len(failed)}"
          f" · 总耗时 {elapsed:.1f}s")
    if converted:
        total_size = sum(r.size for r in converted)
        print(f"输出总大小 {human_size(total_size)}")
    if failed:
        print("\n失败明细：")
        for r in failed:
            print(f"  - {r.job.src}\n    {r.detail}")
    if errors:
        print(f"\n另有 {len(errors)} 条输入提示（见上方）。")

    return 0 if not failed and not errors else 1


def _print_result(res: Result, quiet: bool) -> None:
    if res.status == "converted":
        if quiet:
            print(f"完成 {res.job.dst.name}（{human_size(res.size)}，{res.elapsed:.1f}s）")
        else:
            speed = f"{res.duration / res.elapsed:.1f}x" if res.duration and res.elapsed > 0 else "-"
            print(f"      完成：{human_size(res.size)} · 用时 {res.elapsed:.1f}s · 速度 {speed}\n")
    elif res.status == "skipped":
        print(f"      跳过：{res.detail}\n")
    else:
        print(f"      失败：{res.detail}\n")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr)
        sys.exit(130)
