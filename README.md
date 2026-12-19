# WiFi Guard for Decky

Pause Wi-Fi background scans for selected apps on Linux handhelds. Version 0.2.0 adds Moonlight session detection, a running-app picker and custom executable names. The [v0.1.0 preview](https://github.com/AreChen/decky-wifi-guard/releases/tag/v0.1.0) supports XStreaming only.

## 使用

1. 在 Decky 开发者选项中选择从 ZIP 安装插件，使用构建好的 `decky-wifi-guard.zip`。插件需要 root 权限，安装前请审阅源码和下方系统要求。
2. 打开 **Decky → WiFi Guard**，按需勾选 XStreaming 和 Moonlight。开启「自动暂停 Wi-Fi 后台扫描」。首次安装默认关闭总开关，只预选 XStreaming。升级保留原开关状态。
3. 其他应用可以点「从运行中选择」，选择程序后点「添加应用」。也可以手动输入可执行文件名，区分大小写，无需路径。最多添加 32 个。不要选择一直运行的程序或多个应用共用的解释器，否则可能长时间暂停扫描。
4. 面板显示当前触发保护的应用。最后一个匹配的应用断开、退出或被移除后，插件会恢复原扫描策略。需要立即恢复时关闭总开关。卸载前也请先关闭。

| 选择方式 | 暂停时机 | 恢复条件 |
| --- | --- | --- |
| XStreaming | 检测到类似 WebRTC 的 UDP 连接 | 连接关闭 |
| Moonlight | 同一进程出现至少两个符合条件的 UDP 套接字 | 套接字数量低于阈值 |
| 自定义应用 | 匹配的可执行文件正在运行 | 所有同名进程退出，含后台进程 |

串流检测依据套接字推断，可能误判。自定义规则在菜单或后台也生效。仅建议遇到周期性 Wi-Fi 卡顿的用户开启。暂停扫描可能延迟漫游，系统或用户主动发起的扫描仍可能发生。

## Setup

Use Decky's **Install Plugin from ZIP File** with the built ZIP. Review the source and root permissions first. Open **Decky → WiFi Guard** and enable **Pause background Wi-Fi scans**. New installs default to off with only XStreaming selected. Upgrades preserve the existing switch.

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
