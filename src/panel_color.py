"""Panel-only compensation. Never bake the response of a display into artwork."""
import json
import threading
from pathlib import Path

from PIL import Image, ImageEnhance


def _curve(strength):
    # Fixed S-curve with a little extra shadow density; pin black and white.
    return [round(255 * (v - strength * v * (1-v) * (.68-v)))
            for v in (i/255 for i in range(256))] * 3


PROFILES = {'original': (_curve(0), 1.), 'clear': (_curve(.72), 1.08),
            'vivid': (_curve(1.05), 1.16)}


def compensate(image: Image.Image, profile: str) -> Image.Image:
    if profile == 'original':
        return image
    curve, saturation = PROFILES[profile]
    return ImageEnhance.Color(image.point(curve)).enhance(saturation)


class PanelColor:
    def __init__(self, config: Path):
        self.path = config / 'panel-color.json'
        self._lock = threading.Lock()
        self.profile = 'clear'
        try:
            raw = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(raw, dict) and raw.get('VMAXB01') in PROFILES:
                self.profile = raw['VMAXB01']
        except (OSError, ValueError, TypeError):
            pass

    def save(self, profile):
        if not isinstance(profile, str) or profile not in PROFILES:
            raise ValueError('未知的冷头屏色彩模式')
        with self._lock:
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps({'VMAXB01': profile}), encoding='utf-8')
            tmp.replace(self.path)
            self.profile = profile
        return {'profile': profile}
