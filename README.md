# WiFi Guard for Decky

Temporarily pause Wi-Fi roaming scans during XStreaming sessions on Linux handhelds. The plugin works independently of XStreamingDesktop and its Flatpak. No custom client, API key, access-point lock or reconnection is required.

**[Download v0.1.0 preview · 下载预览版 ZIP](https://github.com/AreChen/decky-wifi-guard/releases/download/v0.1.0/decky-wifi-guard.zip)** · [Release notes and SHA-256 · 更新说明与校验值](https://github.com/AreChen/decky-wifi-guard/releases/tag/v0.1.0)

## 使用

1. 下载上方 ZIP。插件需要 root 权限，请先审阅源码和适用条件。在 Decky 开发者选项中用「从 ZIP 安装插件」选择 `decky-wifi-guard.zip`。
2. 在快捷菜单打开 **Decky → WiFi Guard**，开启 **串流时暂停 Wi-Fi 扫描**。默认关闭。
3. 连接 Xbox，状态变为「串流中 · 已暂停后台扫描」。断开串流后会恢复原值，回到「等待 Xbox 串流」。关闭插件开关也可恢复。

只建议遇到周期性无线卡顿的用户开启。在多接入点之间移动时，暂停扫描可能延迟漫游。仅支持 NetworkManager 和 wpa_supplicant 的部分配置，无法阻止系统或用户主动发起的所有扫描。断网、码率、GPU 负载导致的卡顿仍可能发生。

## Install

Install the built `decky-wifi-guard.zip` using Decky's **Install Plugin from ZIP File** option. Open **Decky → WiFi Guard** and enable **Pause background scans**. The default is off. Leave it on for automatic operation, or turn it off to restore scanning immediately. Disconnect before uninstalling.

### Requirements and limitations

- Decky Loader with a root backend, systemd, NetworkManager, wpa_supplicant with D-Bus, and system Python 3 with `dbus-python`. Tested on one ROG Ally running Bazzite in Game Mode with an Xbox and XStreamingDesktop Flatpak. Steam Deck hardware and stock SteamOS have not been tested.
- The plugin supports one primary Wi-Fi device and an existing per-network `simple:short:threshold:long` policy. Wired primary connections, iwd, missing policies and unfamiliar formats are left alone. No DNS, BSSID, power, firewall or saved network profiles are changed.
- Every two seconds, the helper looks for an XStreaming process owned by the Steam user with a WebRTC-like UDP socket. Two consecutive samples start protection. Closing those sockets releases it on the next poll. The home screen and multicast DNS alone do not qualify. A stalled session with open sockets can still count as streaming. Other transports or future client changes may evade detection.
- Scanning may be useful while moving between access points. Explicit Wi-Fi scans may still occur. This feature cannot prevent unrelated frame drops.
- The root backend starts a restricted transient systemd unit. It checks process and socket metadata in `/proc` and changes only the active network object's `bgscan` property. It does not capture packets. Recovery data under `/run/decky-wifi-guard` consists of the prior policy, D-Bus owner and network object path. An external policy change or replacement supplicant takes precedence. On a network change protection stays off until the next session.
- Disconnecting, turning the switch off or unloading the plugin restores the previous policy. The worker checks that its parent still exists. systemd also runs recovery on unexpected worker exit. If D-Bus is unavailable, recovery may need to wait for the next start. Check `journalctl -u decky-wifi-guard.service` for diagnostics.

## Build and test

From this checkout with Node.js 22, npm and Python 3 installed, run

```sh
npm ci --ignore-scripts --legacy-peer-deps
npm run build
python3 -m unittest
python3 package_plugin.py
```

Use the generated `decky-wifi-guard.zip`, not a source archive. The package includes only the manifest, package metadata, compiled UI and the two Python modules.
