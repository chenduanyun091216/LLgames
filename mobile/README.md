# iPhone 和 iPad 离线版

Capacitor 将主 Web 游戏资产复制进同一个 iOS 应用。安装版直接进入单人菜单，打开战役、无限模式和横版撤离时使用包内的游戏、字体和 WebAssembly 运行时。

在已装好项目 Python 依赖、Node.js 22 或更高版本和 Xcode 26 的 Mac 上，从仓库根目录执行以下命令。

```sh
python -m web.run_web --build-only
npm --prefix mobile ci
npm --prefix mobile run sync:ios

DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcodebuild \
  -project mobile/ios/App/App.xcodeproj -target App -configuration Release \
  -sdk iphoneos -arch arm64 \
  -clonedSourcePackagesDirPath "$PWD/build/ios/SourcePackages" \
  SYMROOT="$PWD/build/ios/target-build/Products" \
  OBJROOT="$PWD/build/ios/target-build/Intermediates" \
  CODE_SIGNING_ALLOWED=NO build
```

产物在 `build/ios/target-build/Products/Release-iphoneos/App.app`，是未签名的 iPhone/iPad 应用。装机前需要开发签名和设备描述文件。可用 Xcode 打开 `mobile/ios/App/App.xcodeproj`，在 `App` 的「Signing & Capabilities」中选择开发团队，然后选择已配对的 iPhone 或 iPad。首次安装后用飞行模式打开，检查单人入口、触控、声音和横竖屏切换。
