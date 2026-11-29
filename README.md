# 海洋生物入侵 · TTgames

PC 和主 Web 共用单人战斗与 2–4 人局域网房间。PC 使用原生窗口与键鼠，主 Web 支持横竖屏触控与离线单人。另有独立的双人战役预览。

## 安装与启动

在项目根目录用 Python 3.12 创建虚拟环境，再安装根目录的依赖。

```sh
# macOS / Linux
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

```powershell
# Windows PowerShell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

| 用途 | 从项目根目录运行 |
| --- | --- |
| 原生 PC | `python run_pc.py` |
| 本机主 Web | `python run_web.py --http --host 127.0.0.1`，打开 `http://localhost:8001/` |
| 仅构建主 Web | `python run_web.py --build-only`，输出为 `build/web-offline/` |
| iPhone / iPad | [构建离线单人版](mobile/README.md) |
| 独立战役预览 | 先运行 `python -m online.tools.build_web`，再运行 `python -m online.server --http --host 127.0.0.1`。打开 `http://127.0.0.1:8765/` |

首次 Web 构建需要联网取得固定版本的浏览器运行时和中文字体。构建完成后，游戏资源由本机服务提供。主 Web 启动时核对构建输入，`--force` 可强制重建。

## 玩法与人数

| 玩法 | 人数 | 游玩方式 |
| --- | --- | --- |
| 战役 | 1–4 | 十二关，单人自行选难度和关卡，联机由房主选择。 |
| 无限模式 | 1–4 | 装备开局已解锁，难度随累计章节上升，首领每十二章循环。 |
| 横版撤离 | 1–4 | 在三幕横版地图闯关，联机共用遭遇进度和首领血量。 |

点击首页「单机游戏」或按 `1` 直接进入战役选关。选关页可以切换难度，也可以从「无限模式」直接出发。首页按 `4` 或点「横版撤离」可单人出发、创建房间或加入房间。也可以在首页建房后由房主切换至横版撤离。

战役第 6、12 关开场即打 Boss，其余关卡先进行 40 秒小怪战。第 9 关机械蜥蜴所在的工厂有链接、分裂和合体小怪。第 10 关远古巨鲸所在的神庙有裂隙眼、追踪远古虫和可打断的吸附。第 11 关远古盾鱼·断颚所在的海沟有三组小怪和交替发射的火冰炮台。第 12 关直面八岐大蛇，终战可击碎头部气泡阻止大蛇恢复。

无限模式按累计章节提高小怪生命、移速和出场频率，并增加首领生命、缩短攻击间隔。第 13 章起循环首领阵容，有增援的首领在回轮后会追加瞄准弹幕。第二轮的龙虾和巨蟹各会追加一枚短时追踪弹，第 25 章起其他有增援的首领也会使用这招。金币来自战场掉落，玩家伤害随装备强化和战斗增益变化。

战役和无限模式的单人及联机玩家都可以在商店购买、切换及强化角色和武器。冰人、水人、火人、辐射工程师可强化至 Lv.3，每级花费等同于角色购买价。强化后每次成功施放技能有 25% 概率触发结界。

| 结界 | 效果 |
| --- | --- |
| 冰冻结界 | 冻结敌人和 Boss，并提高冻住期间受到的伤害。 |
| 迅猛结界 | 提高队友射速与移速。 |
| 火甲结界 | 为每名存活玩家提供可抵挡数次伤害的火盾。 |
| 强化结界 | 提高武器与技能伤害，到期时清除当前敌方弹幕。 |

战役和无限模式联机共享金币、购买和强化等级，战役另有 5 次共享复活生命。每位玩家的血量和操作各自独立。渔夫与手枪可多人同时装备，其余角色与武器同一时间由一人装备。互换角色时，可在商店点「切换渔夫」腾出原角色。互换武器时，可先切回手枪腾出原武器。漏怪会伤害所有仍存活的玩家。复活资源用尽后，战役可消耗共享金币复活，无限模式按继续提示操作。战役数值、装备成长和结界持续时间以共享配置与战斗实现为准。 [共享配置](game_core/config.py) · [战斗核心](game_core/game.py) · [结界](game_core/character_fields.py)

## 操作、画质与存档

- PC 单人默认 `WASD` 移动、`J` 射击、`K/L` 技能、`Q/E` 换武器、`B` 打开商店、`H` 暂停、`T` 切换自动射击。首页按 `K` 自定义按键，`F11` 切换全屏与窗口。战役选关支持方向键或 `WASD`，回车出击。也可以用鼠标操作菜单。
- 横版撤离沿用战役的 `WASD` 移动、`J` 射击、`K/L` 技能、`Q/E` 换武器、`1–4` 换角色、`H` 暂停和 `T` 自动射击。空格跳跃，`F` 操作机关或救援，`Ctrl` 定点瞄准。辐射工程师按 `R` 发动飞镖，默认用 `Shift+空格` 发动激光。首页的自定义键位也用于横版撤离。触屏可拖动射击键瞄准。
- 主 Web 在手机上使用左侧摇杆和右侧射击、技能、商店按钮。桌面浏览器可用键盘。首次加载遇到启动提示时点击一次以进入游戏并启用音频。
- PC 暂停菜单可选 2K 或 4K，首次启动默认 2K。4K 按窗口像素绘制，16∶9 下最高为 3840×2160。退出游戏后可整目录替换 `assets/images_lg/`，重开并选择 4K。目录结构、文件名和大小写须与 `assets/images/` 一致，旧包缺图时会从标准包取图。
- 主 Web 暂停菜单可选标准、默认、高清，三档会显示当前视口的渲染分辨率。它们都由标准包的 PNG 派生，选择存于当前浏览器。角色画面缩放可在暂停菜单调整，碰撞区域保持原尺寸。
- PC 和主 Web 的首页按窗口或浏览器提供的设备像素绘制，横屏最高 3840×2160，竖屏最高 2160×3840。选关、房间和战斗使用各自的画质档。首页背景位于 `assets/home/`，标题和按钮文字由界面单独绘制。

## 联机、手机证书与离线

### 主 Web 和 PC 共用房间

同一局域网内，一位玩家在 PC 或主 Web 首页建房并分享四位房间码或完整邀请链接。队友通过首页加入，或直接打开邀请链接。房间有 2–4 人、所有玩家（含房主）都已准备且屏幕方向一致时，由房主开始。任一玩家断线、转到后台、旋转到不匹配方向，或打开商店，都可能暂停对局。重连时在原浏览器标签页或原 PC 会话返回，可保留席位。开店者关闭商店后全队继续。

权威模拟以 60 Hz 推进，约 30 Hz 发送最新快照。主 Web 用本地输入预测玩家位置，用快照插值绘制队友、其他物体与滚动背景，生命、碰撞与奖励由房间服务判定。

### 手机 HTTPS

先用 `python run_web.py --build-only` 构建主 Web。PC 首页建房会使用已有网页包与 HTTPS 房间服务。已有可信 PEM 证书时，也可直接启动服务。

```sh
python run_web.py --cert /path/to/cert.pem --key /path/to/key.pem --setup-ca /path/to/rootCA.pem
```

若需要新建局域网证书，可用 mkcert。将命令中的 `192.168.1.23` 换成房主电脑当下的 Wi‑Fi IP。

```sh
# macOS
brew install mkcert
mkdir -p .web-build/tls
CAROOT="$PWD/.web-build/tls" mkcert -install
CAROOT="$PWD/.web-build/tls" mkcert -cert-file .web-build/tls/cert.pem -key-file .web-build/tls/key.pem localhost 127.0.0.1 192.168.1.23
python run_web.py
```

```powershell
# Windows PowerShell
winget install --id FiloSottile.mkcert -e
# 重新打开 PowerShell 后，回到项目根目录并激活虚拟环境。
New-Item -ItemType Directory -Force -Path .web-build\tls | Out-Null
$env:CAROOT = (Resolve-Path .web-build\tls).Path
mkcert -install
mkcert -cert-file .web-build\tls\cert.pem -key-file .web-build\tls\key.pem localhost 127.0.0.1 192.168.1.23
python run_web.py
```

Windows 可用 `ipconfig` 查看 IPv4。若终端找不到 mkcert，使用 WinGet 安装位置中的 `mkcert.exe`，或从官方发布页下载。IP 变化后，用同一 CA 为新 IP 签发证书。 [mkcert 发布页](https://github.com/FiloSottile/mkcert/releases)

手机连上同一 Wi‑Fi 后，打开终端显示的安装入口，默认 `http://电脑IP:8000/`。iPhone 在 Safari 下载公共证书，在「设置 → 通用 → VPN 与设备管理」安装描述文件，再在「通用 → 关于本机 → 证书信任设置」开启完全信任。Android 从系统设置安装下载的 CA 证书。随后打开 `https://电脑IP:8001/`。私钥保存在主机证书目录中，供手机安装的是公共根证书。

### 主 Web 离线与更新

使用 HTTPS 或本机 `localhost`，等页面出现「离线资源已保存」后，可以断开网络，在同一浏览器重新打开原地址游玩单人。恢复联网后打开原地址下载新版，关闭该来源所有游戏页面，再重开并核对首页右上角的北京时间构建号。普通局域网 HTTP 用于开发调试。性能面板网址 `?perf=1` 会跳过离线预下载。

自托管使用 `build/web-offline/`，保留 `Cross-Origin-Opener-Policy: same-origin` 和 `Cross-Origin-Embedder-Policy: require-corp`，WASM 使用 `application/wasm`。入口页和 `sw.js` 应重新校验，带版本的资源可长期缓存。内置服务同时提供 gzip 和房间接口。静态托管可游玩单人，联机需要运行房间服务。

### 独立联机战役预览

用上面的独立命令启动，输出目录为 `online/build/web/`。双方打开独立页面、输入终端显示的四位房间码并准备，由 P1 选择难度后开始十二关战役。电脑可用方向键或 `WASD` 移动及空格射击，手机使用摇杆和技能按钮。该入口按在线方式运行，并使用单房间生命周期。若供局域网访问，使用 `--host 0.0.0.0` 并提供设备信任的 `--cert`、`--key`，证书放在静态目录外。网页运行时继续使用本机构建的资源。

## 开发验证

`game_core/` 是共享战斗、玩法与渲染核心。`pc/` 管原生窗口，`web/` 管网页构建与外壳，`online/` 管连接、房间、快照与独立预览。`assets/images/` 为标准图片源，`assets/images_lg/` 是同结构的 PC 4K 整包，`assets/opening/` 和 `assets/ending/` 为共用片头片尾。

```sh
python -m unittest discover
node --test web/tests/test_loading_progress.js web/tests/test_service_worker.js online/tools/test_bridge.cjs online/tools/test_shell.cjs
python -m online.tools.smoke_playthrough
python -m online.tools.smoke_campaign
```

构建对应版本后，可用当前环境的 Playwright 和 Chromium 运行实际网页。也可加 `--channel chrome` 使用本机 Chrome。

```sh
python -m online.tools.test_mobile_runtime --unified --orientation landscape --output online/.test-unified-landscape
python -m online.tools.test_mobile_runtime --unified --orientation portrait --output online/.test-unified-portrait
python -m online.tools.test_mobile_runtime --orientation landscape --output online/.test-preview-landscape
```

真机帧率对照须固定两台设备、同一 Wi‑Fi、画质、方向、关卡及操作路线。两位玩家分别从 `?perf=1` 记录实际提交 FPS、帧间隔 P95、最大间隔和超过 50 ms 的帧数，同时查看浏览器刷新与快照间隔。暂停、旋转和重连单独记录。 [重构实施方案](docs/项目重构整改方案.md) · [迁移与验收记录](docs/重构迁移与验收记录.md)
