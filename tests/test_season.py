"""Verify every new loop end to end without any device or user files."""
import sys
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from assets import AssetStore
from editor_server import EditorService, PageStore
from msdisplay import rgb_to_uyvy
from panel_color import PanelColor, compensate
from studio import COLLECTION, SLOTS, theme_page

ORIGINAL = {'tide', 'horizon', 'silk', 'vermilion', 'nocturne'}
NEW = [k for k in COLLECTION if k not in ORIGINAL]


def test_panel_color_modes(tmp_path):
    settings = PanelColor(tmp_path)
    assert settings.profile == 'clear'
    ramp = Image.frombytes('L', (256, 1), bytes(range(256))).convert('RGB')
    for profile in ['original', 'clear', 'vivid']:
        settings.save(profile)
        assert PanelColor(tmp_path).profile == profile
        pixels = np.array(compensate(ramp, profile), dtype=int)[0]
        assert np.all(pixels[0] == 0) and np.all(pixels[-1] == 255)
        assert np.all(np.diff(pixels, axis=0) >= 0) and np.all(pixels[:, 0] == pixels[:, 2])
        assert (pixels[96, 0] == 96) if profile == 'original' else (pixels[96, 0] < 96)
    with pytest.raises(ValueError):
        settings.save('unknown')
    assert settings.profile == 'vivid'
    settings.path.write_text('not json')
    assert PanelColor(tmp_path).profile == 'clear'


def test_uyvy_601_saturated_pairs_and_gray():
    for rgb, expected in [((255, 0, 0), (90, 82, 240, 82)), ((0, 0, 255), (240, 41, 110, 41)),
                          ((0, 255, 0), (54, 144, 34, 144)), ((255, 255, 255), (128, 235, 128, 235))]:
        assert rgb_to_uyvy(bytes(rgb)*2, 2, 1) == bytes(expected)
    assert rgb_to_uyvy(bytes([0, 0, 0, 255, 255, 255]), 2, 1) == bytes([128, 16, 128, 235])


@pytest.mark.parametrize('theme', NEW)
def test_new_theme(theme, tmp_path):
    store = AssetStore(tmp_path/'assets')
    pair = []
    for slot, (w, h, _) in SLOTS.items():
        page = theme_page(theme, slot)
        path = store.resolve(page.background['path'])
        with Image.open(path.with_suffix('.jpg')) as poster:
            assert poster.size == (w, h)
        with av.open(str(path)) as clip:
            stream = clip.streams.video[0]
            assert len(clip.streams)==1 and stream.codec_context.name=='h264' and stream.pix_fmt=='yuv420p'
            assert (stream.width, stream.height) == (w,h)
            samples = []
            for index,frame in enumerate(clip.decode(video=0)):
                assert frame.pts * frame.time_base * stream.average_rate == index
                plane = frame.planes[0]
                samples.append(np.frombuffer(plane, dtype=np.uint8).reshape(-1,plane.line_size)[:h:8,:w:8].astype(int))
            assert len(samples) == 192 == stream.frames and stream.average_rate == 24
            assert np.abs(samples[len(samples)//2]-samples[0]).mean() > .2
            delta = np.abs(np.diff(samples,axis=0)).mean(axis=(1,2))
            wrap = np.abs(samples[-1]-samples[0]).mean()
            assert wrap <= 2 * np.percentile(delta,99) + .7, (theme,slot,wrap)
            pair.append((len(samples),stream.average_rate))
    assert pair[0] == pair[1]
    store.close()


def test_apply_all_and_restore(tmp_path):
    assert set(NEW)=={'noir','mocha','cypress','ronin','drive','isle','byte','wave'}
    assert ORIGINAL.issubset(COLLECTION)
    service = EditorService(PageStore(tmp_path/'pages.json'),store=AssetStore(tmp_path/'assets'))
    boot = service.bootstrap()
    original = boot['livePages']
    for key in NEW:
        pages = list(boot['themes'][key].values())
        result = service.mutate_pages({'action':'compose', 'pages':pages, 'publish':True})
        assert all(result['livePages'][slot]['background']['path']==f'assets/studio/{key}-{slot}.mp4' for slot in SLOTS)
        restored = service.mutate_pages({'action':'restore','slot':'all'})
        assert restored['livePages']==original
    service.store.close()
