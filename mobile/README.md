# iOS 和 Android App

战役、无限模式和横版撤离的游戏、字体和 WebAssembly 都随安装包提供。打开 App 后可直接进入单人。联机时，由电脑在 PC 或主 Web 端建房，手机连接同一 Wi-Fi 后从首页粘贴房主的完整邀请链接。同一 App 会话里，主动离开或掉线后可输入四位房间码重新加入仍在进行的对局。

App 通过原生连接访问邀请链接里的局域网端口，手机无需安装主机的局域网证书。为手机生成邀请链接前请更新并重启房主电脑的 TTgames。

## 构建 Web 资源

在已装好项目 Python 依赖和 Node.js 22 或更高版本的机器上，从仓库根目录执行。

```sh
python -m web.run_web --build-only
npm --prefix mobile ci
```

## iPhone 和 iPad

在装有 Xcode 26 的 Mac 上同步资源并构建。

```sh
npm --prefix mobile run sync:ios

DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcodebuild \
  -project mobile/ios/App/App.xcodeproj -target App -configuration Release \
  -sdk iphoneos -arch arm64 \
  -clonedSourcePackagesDirPath "$PWD/build/ios/SourcePackages" \
  SYMROOT="$PWD/build/ios/lan-build/Products" \
  OBJROOT="$PWD/build/ios/lan-build/Intermediates" \
  CODE_SIGNING_ALLOWED=NO build
```

产物在 `build/ios/lan-build/Products/Release-iphoneos/App.app`，是未签名的 iPhone/iPad 应用。装机前用 Xcode 打开 `mobile/ios/App/App.xcodeproj`，在 App target 的「Signing & Capabilities」中选择开发团队，接上并选择已信任的 iPhone 或 iPad，然后运行 App 完成开发签名和安装。

## Android

使用 JDK 21 和 Android SDK 36。从仓库根目录同步资源，再进入 Android 工程构建调试 APK。

```sh
npm --prefix mobile run sync:android
cd mobile/android
./gradlew :app:assembleDebug
```

产物在 `mobile/android/app/build/outputs/apk/debug/app-debug.apk`。

装机后，先在断网时进入单人，再连到房主的 Wi-Fi 验证邀请链接入房、准备开局及断线重连。iOS 首次连接时需允许 App 访问局域网。
