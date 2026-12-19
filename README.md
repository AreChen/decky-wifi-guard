# WiFi Guard for Decky

在 Linux 掌机上为选定应用临时暂停 Wi-Fi 后台扫描，最后一个应用结束后自动恢复。

Pause Wi-Fi background scans during Moonlight or XStreaming sessions, or while selected apps run. The original scan policy returns when the last matching app stops.

**[下载 v0.2.0 安装包 · Download ZIP](https://github.com/AreChen/decky-wifi-guard/releases/download/v0.2.0/decky-wifi-guard.zip)** · [更新说明 / Release notes](https://github.com/AreChen/decky-wifi-guard/releases/tag/v0.2.0) · [SHA-256](https://github.com/AreChen/decky-wifi-guard/releases/download/v0.2.0/SHA256SUMS)

[中文](#使用) · [English](#setup) · [Build and test](#build-and-test)

## 使用

**从 0.1.0 升级**：原有开关状态会保留。新版增加了 Moonlight 和自定义应用，需要手动选择。只想保护 Moonlight 时，取消勾选 XStreaming 即可。

1. 下载上方的 `decky-wifi-guard.zip`，在 Decky 开发者选项中选择从 ZIP 安装插件。GitHub 的 Source code 压缩包不能直接安装。插件需要 root 权限，安装前请审阅源码和下方系统要求。
2. 打开 **Decky → WiFi Guard**，按需勾选 XStreaming 和 Moonlight。开启「自动暂停 Wi-Fi 后台扫描」。首次安装默认关闭总开关，只预选 XStreaming。升级保留原开关状态。
3. 其他应用可以点「从运行中选择」，选择程序后点「添加应用」。也可以手动输入可执行文件名，区分大小写，无需路径。最多添加 32 个。不要选择一直运行的程序或多个应用共用的解释器，否则可能长时间暂停扫描。
4. 面板显示当前触发保护的应用。最后一个匹配的应用断开、退出或被移除后，插件会恢复原扫描策略。需要立即恢复时关闭总开关。卸载前也请先关闭。

| 选择方式 | 暂停时机 | 恢复条件 |
| --- | --- | --- |
| XStreaming | 检测到类似 WebRTC 的 UDP 连接 | 连接关闭 |
| Moonlight | 同一进程出现至少两个符合条件的 UDP 套接字 | 套接字数量低于阈值 |
| 自定义应用 | 匹配的可执行文件正在运行 | 所有同名进程退出，含后台进程 |

串流检测依据套接字推断，可能误判。自定义规则在菜单或后台也生效。仅建议遇到周期性 Wi-Fi 卡顿的用户开启。暂停扫描可能延迟漫游，系统或用户主动发起的扫描仍可能发生。

### 兼容性与排查

- 需要 Decky Loader、systemd、NetworkManager、支持 D-Bus 的 wpa_supplicant 以及带 `dbus-python` 的系统 Python 3。目前支持单个主 Wi-Fi 设备和已有的 `simple` 扫描策略。使用 iwd、有线主连接或其他扫描策略时不会修改网络。
- 如果退出应用后仍显示保护中，检查面板列出的进程是否仍在后台运行，或关闭总开关。诊断日志可用 `journalctl -u decky-wifi-guard.service` 查看。
- 在运行 Bazzite 的 ROG Ally 上验证了多应用同时运行、移除应用和恢复扫描。Moonlight 使用模拟 UDP 连接验证了识别逻辑，尚未验证真实 Moonlight 串流、Steam Deck 硬件或原生 SteamOS。

## Setup

Download `decky-wifi-guard.zip` above and use **Install Plugin from ZIP File** in Decky's developer settings. Review the source and root permissions first. Open **Decky → WiFi Guard** and enable **Pause background Wi-Fi scans**.

**Upgrading from 0.1.0?** Your existing switch setting is preserved. Moonlight and custom apps are opt-in. For Moonlight alone, select Moonlight and deselect XStreaming. New installs default to off with only XStreaming selected.

- **During streaming** lets you select XStreaming and Moonlight independently. XStreaming needs a WebRTC-like UDP bind. Moonlight looks for at least two distinct UDP sockets on one `moonlight` or `moonlight-qt` process, based on its separate [audio](https://github.com/moonlight-stream/moonlight-common-c/blob/master/src/AudioStream.c) and [video](https://github.com/moonlight-stream/moonlight-common-c/blob/master/src/VideoStream.c) streams. Common discovery ports and loopback addresses are ignored. This is a heuristic. Other traffic, open sockets after a stall or changes to the clients may cause false detections.
- **Custom · While running** supports up to 32 executable names. Choose a running process or enter its exact case-sensitive basename, then select **Add app**. This applies even in menus or in the background. Shared executables, launchers and interpreters may match multiple apps. The picker lists only the Steam user's executable names.
- Changes apply live. The helper samples every two seconds and waits for two consecutive matches before pausing. It restores the original policy after the last matching app disconnects, exits or is removed. Switch off to restore manually or before uninstalling.

### Requirements and limitations

- Decky Loader with a root backend, systemd, NetworkManager, wpa_supplicant with D-Bus, and system Python 3 with `dbus-python`. The original XStreaming flow was tested on a Bazzite ROG Ally with an Xbox. Version 0.2.0 was tested on that Ally with real processes and synthetic UDP socket lifecycles. Live Moonlight streaming, Steam Deck hardware and stock SteamOS remain untested.
- The plugin supports one primary Wi-Fi device and an existing per-network `simple:short:threshold:long` policy. Wired primary connections, iwd, missing policies and unfamiliar formats are left alone. No DNS, BSSID, power, firewall or saved network profiles are changed.
- Scanning may be useful while moving between access points. Explicit Wi-Fi scans may still occur. This feature cannot prevent unrelated frame drops.
- The root backend starts a restricted transient systemd unit. It checks process and socket metadata in `/proc` and changes only the active network object's `bgscan` property. It does not capture packets or inspect command lines. Only the chosen names and switches are persisted. Recovery data under `/run/decky-wifi-guard` consists of the prior policy, D-Bus owner and network object path. An external policy change or replacement supplicant takes precedence. On a network change protection stays off until the next session.
- Disconnecting, turning the switch off or unloading the plugin restores the previous policy. The worker checks that its parent still exists. systemd also runs recovery on unexpected worker exit. If D-Bus is unavailable, recovery may need to wait for the next start. Check `journalctl -u decky-wifi-guard.service` for diagnostics.

## Build and test

From this checkout with Node.js 22, npm and Python 3 installed, run

```sh
npm ci --ignore-scripts --legacy-peer-deps
npm run build
python3 -m unittest
python3 package_plugin.py
```

Install the generated `decky-wifi-guard.zip` rather than the GitHub source archive. The package includes only the manifest, package metadata, compiled UI and the two Python modules.
