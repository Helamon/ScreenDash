# ScreenDash 2.2 · 双屏美术、来源与再生成 / Artwork & provenance

仓库包含 **13 套**可直接使用的双屏主题：12 套无声动景和 1 套实时监控布局。播放、运行或构建无需取得原图。另有 **12 套仅提供制作代码**，不含其封面、视频或底图。所有制作工具都读取本地文件，不会代你获取授权或下载素材。

**13 pairs ship ready to use**: 12 silent loops per display plus one live dashboard. No source photos are needed to run or build the app. **12 more pairs are recipes only**: no plates, posters or videos. The renderers work locally; obtain suitable inputs and check their terms before use. Optional renders stay in `.art/local/`, outside the built-in gallery.

**许可 / License.** Copyright (c) 2026 the ScreenDash authors. 本项目代码和作者享有权利的原创美术贡献（含程序绘制、构图、动画、封面、布局和图标）按 [MIT](../LICENSE) 提供；复制或分发实质部分请保留版权及许可声明。MIT 不改变下列原作、复制品、外部数据和第三方工具本身的权利状态，也不授予商标权或暗示背书。**The code and the authors’ original artwork contributions are MIT-licensed.** The license does not relicense third-party material, including public-domain and CC0 inputs. No endorsement is implied.

来源按 Windows x64 2.2.0 随附的《主题与素材出处》与各脚本的实际输入整理。原清单题头沿用 2.1，列的是较大的一组作品，**不是本仓库的分发清单**。下文的授权说明来自该记录；链接指向原作者或托管方，复用时应查看原页面，并考虑使用地的法律。不要把 `.art/`、第三方原图、未经核实的成片或本机字体打进发行包。

## 随仓库提供的 13 套 / Included

每套包含 `square`（480×480）与 `tall`（960×360，旋转前的横向画布）。12 套动景各有两条 8 秒 H.264 / YUV 4:2:0 MP4 和两张 JPEG，命名为 `<id>-<slot>.mp4`、`<id>-<slot>.jpg`。`tide` 在 `src/web/abyss/`，其余动景在 `src/web/collection/`。`nocturne` 在 `src/web/nocturne/`，使用两份 JSON 与两张 JPEG。合计 **24 MP4、26 JPEG、2 JSON**。

| ID 与名称 | 制作源 | 原创内容、输入 |
|---|---|---|
| `tide` 潮汐之下 | [abyss.py](../tools/abyss.py) | 程序绘制水母组织、深海光场与运动；30 fps。 |
| `horizon` 光子环、`silk` 霓裳、`vermilion` 朱霞 | [art_motion.py](../tools/art_motion.py) | 由几何与噪声生成光环、绸缎、山水；24 fps。 |
| `mocha` 月牙咖啡、`isle` 云鲸邮局、`byte` 霓虹兔小队 | [art_pixel.py](../tools/art_pixel.py) | 原创像素角色、场景与粒子；160×160、320×120 放大三倍，24 fps，封面为从 0 起算的第 26 帧。 |
| `nocturne` 极夜 | [square.json](../src/web/nocturne/square.json)、[tall.json](../src/web/nocturne/tall.json)、[widgets.py](../src/widgets.py) | 实时绘制本地监控组件，封面用示例值；没有背景照片或视频。 |
| `noir` 霓虹夜航、`ronin` 雪落无声、`drive` 逐日公路 | [art_cinema.py](../tools/art_cinema.py) | 24 fps；下列三张摄影作品分别参与合成。 |
| `wave` 赤日神奈川、`cypress` 星涡与柏树 | [art_museum.py](../tools/art_museum.py) | 24 fps；下列两幅公有领域美术作品的动效改编。 |

### 五项外部来源 / Five inputs behind the included renders

仅重新渲染对应主题时需要。按表中相对路径保存 JPEG（不要保存 HTML）。[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) 是权利人作出的公共领域贡献声明及后备许可；[Public Domain Mark](https://creativecommons.org/publicdomain/mark/1.0/) 是状态标识而非授予新权利的许可。以下五项不应统一标成 MIT 或统一标成 CC0。

| 输入位置、原尺寸 | 出处与权利记录 | 改编方式 |
|---|---|---|
| `noir` · `.art/cinema/city.jpg` · 2300×1528 | Wilfredo Rodríguez (Wilfredor), [Hong Kong skyscrapers in a night of typhoon](https://commons.wikimedia.org/wiki/File:Hong_Kong_skyscrapers_in_a_night_of_typhoon.jpg) · CC0 1.0 · [JPEG](https://upload.wikimedia.org/wikipedia/commons/8/8d/Hong_Kong_skyscrapers_in_a_night_of_typhoon.jpg) | 重新取景与霓虹调色，重建天际线、水面，绘制剪影和雨层。 |
| `ronin` · `.art/cinema/fuji.jpg` · 1967×1465 | Carpkazu（Commons 署名）, [Mt,Fuji 2007 Winter 28000Ft.JPG](https://commons.wikimedia.org/wiki/File:Mt,Fuji_2007_Winter_28000Ft.JPG#Licensing) · 权利人声明放入公有领域 · [JPEG](https://upload.wikimedia.org/wikipedia/commons/2/2c/Mt%2CFuji_2007_Winter_28000Ft.JPG) | 取峰峦明暗作墨色山景，叠加人物、朱日、雪雾。 |
| `drive` · `.art/cinema/desert.jpg` · 9500×2632 | Mgimelfarb, [Monument Valley Arizona Panoramic](https://commons.wikimedia.org/wiki/File:Monument_Valley_Arizona_Panoramic.jpg) · CC0 1.0 · [JPEG](https://upload.wikimedia.org/wikipedia/commons/6/6b/Monument_Valley_Arizona_Panoramic.jpg) | 分离岩塔，重构夕阳与地表，绘制复古跑车和移动公路。 |
| `wave` · `.art/museum/wave.jpg` · 8242×5640 | 葛饰北斋 Katsushika Hokusai, [神奈川沖浪裏 / The Great Wave off Kanagawa](https://commons.wikimedia.org/wiki/File:Great_Wave_off_Kanagawa2.jpg#Licensing)，约 1830–1832，美国国会图书馆藏本，Durova 修复 · Commons 标为公有领域 · [JPEG](https://upload.wikimedia.org/wikipedia/commons/0/0d/Great_Wave_off_Kanagawa2.jpg) | 去题签、重调纸色与靛蓝，加入朱日，分区形变浪尖、船与前景，重绘飞沫和远鸟。 |
| `cypress` · `.art/museum/night.jpg` · 1920×1520 | Vincent van Gogh, [星月夜 / The Starry Night](https://commons.wikimedia.org/wiki/File:Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg#Licensing)，1889，Museum of Modern Art, New York / Google Art Project · Commons 标为公有领域平面画作的忠实复制 · [1920 px JPEG](https://upload.wikimedia.org/wikipedia/commons/thumb/e/ea/Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg/1920px-Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg) | 重构柏树村庄与月牙星涡两处取景，重映蓝金色阶，沿笔触做旋流、树梢形变和独立光照。 |

<details>
<summary>五张制作输入的 SHA-256（不是成片哈希）</summary>

```text
bbf03b141b82e43f8a798db8bf899154791a3bd0195d2a0ca5f6935f0411a241  .art/cinema/city.jpg
58960804c3f843b44def915cda11b51cc2fa6fb7c597d9b40a835388ad09d72b  .art/cinema/fuji.jpg
c2673172dddfbbb3d9b09bf2b8388ce05a3e0eb62f85503c17ec673b47f7ce3b  .art/cinema/desert.jpg
9bf636031af28964ced1028bf72f57fa50a9b04f7e62549d61d75eb385f649cb  .art/museum/wave.jpg
aa1dec0a7c09e31432d2267e65cbdde6170b544ad91286f51d921a1b90399352  .art/museum/night.jpg
```

例如 `Get-FileHash .art/cinema/city.jpg -Algorithm SHA256`。托管方替换文件或重新编码缩略图会改变哈希；若不同，请核对版本与许可，不要据此认定下载文件与原输入相同。
</details>

## 本地再生成 / Local build

在仓库根目录用 PowerShell 运行。先按项目说明建好 Windows x64 Python 3.13 虚拟环境并安装 [依赖](../requirements.txt)。七个动景脚本使用 NumPy、Pillow 和 PyAV (`av`，须有 `libx264` 编码器)，无需额外的 `ffmpeg.exe`。下面的预览不改仓库成片；正式渲染会**覆盖对应文件**，建议先备份。图像库、编码器、系统字体版本及更换输入均可能使输出有差别。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -c "import av, numpy, PIL; print(av.codec.Codec('libx264', 'w').name)"
New-Item -ItemType Directory -Force -Path .art/cinema,.art/museum,.art/space,.art/anime | Out-Null

# 无外部输入：先看静帧
& $py -B tools/abyss.py --output .art/tide
& $py -B tools/art_motion.py --preview .art/motion
& $py -B tools/art_pixel.py --proof

# 放好上表五张图后预览；也可一次只指定一个主题 ID
& $py -B tools/art_cinema.py --proof noir ronin drive
& $py -B tools/art_museum.py preview wave cypress
```

```powershell
# 正式渲染：无须一次运行全部命令
& $py -B tools/abyss.py --render
& $py -B tools/art_motion.py
& $py -B tools/art_pixel.py mocha isle byte
& $py -B tools/art_cinema.py noir ronin drive
& $py -B tools/art_museum.py render wave cypress

# 检查仓库现有视频和封面，不需要外部照片
& $py -B tools/art_pixel.py --check
& $py -B tools/art_museum.py check wave cypress
```

**极夜**：JSON 即可编辑源文件。下面用示例数据重绘两张封面；不访问传感器，不更改布局。中文显示依赖本机可用的中文字体，字体文件不随仓库分发。

```powershell
@'
import sys
from pathlib import Path
sys.path.insert(0, 'src')
from studio import theme_page
from widgets import PageRenderer
values = {'cpu.load':16, 'cpu.temp':48, 'cpu.freq':3150, 'cpu.power':65,
          'gpu.load':28, 'gpu.temp':44, 'gpu.clock':1485, 'gpu.power':125,
          'ram.percent':52, 'ram.used':16.2, 'net.down':2.4, 'net.up':0.1}
for slot in ('square', 'tall'):
    poster = PageRenderer(theme_page('nocturne', slot)).render(values)
    poster.save(Path('src/web/nocturne') / f'nocturne-{slot}.jpg', quality=96, subsampling=0)
'@ | .\.venv\Scripts\python.exe -B -
```

**图标**：项目原创 [流光 SVG](../src/web/screendash.svg) 是唯一图形输入。[make_icon_v2.py](../tools/make_icon_v2.py) 使用已安装的 Windows Microsoft Edge 浏览器（仅有 WebView2 不够）无头渲染本地 SVG，Pillow 缩放、写入并校验多尺寸 ICO。运行 `& $py -B tools/make_icon_v2.py` 重建 `assets/icon/` 下的 PNG、ICO，同时写入本地兼容副本 `assets/app.ico` 和 `assets/app.png`。仅用可信 SVG；不要将来源不明的活动内容交给浏览器执行。

## 仅提供制作代码的 12 套 / Recipes only

以下输入与输出均**不随仓库分发**。摄影、观测资料和插画底图各自适用独立条件，并非全部禁止使用，也并非全部可按 MIT 转授权。保存时按下列文件名重命名，脚本不会联网。未取得适用权利时改用自制或许可明确的底图。所有这些主题的正式输出在 `.art/local/`，不会自动加入内置目录；可在编辑器中将自有视频作为对应屏幕的背景。发布自己的版本前，另行审查所有输入和输出、更新署名、说明和许可。

### 航天影像：`atlas`、`orbit`、`corona`、`nebula`，以及混合来源 `keep`

查看 [NASA 图片与媒体使用指南](https://www.nasa.gov/nasa-brand-center/images-and-media/)、[JPL 影像使用条款](https://www.jpl.nasa.gov/jpl-image-use-policy/)（`atlas`、`nebula`）以及各项具体署名和限制。不要把这些资料一律当成 CC0，也不要使用官方标志或暗示 NASA、JPL、Caltech、各科学团队或原作者认可本项目。以下效果属于艺术合成，不是科学模拟或实况记录。

除 `keep` 外，使用 [art_space.py](../tools/art_space.py)，输入保存到 `.art/space/`：

- **`atlas` 赤砂巡航**：NASA/JPL-Caltech/MSSS，Curiosity Mastcam。分别下载 [PIA16768 — Mount Sharp Panorama in White-Balanced Colors](https://images-assets.nasa.gov/image/PIA16768/PIA16768~orig.jpg) → `mars.jpg`；[PIA20841 — Martian Mesas in Murray Buttes Area, Sol 1434](https://images-assets.nasa.gov/image/PIA20841/PIA20841~orig.jpg) → `PIA20841.jpg`；[PIA20842 — Cluster of Martian Mesas on Lower Mount Sharp, Sols 1438 and 1439](https://images-assets.nasa.gov/image/PIA20842/PIA20842~orig.jpg) → `PIA20842.jpg`。从三张全景裁切远山、台地与近地岩石，分层视差，加绘天空、星体、飞行器和尘雾。替换时可按脚本采样宽高 3200×443、4800×1002、3200×461 准备对应的地貌层。
- **`orbit` 蔚蓝晨昏**：NASA EOSDIS [GIBS](https://www.earthdata.nasa.gov/data/tools/gibs) WMS。下表三张为同范围、同尺寸、同日期参数的全球等经纬度图，重投影并模拟大气、转动与晨昏线。替换时保持三图严格配准，分别提供地表、云层和夜灯。
- **`corona` 日冕之火**：Courtesy of NASA/SDO and the AIA, EVE, and HMI science teams. [SDO Data Rights and Rules for Data Use](https://sdo.gsfc.nasa.gov/data/rules.php)；[AIA 304 Å，2026-12-17 16:39:06 UT](https://sdo.gsfc.nasa.gov/assets/img/browse/2026/12/17/20261217_163906_2048_0304.jpg) → `today.jpg`，不是随时间变化的 latest 链接。将日面强度重映为热色、磁力线环与日冕光晕。替换图需 2048×2048 RGB，圆心约 (1024,1024)，半径约 828 像素。
- **`nebula` 双星引潮**：NASA/JPL-Caltech/Univ. of Ariz., Spitzer Space Telescope, [PIA09178 — Comets Kick up Dust in Helix Nebula](https://images-assets.nasa.gov/image/PIA09178/PIA09178~orig.jpg) → `helix.jpg`。分离波段、重着色、变形、旋转、脉冲与双星合成；可换为居中的自制星云纹理（采样为 1392×1158）。

`orbit` 三个 GIBS 请求：

| 本地文件名 | 图层及署名 |
|---|---|
| [`all_BlueMarble_ShadedRelief_Bathymetry.jpg`](https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi?SERVICE=WMS&REQUEST=GetMap&VERSION=1.3.0&LAYERS=BlueMarble_ShadedRelief_Bathymetry&STYLES=&FORMAT=image/jpeg&CRS=EPSG:4326&BBOX=-90,-180,90,180&WIDTH=3600&HEIGHT=1800&TIME=2024-04-06) | Blue Marble — Shaded Relief and Bathymetry；NASA Earth Observatory / NASA Goddard Space Flight Center, Reto Stöckli |
| [`all_VIIRS_SNPP_CorrectedReflectance_TrueColor.jpg`](https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi?SERVICE=WMS&REQUEST=GetMap&VERSION=1.3.0&LAYERS=VIIRS_SNPP_CorrectedReflectance_TrueColor&STYLES=&FORMAT=image/jpeg&CRS=EPSG:4326&BBOX=-90,-180,90,180&WIDTH=3600&HEIGHT=1800&TIME=2024-04-06) | VIIRS / Suomi NPP Corrected Reflectance True Color，2024-04-06；NASA EOSDIS / NASA-NOAA Suomi NPP |
| [`all_VIIRS_CityLights_2012.jpg`](https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi?SERVICE=WMS&REQUEST=GetMap&VERSION=1.3.0&LAYERS=VIIRS_CityLights_2012&STYLES=&FORMAT=image/jpeg&CRS=EPSG:4326&BBOX=-90,-180,90,180&WIDTH=3600&HEIGHT=1800&TIME=2024-04-06) | VIIRS City Lights 2012；NASA Earth Observatory / NOAA National Geophysical Data Center, Suomi NPP VIIRS |

**`keep` 月影城堡** 使用 [art_cinema.py](../tools/art_cinema.py)，两张图放在 `.art/cinema/`。分离建筑与月面，日转夜，加入窗灯、山林、雾和飞行动画。可分别换为自摄城堡立面和自绘月面，并重调裁切与遮罩。

- `castle.jpg`（2786×3720）· Angela Huster, [Neuschwanstein 130713](https://commons.wikimedia.org/wiki/File:Neuschwanstein_130713.JPG) · CC0 1.0 · [JPEG](https://upload.wikimedia.org/wikipedia/commons/7/7c/Neuschwanstein_130713.JPG)。
- `moon.jpg`（730×730）· NASA’s Scientific Visualization Studio, [Moon Phase and Libration, 2024](https://science.nasa.gov/svs/moon-phase-and-libration-2024/), [frame 0600](https://svs.gsfc.nasa.gov/vis/a000000/a005100/a005187/frames/730x730_1x1_30p/moon.0600.jpg)。Visualization: Ernie Wright (USRA); producer: David Ladd (Advocates in Manpower Management, Inc.). NASA 媒体使用指南见上；城堡的 CC0 不覆盖月面。

### 自然摄影：`grove`、`aurora`

来源为 [Unsplash License](https://unsplash.com/license)，不是 MIT 或 CC0。先核对每张作品页和适用条件，勿把原图作为图片库重新分发。使用 [art_museum.py](../tools/art_museum.py)，四张图放在 `.art/museum/`：

| 场景 | 文件名与原尺寸 | 作者、原页面、制作所用版本 |
|---|---|---|
| `grove` 萤光林涧 · square | `green.jpg` 2048×1365 | [Sebastian Unrau](https://unsplash.com/photos/trees-on-forest-with-sun-rays-sp-p7uuT0tw) · [JPEG](https://images.unsplash.com/photo-1448375240586-882707db888b?w=2048&q=95&fit=max) |
| `grove` · tall | `rill.jpg` 1536×2048 | [Captain Blur Photography](https://unsplash.com/photos/sunlight-streams-through-a-mossy-forest-river-U3-V2p_lnqA) · [JPEG](https://images.unsplash.com/photo-1759927562607-bce7bcaa4f4a?w=1536&q=94&fit=max) |
| `aurora` 极光回湾 · square | `fjord.jpg` 1536×2304 | [Johny Goerend](https://unsplash.com/photos/aurora-borealis-over-reine-lofoten-x3WQMj5QkEE) · [JPEG](https://images.unsplash.com/photo-1593378026483-2a1fd46a35bd?w=1536&q=94&fit=max) |
| `aurora` · tall | `lagoon.jpg` 1536×1025 | [v2osk](https://unsplash.com/photos/green-aurora-borealis-over-glacial-lagoon-WNS__aBJjl4) · [JPEG](https://images.unsplash.com/photo-1517928260182-5688aead3066?w=1536&q=94&fit=max) |

森林组重调翡翠与金色、绘制蝴蝶与光雾、沿岸线做溪流形变；极光组分离星空和山脊，重绘极光帘与倒影。换成自己的摄影时要分别校准 `Grove` 的水域边界与 `Aurora` 的山脊遮罩，不能只改扩展名。

### 插画：`kitsune`、`sakura`、`fenrir`、`echo`、`whale`

原制作记录：项目构图与角色设定，Seedream 5.5 辅助生成静态底图，[art_anime.py](../tools/art_anime.py) 再做双屏取景、网格形变、姿态、发丝、灯光与粒子循环。**原底图没有公开下载链接，相关权利待核；只有动画程序，不承诺复现原画。** 不需要模型、联网账户或 API 密钥。请在 `.art/anime/` 放入自己有权使用的 7:3 横向 PNG（例如 2100×900），每套一张：

- `kitsune.png` 雪夜狐灯：雪夜神社与灯笼；`sakura.png` 春日来信：樱花与海边电车。
- `fenrir.png` 白狼觉醒：机库与机械白狼；`echo.png` 午夜声场：耳机与霓虹夜景；`whale.png` 云海漫游：云端飞鲸。

脚本使用宽 1600、高约 686 的设计坐标。在 `ART` 中改两屏的 `(中心 x, 中心 y, 取景宽度)`，再根据新画的主体位置修改 `Cut` 中的 `eyes`、`mesh()` 形变区和 `render()` 光效坐标。不匹配的闪光或眨眼效果可以去掉。

### 预览和再生成可选主题 / Optional commands

```powershell
# 先放好对应输入；下面每个命令都可只选一个 ID
& $py -B tools/art_space.py atlas orbit corona nebula --preview 0 48 96
& $py -B tools/art_cinema.py --proof keep
& $py -B tools/art_museum.py preview grove aurora
& $py -B tools/art_anime.py --draft kitsune sakura fenrir echo whale

# 正式输出到 .art/local/，不会覆盖内置主题
& $py -B tools/art_space.py atlas orbit corona nebula
& $py -B tools/art_cinema.py keep
& $py -B tools/art_museum.py render grove aurora
& $py -B tools/art_anime.py kitsune sakura fenrir echo whale
```

`.art/space/`、`.art/cinema/`、`.art/museum/` 的静帧预览保存在各自的输入目录；插画 `--draft` 只写 `.art/local/` 下的两屏 JPEG。所有替换图应先校正方向并另存为真正的 RGB JPEG 或 PNG，再沿用约定文件名。对摄影和绘画应保持原构图比例并按新画面调整 `source()` 后的裁切、`View` 取景和变形控制点；先检查两屏预览再编码，不要将个人试作误作公开版成片。
