"""Decode the bundled originals, not the user's media or physical displays."""
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

av = pytest.importorskip('av')
COLLECTION = Path(__file__).resolve().parents[1] / 'src' / 'web' / 'collection'
THEMES = ('vermilion', 'silk', 'horizon')
PANELS = {'square': (480, 480), 'tall': (960, 360)}


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('panel', PANELS)
def test_motion_pair(theme, panel):
    base = COLLECTION / f'{theme}-{panel}'
    with Image.open(base.with_suffix('.jpg')) as cover:
        assert cover.size == PANELS[panel]
        poster = np.array(cover.convert('RGB'), dtype=np.int16)
    with av.open(str(base.with_suffix('.mp4'))) as clip:
        assert len(clip.streams) == 1
        stream = clip.streams.video[0]
        assert stream.codec_context.name == 'h264'
        assert stream.pix_fmt == 'yuv420p'
        assert (stream.width, stream.height) == PANELS[panel]
        assert stream.average_rate == 24
        assert stream.duration * stream.time_base == 8
        frames, keyframes = [], []
        for index, frame in enumerate(clip.decode(video=0)):
            assert frame.pts * frame.time_base * 24 == index
            if frame.key_frame:
                keyframes.append(index)
            if index == 0:
                first = frame.to_ndarray(format='rgb24')
                assert np.abs(first - poster).mean() < 6
            # Sample luminance to measure motion without retaining full RGB clips.
            plane = frame.planes[0]
            y = np.frombuffer(plane, dtype=np.uint8).reshape(-1, plane.line_size)
            frames.append(y[:frame.height:4, :frame.width:4].astype(np.int16))
    assert len(frames) == 192
    motion = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    wrap = np.abs(frames[-1] - frames[0]).mean()
    # Compare like with like. IDRs refresh the grain even on a still sky,
    # so a predictive B-frame would underestimate the loop's ordinary motion.
    assert keyframes[0] == 0 and len(keyframes) >= 2
    to_keyframe = motion[np.asarray(keyframes[1:]) - 1]
    assert np.median(motion) > .25
    assert .25 * np.median(motion) < wrap < 1.5 * np.median(to_keyframe)


def test_motion_download_size():
    assets = [COLLECTION / f'{theme}-{panel}.{ext}'
              for theme in THEMES for panel in PANELS for ext in ('jpg', 'mp4')]
    assert sum(asset.stat().st_size for asset in assets) < 20_000_000
