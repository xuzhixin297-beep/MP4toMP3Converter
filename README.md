# MP4 → MP3 Convertor

把 MP4 视频里的音轨转换成 MP3 的小工具：单文件、整目录批量、多线程并行，基于 ffmpeg，**不依赖任何第三方 Python 包**。

## 特性

- 单个文件或整个目录（可递归）批量转换
- 可调码率（128k / 192k / 320k …）与采样率
- 多线程并行转换（`-j`）
- Windows 下支持把文件直接拖到 `convert.bat` 上转换
- 转换完成后自动校验输出是否真的包含音频流
- 中文/空格路径、大小写扩展名（`.MP4`）均可正常处理

## 环境要求

| 依赖 | 说明 |
| --- | --- |
| Python 3.9+ | 运行脚本 |
| ffmpeg / ffprobe | 实际执行转换；ffprobe 缺失时会退化为不做预检 |

安装 ffmpeg（任选一种）：

```powershell
winget install Gyan.FFmpeg
# 或
choco install ffmpeg
```

也可以从 <https://ffmpeg.org/download.html> 下载后把 `bin` 目录加入 `PATH`，或者用 `--ffmpeg` / `--ffprobe` 直接指定 exe 路径。

## 快速开始

```bash
git clone https://github.com/xuzhixin297-beep/MP4toMP3Converter.git
cd MP4toMP3Convertor
```

```bash
# 1. 单个文件：在同目录生成 video.mp3
python mp4_to_mp3.py video.mp4

# 2. 多个文件输出到指定目录，码率 320k
python mp4_to_mp3.py a.mp4 b.mp4 -o D:\music -b 320k

# 3. 整个目录（含子目录）批量转换，4 个并行
python mp4_to_mp3.py D:\videos -o D:\music --recursive -j 4

# 4. 先看看会转换哪些文件，不真正执行
python mp4_to_mp3.py D:\videos -o D:\music --recursive --dry-run
```

Windows 上也可以直接把一个或多个 MP4 文件拖到 `convert.bat` 上，松手即开始转换，输出在源文件旁边。

## 参数

```
python mp4_to_mp3.py [-h] [-o 目录] [-b 码率] [--sample-rate Hz] [--recursive]
                     [--overwrite] [-j N] [--dry-run] [-q]
                     [--ffmpeg 路径] [--ffprobe 路径] [-V]
                     文件或目录 [文件或目录 ...]
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `-o, --output` | 源文件同目录 | MP3 输出目录，不存在会自动创建 |
| `-b, --bitrate` | `192k` | MP3 码率，可写 `128k`、`320k` 或纯数字 `192` |
| `--sample-rate` | 沿用源 | 重采样率，如 `44100` |
| `--recursive` | 关 | 递归扫描子目录（仅对目录输入生效） |
| `--overwrite` | 关 | 覆盖已存在的 MP3；默认跳过 |
| `-j, --jobs` | `1` | 并行转换数量 |
| `--dry-run` | 关 | 只列出任务，不转换 |
| `-q, --quiet` | 关 | 精简输出 |
| `--ffmpeg` / `--ffprobe` | 自动查找 | 手动指定可执行文件 |
| `-V, --version` | | 显示版本 |

目录扫描只识别 `.mp4` 文件；显式写在命令行上的文件不限制扩展名（比如 `.mov`、`.m4v` 也能直接转换）。

## 工作原理

核心就是一条 ffmpeg 命令：

```bash
ffmpeg -i input.mp4 -vn -map 0:a:0 -c:a libmp3lame -b:a 192k -map_metadata 0 -id3v2_version 3 output.mp3
```

- `-vn` 丢弃视频，`-map 0:a:0` 只取第一条音轨
- `-c:a libmp3lame` 用 LAME 编码 MP3
- `-map_metadata 0` 尽量保留标题、艺术家等元数据
- 转换后用 ffprobe 自检输出确实含音频流，避免生成 0 字节或损坏文件

## 开发与测试

```bash
python -m unittest discover -s tests -v
```

测试会用 ffmpeg 在临时目录生成 1 秒的合成视频，覆盖单文件转换、目录批量、跳过/覆盖、无音轨报错、同名保护等 8 个用例，不读写仓库文件。

## 常见问题

**提示找不到 ffmpeg？**
安装后需要重开终端让 `PATH` 生效，或这样指定：

```bash
python mp4_to_mp3.py video.mp4 --ffmpeg "C:\ffmpeg\bin\ffmpeg.exe"
```

**视频本身没有声音？**
工具会直接报 `源文件没有音频流` 并计入失败，不会生成空 MP3。

**输出已存在？**
默认跳过，不会覆盖；需要覆盖时加 `--overwrite`。

**转换 MP3 音质怎么选？**
语音/播客 128k 足够，音乐建议 192k，追求接近原盘用 320k。再高对 MP3 没有意义。

## 许可证

[MIT](LICENSE)
