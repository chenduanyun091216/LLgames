# 横版撤离 PNG 素材清单

## 2026-12-26 2K 画质复查

本轮以 2560 × 1440 游戏画面、960 × 540 逻辑场景为验收基准，计算出约 2.67 倍的像素投影比例。主线背景额外留出 14% 视差范围，因此 2K 主线背景需覆盖约 2918 × 1440 像素。独立小物件按其实际世界尺寸检查，天气粒子、细线条、九宫格 UI 及小提示图标采用低像素源也可能符合投影需求。共享武器、角色、敌人、Boss 图集不计入下表的模式专用数量。

| 分类 | 清点数量 | 本轮处理 |
| --- | ---: | --- |
| 主线背景 | 12 | 全部重绘并导出为 3072 × 1728 PNG |
| 撤离中段背景 | 12 | 全部重绘并导出为 2560 × 1440 PNG |
| 旧潜航背景 | 1 | 重绘并导出为 3072 × 1728 PNG |
| 地面图集与深层贴图 | 24 | 6 种材质全部重绘，按原碰撞几何以 2 倍尺寸重新烘焙 |
| 模式根目录 | 56 | 重绘主要大图地标、救生舱、ROV，以及地表材质 |
| scenery 前景与机关 | 84 | 重绘菌林平台、云端平台，缺图备用画面优先读取新港口图 |
| rescue 中段道具 | 6 | 新增孢囊净化装置、能量风环 |
| supply 补给与效果 | 22 | 全新飞梭、尾焰、5 种拾取核心、5 种增益特效、4 种特殊投射物、6 种通用掉落 |
| effects 战斗贴图 | 18 | 复查用于战斗的小尺寸效果，继续使用已有贴图 |
| climb 攀爬帧 | 20 | 184 × 260，角色的 2K 投影高度小于源图高度 |
| harbor 港口交互物件 | 13 | 按场景投影检查，保留已有港口专用道具 |
| ui 图标 | 33 | 以实际显示尺寸为验收标准 |
| skin 界面图集 | 28 | 保留九宫格、按钮和进度图集 |
| **合计** | **329** | **304 张模式专用 PNG + 25 张背景 PNG** |

### 已重绘的大型或额外低清素材

| 素材 | 原尺寸 | 新尺寸 |
| --- | ---: | ---: |
| `route_mushroom.png` | 520 × 400 | 846 × 516 |
| `route_windmill.png` | 269 × 560 | 850 × 585 |
| `route_wreck.png` | 560 × 333 | 746 × 402 |
| `route_locomotive.png` | 560 × 453 | 741 × 349 |
| `route_glacier.png` | 560 × 423 | 759 × 378 |
| `route_lighthouse.png` | 514 × 610 | 526 × 599 |
| `crane.png` | 519 × 443 | 737 × 678 |
| `lift.png` | 426 × 528 | 410 × 696 |
| `tunnel.png` | 656 × 368 | 797 × 580 |
| `escort_rov.png` | 168 × 91 | 643 × 358 |
| `escape_capsule.png` | 256 × 221 | 595 × 474 |
| `scenery/fungal_cap.png` | 820 × 250 | 861 × 186 |
| `scenery/sky_deck.png` | 838 × 254 | 865 × 211 |
| `sortie_water.png` | 1040 × 405 | 3072 × 1196 |
| `tide_floor.png` | 1024 × 353 | 2560 × 882 |
| `rescue/spore_canister.png` | 新增 | 415 × 591 |
| `rescue/wind_ring.png` | 新增 | 585 × 568 |

关卡地面图片从 1920 像素宽的索引图集升级到 3840 像素宽，深层地面由 480 × 240 升级到 960 × 480。新增缺失的冰面材质，修复以前的冰关烘焙入口。菌林地面和平台统一为菌岩材质，云端地面和平台统一为风蚀砂岩及悬浮岛材质。大型装饰物按素材宽高比适配逻辑显示边界。

### 空中补给

| 增益 | 飞梭/核心识别 | 持续效果与武器表现 |
| --- | --- | --- |
| 星穹双翼 NOVA | 蓝紫双翼核心 | 两架绕角色移动的轨道无人机，蓝紫等离子飞弹 |
| 棱镜折光 PRISM | 绿色晶体核心 | 旋转棱镜光环，翡翠色贯穿光束 |
| 量子超频 OVERDRIVE | 金紫闪电核心 | 金紫电弧环，额外高能弧光弹 |
| 星盾力场 AEGIS | 绿色盾牌核心 | 半透明能量盾和剩余次数的环绕核心 |
| 轨道陨星 METEOR | 红橙熔岩核心 | 上空轨道信标，火焰陨石尾迹 |

飞梭本体、尾迹、核心与增益光效均从 `assets/images/modes/run_gun/supply/` 加载透明 PNG。H/R/F/L 重武器、电池式强化核心、医疗包和金币使用独立实体图形及可读标签。新增特殊投射物的联机显示字段，兼容缺少该字段的旧快照。

### 交付与验证

- 场景由内置 ImageGen 参考原有配色、构图、环境主题重新绘制。当前工具实际返回的背景图是 1672 × 941，交付时使用 Lanczos 采样和轻度锐化输出上述 2K/3K 规格。画面是新绘制内容，源图原生分辨率仍受工具限制。
- Web 标准品质输出约 1672 像素宽的背景及 1 倍地面图集，高清品质分发完整 PNG 和 2 倍地面图集。PC 源文件保留完整尺寸。生成后背景源 PNG 共约 153 MiB，地面约 56 MiB，高清包体会增大。
- 使用 Pygame 的 2560 × 1440 离屏渲染入口实际检查了全部 12 个主线、12 个中段场景及五种增益图像。地面碰撞边缘、默认/高清资源导出、特殊投射物的联机序列化与旧快照兼容通过定向检查。
- 27 项相关自动化测试中 26 项通过。旧的全程禁止运行时几何绘制检查会在现有角色 IK 手臂的 `draw_limb_segment` 中触发 `pygame.draw.line`。这是本轮开始前工作树中的角色渲染行为；仍有必要对人物关节、武器共享图集和真实设备性能进行单独验收。
- 120 帧第 11 关 2K 离屏滚动渲染采样（五种飞梭、五种掉落及超频光环同时出现），预加载后渲染中位耗时 7.54 ms，P95 为 8.35 ms。该数值只反映本机 Pygame 离屏绘制。
- 全部 329 张模式专用 PNG 文件均通过文件完整性检查，22 张补给图均包含有效透明 Alpha。
- 真实 PC 显示器、浏览器整包启动、真实手机帧率、所有中段实际完成流程及在线双机房间尚未验收。

### 生成提示与素材位置

使用内置 ImageGen 的背景重绘与透明 PNG 模式。各组提示围绕以下规格生成，背景逐张独立绘制，其余按图集中的独立对象裁切并保留真实 Alpha 通道。

- 背景：Redraw the referenced original side-scrolling game environment at maximum native 16:9 resolution, preserving theme, architectural silhouettes, lighting, palette, composition and gameplay readability; crisp professional environmental detail, no characters, UI or text. 中段额外明确固定平台位置、地面高度、可交互目标所在空间。第 11 关为青色生物荧光菌岩与铜管培养设施，第 12 关为风车、悬浮岩岛、吊桥和金色天空。
- 补给飞梭与增益图集：right-facing sleek armored unmanned flying supply shuttle, five visually distinct colored energy cartridges, orbital drone, faceted prism ring, crackling lightning aura, shield rim, meteor targeting beacon and plasma exhaust; transparent background.
- 掉落图集：gold rapid-fire capacitor, explosive warhead crate, amber flame cartridge, cyan piercing lens, mint medical kit, gold coins; consistent painted metallic material and clear small-scale silhouettes.
- 特殊投射物：blue-violet plasma missile, emerald prismatic beam, golden-violet electrical bolt, fiery red-orange meteor, all rightward-facing with tapered energy trails, transparent background.
- 材质图集：weathered riveted steel, rugged ocean cavern rock, ancient masonry, fractured glacial ice, fungal rock with teal veins, sandy floating-island sandstone; separately redrawn rolling deep teal ocean surface and turquoise temple slab with golden carved border.
- 地标与撤离图集：teal giant mushroom cluster, rustic stone windmill workshop, fungal platform, floating island platform, wrecked cargo ship, steam locomotive, glacial outcrop, stone lighthouse, industrial crane and cargo lift, underwater tunnel entrance, wind ring, spore purification canister, rescue capsule and underwater ROV. All isolated, no text, hand-painted semi-realistic game assets, genuine transparent background.

目标目录为 [背景](../assets/images/backgrounds)、[模式素材](../assets/images/modes/run_gun)、[补给图集](../assets/images/modes/run_gun/supply)、[撤离部件](../assets/images/modes/run_gun/rescue) 和 [地面图集](../assets/images/modes/run_gun/ground)。

---

## 前次十幕素材替换的历史记录

下面保存早期十幕版本的清点与验收记录，其数量、图形调用情况和资源版本以当时工作树为准。


## 绘制入口

PC 单机、主 Web 和联机客户端共用横版撤离绘制模块。以下数量按改动前源码中直接调用 `Draw` 或 `pygame.draw` 的位置计算，每处只计一次。改动后再次扫描，十一项均为零。

| 绘制文件 | 原调用处数 | 已换成 PNG 的画面元素 |
| --- | ---: | --- |
| `terrain_art.py` | 38 | 十幕地面、坡面、深层前景、岩架、冰台、石拱、栈桥、阶梯、列车、舱壁、移动平台、承重索、导轨、雨雪、气泡、余烬 |
| `art.py` | 33 | 囚笼栏杆、锁扣、获救标记、角色脚下阴影、武器拾取光带、关卡屏障、任务指示、护送标记、油桶备用画法、继电器与敌人血条、信标、救援进度、标签引线、瞄准器 |
| `rail_cart.py` | 3 | 轨道车车身和车轮、车轮火花 |
| `rescue_art.py` | 2 | 十个新中段共用的目标箭头、升降井坠物落点提示 |
| `vehicle_sortie_art.py` | 39 | 旧救援艇、吊装、列车段的状态灯、瞄准点、起重管线、钢架、吊钩、桥座、定位区、道岔、牵引索 |
| `breach_sortie_art.py` | 52 | 旧潜航与船坞段的水面、水下覆盖层、洞壁、气泡、舱门、压力板、绞盘、锁扣、拖救索、吊艇架和爆破残片 |
| `summit_art.py` | 39 | 旧冰峡与灯塔段的雪橇、洞穴地坪、冰裂纹、雪道、雪尘、探照光束、浮标、回波、航点和航线 |
| `finale_sortie_art.py` | 13 | 旧泵站、神殿、升降井段的阀体、潮流、石门、升降索和井道导轨 |
| `hud.py` | 8 | 任务面板、生命格、进度槽、分段刻度、摇杆底座与握把 |
| `touch_icons.py` | 3 | 触控冷却环、拖动射击方向指示、按键的常态和按下态 |
| `menu.py` | 5 | 关卡预览、选中框、幕号角标、详情与操作说明分隔线 |
| **合计** | **235** | **模式源码中直接画几何图形的调用已全部移除。** |

公共组件另行检查。暂停统计表的本地玩家底色、头像框、伤害条、分隔线，以及按键帽、暂停设置区、长按退出环和 Web 全屏按钮都使用 PNG。敌人、Boss、枪械、弹体、命中特效和技能读取各自的素材或动画帧。游戏按位置、朝向、状态、冷却时间和窗口大小贴图。文字继续用字体显示，碰撞继续按地形数据计算。

## 十幕主线和中段

| 幕 | 主线背景 | 中段背景 | 可操作目标 |
| --- | --- | --- | --- |
| 1 | [港口货轮](../assets/images/backgrounds/evacuation-harbor.png) | [打通船闸](../assets/images/backgrounds/evacuation-harbor-rescue.png) | 击碎闸锁后驶出 |
| 2 | [钻井平台](../assets/images/backgrounds/evacuation-rig.png) | [吊装桥梁](../assets/images/backgrounds/evacuation-rig-rescue.png) | 对准桥座放梁 |
| 3 | [海底隧道](../assets/images/backgrounds/evacuation-tunnel.png) | [回收救生舱](../assets/images/backgrounds/evacuation-tunnel-rescue.png) | 接近闪灯救生舱后挂缆 |
| 4 | [潮蚀船坞](../assets/images/backgrounds/evacuation-drydock.png) | [放下救生艇](../assets/images/backgrounds/evacuation-drydock-rescue.png) | 操作绞盘放艇 |
| 5 | [极光冰峡](../assets/images/backgrounds/evacuation-ice.png) | [接回侦察员](../assets/images/backgrounds/evacuation-ice-rescue.png) | 驾驶雪橇接人 |
| 6 | [熔炉列车](../assets/images/backgrounds/evacuation-train.png) | [接驳补给车](../assets/images/backgrounds/evacuation-train-rescue.png) | 对准补给车接驳 |
| 7 | [风暴灯塔](../assets/images/backgrounds/evacuation-beacon.png) | [引船入港](../assets/images/backgrounds/evacuation-beacon-rescue.png) | 引导船只接近港口 |
| 8 | [地热裂谷](../assets/images/backgrounds/evacuation-geothermal.png) | [启动冷却泵](../assets/images/backgrounds/evacuation-geothermal-rescue.png) | 操作冷却阀 |
| 9 | [珊瑚神殿](../assets/images/backgrounds/evacuation-temple.png) | [打开潮汐石门](../assets/images/backgrounds/evacuation-temple-rescue.png) | 按顺序点亮两枚潮印 |
| 10 | [深渊升降站](../assets/images/backgrounds/evacuation-ascent.png) | [升至撤离层](../assets/images/backgrounds/evacuation-ascent-rescue.png) | 乘升降台避开或击碎落石 |

## 文件位置

| 目录 | PNG 数 | 用途 |
| --- | ---: | --- |
| [模式根目录](../assets/images/modes/run_gun) | 50 | 角色姿态、载具、地表材质、沿途道具 |
| [climb](../assets/images/modes/run_gun/climb) | 20 | 攀爬动作帧 |
| [scenery](../assets/images/modes/run_gun/scenery) | 80 | 建筑、铁路、通道、机关、天气、目标状态及备用港景 |
| [ground](../assets/images/modes/run_gun/ground) | 20 | 每幕一张按碰撞轮廓切好的地面图集和一张可延伸地层贴图 |
| [rescue](../assets/images/modes/run_gun/rescue) | 4 | 桥墩、钢梁、船闸及潮印 |
| [harbor](../assets/images/modes/run_gun/harbor) | 13 | 船具、浮标、港区载具、尾流 |
| [effects](../assets/images/modes/run_gun/effects) | 18 | 弹道、爆炸、碎片、蒸汽、护盾及技能 |
| [ui](../assets/images/modes/run_gun/ui) | 32 | 交互提示和技能图标 |
| [skin](../assets/images/modes/run_gun/skin) | 28 | 按键、摇杆、面板、冷却与长按图集、生命格、瞄准器、Web 全屏与画质按钮和联机弹窗 |
| [背景目录](../assets/images/backgrounds) | 21 | 十张主线、十张中段，以及旧潜航段的 `sortie-flooded.png` |
| **合计** | **286** | **模式专用文件。多个玩法共用的角色、Boss、武器图集另存于项目的公共素材目录。** |

地面的像素边缘跟随可行走高度。变更关卡地形后，可在仓库根目录运行 `python -m pc.bake_run_gun_ground` 重新导出。游戏直接读取随包分发的 PNG。Web 标准和高清档共用原尺寸场景背景、地形与控件图集。本机 4K 包中十张主背景为 3840 × 2160 PNG，沿用已有 4K 图像内容。

## 验证记录

- 静态核对了 136 个能从贴图调用中直接解析的不同文件引用，均能找到文件。
- 桌面渲染器在横屏和模拟触屏竖屏下抽取 480 帧，包含十幕不同路段、新中段、旧房间快照、选关、暂停、统计和结算。记录的 Pygame 几何绘图调用、缺图返回及绘制异常均为零。地面回归测试比对斜坡、拐点和图块接缝处的像素与碰撞高度。
- macOS 的 Pygame/Cocoa 从游戏菜单进入十个中段练习，逐个完成并取得补给。4K 资源选择检查覆盖十幕，另以 4K 档渲染了第 1、5、6、10 幕的主线和中段。
- Chrome 实际运行 Web 包，桌面鼠标边走边改射角并完成船闸。390 × 844 模拟触屏验证双指移动射击和吊桥接驳。浏览器内另行渲染十幕主线、新中段和旧进度共 30 个场景，几何绘图调用为零。
- 主 Web 离线包和独立联机预览包均已解包验证。两包包含清单所列的专用 PNG，地面图集、界面图集和二十张主线及中段背景与源 PNG 逐字节一致。

## 后续复查

| 补查入口 | 原有画法 | 当前加载的素材 |
| --- | --- | --- |
| 分裂电团尾迹 | 公共战斗函数逐帧画三层电弧线 | [电弧 PNG](../assets/images/effects/skills/ice-link.png)，随弹道方向旋转并在引爆前提亮 |
| PC 和 Web 联机房间 | 公共房间页用几何图形画面板、按键、分隔线和解散进度 | 港口货轮背景、面板图块、按键帽和长按图集 |
| PC 加入房间和联机退出确认 | 叠加弹窗沿用了公共画法 | PNG 遮罩、面板、输入背景、按键和长按图集 |
| Web 加入房间、退出提示及暂停画质 | 浏览器样式生成底板、输入框和选中样式 | `skin/web_*.png`，构建时嵌入网页样式 |
| 角色初始化和主线背景缺图 | 共享的俯视角色类会构造备用图，横版场景实际使用自己的姿态图 | 角色直接由横版渲染器按姿态贴图。缺失主线背景时加载 [备用港景 PNG](../assets/images/modes/run_gun/scenery/harbor_panorama.png) |
| Web 地面上方的白带 | 索引 PNG 的调色板少了一项，浏览器解码时将那部分当作不透明像素 | 十张地面图集已重新导出，透明索引写入了完整调色板。新增了源文件透明度和碰撞边界的像素检查 |

在前一轮 480 帧的基础上，加入 210 帧联机弹窗、Boss 动作、敌方投射物和角色技能。690 帧中记录到的几何绘图调用、缺图返回及异常均为零。另核对了实际解析到的 196 个不同图片路径，文件签名均为 PNG。

两个 Chromium 客户端在本地同房验证了加入、暂停、画质切换和恢复，触屏使用浏览器模拟。另在浏览器内逐幕渲染 30 个场景，并核对 80 处地面边缘的透明度。港口货轮实测画面中的白带已消失。

<details>
<summary>本次新增环境插画的生成提示与用图方式</summary>

两组环境部件使用内置 ImageGen 的透明背景模式生成，按对象切出透明 PNG。第一组用于栈桥、玄武岩台、冰台和石拱。第二组用于车厢、舱门、移动平台和中段接驳站。下面保留生成时的提示原文。

```text
Use case: stylized-concept. Production game asset: one transparent four-tile sprite sheet for a beautifully hand-painted 2D side-view maritime adventure platformer. EXACT regular 2 by 2 equal grid, each tile one separately isolated object, blank generous transparent gutters, no text, no frame or background, true alpha. Straight orthographic side elevation, no isometric perspective. Four different freestanding modular platform cross-sections, each roughly two-and-a-half times as wide as tall, with an absolutely horizontal flush walkable upper surface, vertical or craggy side silhouette and actual rich middle-scale painted material detail readable at small sizes. TOP LEFT: weathered riveted shipyard steel catwalk bridge, brass rim on its flat top, solid steel brackets and crossed rusted girders below. TOP RIGHT: dark natural coastal basalt shelf with fractured projecting crags, striated basalt pillars, subtle algae and teal weathering, flat exposed top. BOTTOM LEFT: beautiful blue glacier shelf, level white packed snowy top edge, translucent cracked blue ice with hanging icicles and cyan reflected light. BOTTOM RIGHT: ancient seaworn masonry aqueduct platform, one full stone arch with an open transparent negative-space arch underneath, lit golden rim and blue-grey mortared blocks. Restrained desaturated North Sea colors with warm edge light in the steel and stone. Painted adventure video game environment production art, substantial silhouettes, beautiful painterly material. Equal visual weight of all four objects, no environment, no characters, no other objects.
```

```text
Use case: stylized-concept. A high resolution game production sprite sheet of four detailed objects on genuine transparent background, evenly arranged in a 2 x 2 grid of exactly four distinct isolated cutouts, no background, captions, labels, letters, characters, border or shadow plane. Orthographic dead-on side elevation for a side scrolling painted maritime rescue adventure game. All four objects fully visible and separated with wide gutters. Top left long side view of ONE well-used rust red industrial freight railcar on two steel wheel bogies, its level rooftop walkable, corrugated freight door with rivets, navy underframe and rust patina, aspect ratio about 3.3 to 1. Top right weatherbeaten CLOSED marine bulkhead door in a solid industrial rectangular wall frame, centered circular bronze dog wheel, narrow dark teal and brass trims, tall portrait proportions, top edge flat. Bottom left a real suspended shipyard maintenance platform with flat warm yellow hazard rim on top, horizontal cross braces, dark steel undercarriage, two small iron guide wheels below and cable lugs at either end; wide and squat, no cables protruding above the deck. Bottom right a harbor rescue boarding terminal booth, rusted teal metal, amber safety lamp on the top, a winch and small lime green illuminated screen inset in the front, a slightly raised landing plinth and a simple amber hazard band; upright frontal silhouette. Consistent painterly illustration, muted natural blue/rust maritime color scheme, shaded metal, warm edge lighting, craft detail, crisp approachable silhouettes readable at 64-pixel sizes, nothing cartoony or vector. Each item centered in its own quadrant, no overlaps.
```
</details>
