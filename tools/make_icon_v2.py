# SPDX-License-Identifier: MIT
"""Build all Windows icons from the gallery SVG using local Edge, no network assets."""
from pathlib import Path
import io
import os
import shutil
import struct
import subprocess
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / 'src/web/screendash.svg'
OUT = ROOT / 'assets/icon'
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render() -> Image.Image:
    candidates = [Path(os.environ[k]) / 'Microsoft/Edge/Application/msedge.exe'
                  for k in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA') if k in os.environ]
    edge = next((p for p in candidates if p.is_file()), None)
    if not edge:
        raise RuntimeError('生成图标需要 Microsoft Edge')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        folder = Path(work)
        page = folder / 'art.html'
        png = folder / 'render.png'
        page.write_text('<!doctype html><meta charset="utf-8"><style>body{margin:0}'
                        'svg{display:block;width:2048px;height:2048px}</style>' +
                        SVG.read_text(encoding='utf-8'), encoding='utf-8')
        subprocess.run([str(edge), '--headless=new', '--disable-gpu', '--no-first-run',
                        '--disable-background-networking', '--hide-scrollbars',
                        '--force-device-scale-factor=1', '--default-background-color=00000000',
                        '--window-size=2048,2048', f'--user-data-dir={folder / "edge"}',
                        f'--screenshot={png}', page.as_uri()], check=True, timeout=45)
        with Image.open(png) as im:
            img = im.convert('RGBA')
        if (img.size != (2048, 2048) or img.getpixel((0, 0))[3] or
                img.getpixel((1024, 1024))[2] < 180 or img.getpixel((1024, 480))[1] < 190):
            raise ValueError('图标透明度、尺寸或图形渲染异常')
        return img


def write_ico(frames):
    # Framework WinForms Icon.ToBitmap can misread small PNG entries as DIBs.
    # Use 32-bit BGRA + padded AND mask for all taskbar sizes; PNG for large art.
    directory = bytearray(struct.pack('<HHH', 0, 1, len(SIZES)))
    payload = bytearray()
    for n in SIZES:
        img = frames[n]
        if n <= 64:
            dib = struct.pack('<IiiHHIIiiII', 40, n, 2*n, 1, 32, 0, n*n*4, 0, 0, 0, 0)
            pixels = img.tobytes('raw', 'BGRA', 0, -1)
            stride = ((n + 31) // 32) * 4
            mask = bytearray(stride * n)
            for y in range(n):
                for x in range(n):
                    if not img.getpixel((x, y))[3]:
                        mask[(n - y - 1)*stride + x//8] |= 128 >> (x % 8)
            data = dib + pixels + mask
        else:
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            data = buf.getvalue()
        offset = 6 + 16*len(SIZES) + len(payload)
        directory.extend(struct.pack('<BBBBHHII', n%256, n%256, 0, 0, 1, 32, len(data), offset))
        payload.extend(data)
    ico = OUT / 'screendash.ico'
    ico.write_bytes(directory + payload)
    with Image.open(ico) as icon:
        assert icon.ico.sizes() == {(n, n) for n in SIZES}
        for n in SIZES:
            assert icon.ico.getimage((n, n)).tobytes() == frames[n].tobytes()
    shutil.copyfile(ico, OUT.parent / 'app.ico')


def main():
    img = render()
    OUT.mkdir(parents=True, exist_ok=True)
    frames = {}
    for n in (*SIZES, 1024):
        # Let the shape occupy the entire small Windows icon cell.
        source = img.crop((35, 35, 2013, 2013)) if n <= 32 else img
        frames[n] = source.resize((n, n), Image.Resampling.LANCZOS)
        frames[n].save(OUT / f'screendash-{n}.png')
    write_ico(frames)
    shutil.copyfile(OUT / 'screendash-256.png', OUT.parent / 'app.png')
    print('Windows ICO:', SIZES)


if __name__ == '__main__':
    main()
