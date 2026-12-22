from __future__ import annotations

import fcntl
import os
import pty
import select
import shutil
import struct
import tempfile
import termios
import time
from pathlib import Path

import pyte
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets" / "story-demo.gif"
COLS, ROWS = 100, 40
FONT_SIZE = 14
PAD_X, PAD_Y = 20, 44

NAMED = {
    "black": (24, 24, 27),
    "red": (248, 113, 113),
    "green": (74, 222, 128),
    "brown": (250, 204, 21),
    "yellow": (250, 204, 21),
    "blue": (96, 165, 250),
    "magenta": (232, 121, 249),
    "cyan": (34, 211, 238),
    "white": (244, 244, 245),
    "default": (228, 228, 231),
    "brightblack": (113, 113, 122),
    "brightred": (252, 165, 165),
    "brightgreen": (134, 239, 172),
    "brightbrown": (253, 224, 71),
    "brightyellow": (253, 224, 71),
    "brightblue": (147, 197, 253),
    "brightmagenta": (240, 171, 252),
    "brightcyan": (103, 232, 249),
    "brightwhite": (250, 250, 250),
}


def font() -> ImageFont.FreeTypeFont:
    for path in (
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Supplemental/Andale Mono.ttf",
        "/Library/Fonts/Menlo.ttc",
    ):
        if Path(path).is_file():
            return ImageFont.truetype(path, FONT_SIZE)
    return ImageFont.load_default()


def rgb(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if not value or value == "default":
        return fallback
    named = NAMED.get(value.replace(" ", "").lower())
    if named:
        return named
    if len(value) == 6:
        try:
            return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
        except ValueError:
            return fallback
    return fallback


def paint(screen: pyte.Screen, face: ImageFont.ImageFont, cell_w: int, cell_h: int) -> Image.Image:
    width = PAD_X * 2 + COLS * cell_w
    height = PAD_Y + 18 + ROWS * cell_h
    image = Image.new("RGB", (width, height), (8, 8, 8))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=12, outline=(39, 39, 42), width=1)
    draw.ellipse((16, 14, 28, 26), fill=(255, 95, 87))
    draw.ellipse((34, 14, 46, 26), fill=(254, 188, 46))
    draw.ellipse((52, 14, 64, 26), fill=(40, 200, 64))
    title = "story"
    tw = draw.textlength(title, font=face)
    draw.text(((width - tw) / 2, 12), title, fill=(161, 161, 170), font=face)
    for y in range(ROWS):
        x = 0
        while x < COLS:
            char = screen.buffer[y][x]
            fg = rgb(char.fg, NAMED["default"])
            bg = NAMED["black"] if char.bg == "default" else rgb(char.bg, (8, 8, 8))
            start = x
            run = [char.data or " "]
            x += 1
            while x < COLS:
                nxt = screen.buffer[y][x]
                nfg = rgb(nxt.fg, NAMED["default"])
                nbg = NAMED["black"] if nxt.bg == "default" else rgb(nxt.bg, (8, 8, 8))
                if nfg != fg or nbg != bg:
                    break
                run.append(nxt.data or " ")
                x += 1
            px, py = PAD_X + start * cell_w, PAD_Y + y * cell_h
            if bg != (8, 8, 8):
                draw.rectangle((px, py, px + len(run) * cell_w, py + cell_h), fill=bg)
            text = "".join(run)
            if text.strip():
                draw.text((px, py), text, fill=fg, font=face)
    return image


def set_winsize(fd: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))


def capture() -> list[Image.Image]:
    work = Path(tempfile.mkdtemp(prefix="story-demo-"))
    (work / "config").mkdir()
    example = (ROOT / "config" / "story.example.yaml").read_text(encoding="utf-8")
    (work / "config" / "story.yaml").write_text(example.replace("backend: st", "backend: none"), encoding="utf-8")
    env = os.environ.copy()
    env.pop("NO_COLOR", None)
    env["STORY_DEMO_ROOT"] = str(work)
    env["TERM"] = "xterm-256color"
    env["COLUMNS"] = str(COLS)
    env["LINES"] = str(ROWS)
    env["FORCE_COLOR"] = "1"
    pid, fd = pty.fork()
    if pid == 0:
        set_winsize(0)
        os.chdir(work)
        os.execve(str(ROOT / ".venv" / "bin" / "python"), [str(ROOT / ".venv" / "bin" / "python"), str(ROOT / "scripts" / "demo_cli.py")], env)
    set_winsize(fd)
    screen = pyte.Screen(COLS, ROWS)
    stream = pyte.ByteStream(screen)
    face = font()
    cell_w = max(8, int(round(face.getlength("M"))))
    cell_h = FONT_SIZE + 6
    frames: list[Image.Image] = []
    last_paint = 0.0
    last_data = time.time()
    deadline = time.time() + 45
    try:
        while time.time() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.02)
            now = time.time()
            if ready:
                try:
                    chunk = os.read(fd, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                stream.feed(chunk)
                last_data = now
                continue
            if now - last_data >= 0.04 and now - last_paint >= 0.1:
                frames.append(paint(screen, face, cell_w, cell_h))
                last_paint = now
        frames.append(paint(screen, face, cell_w, cell_h))
    finally:
        shutil.rmtree(work, ignore_errors=True)
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.waitpid(pid, 0)
        except OSError:
            pass
    return frames


def main() -> None:
    frames = capture()
    if len(frames) < 8:
        raise SystemExit(f"too few frames: {len(frames)}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    palette = frames[min(len(frames) // 3, len(frames) - 1)].quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    converted = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    converted[0].save(OUT, save_all=True, append_images=converted[1:], duration=100, loop=0, optimize=False)
    print(f"{OUT}  frames={len(converted)}  size={OUT.stat().st_size}")


if __name__ == "__main__":
    main()
