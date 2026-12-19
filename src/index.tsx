import { callable, definePlugin } from "@decky/api";
import { ButtonItem, DropdownItem, PanelSection, PanelSectionRow, TextField, ToggleField } from "@decky/ui";
import { useEffect, useState } from "react";

type State = "off" | "idle" | "paused" | "unavailable" | "error";
type Status = { state: State; apps: string[] };
type Apps = { xstreaming: boolean; moonlight: boolean; custom: string[] };
const status = callable<[], Status>("status");
const setEnabled = callable<[enabled: boolean], State>("set_enabled");
const getApps = callable<[], Apps>("get_apps");
const saveApps = callable<[apps: Apps], Apps>("set_apps");
const runningApps = callable<[], string[]>("running_apps");
const zh = navigator.language.startsWith("zh");
const labels: Record<State, string> = zh ? {
  off: "已关闭", idle: "等待所选应用", paused: "已暂停后台扫描",
  unavailable: "当前网络不支持或已变化", error: "服务异常，请关闭后重新开启"
} : {
  off: "Off", idle: "Waiting for selected apps", paused: "Background scans paused",
  unavailable: "Network unavailable or changed", error: "Service error. Toggle off and on."
};

function Panel() {
  const [current, update] = useState<Status>();
  const [apps, setApps] = useState<Apps>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [options, setOptions] = useState<string[]>();
  const [name, setName] = useState("");
  useEffect(() => {
    if (busy) return;
    let live = true;
    const refresh = () => status().then(s => { if (live) update(s); })
      .catch(() => { if (live) setError(true); });
    void refresh();
    void getApps().then(a => { if (live) setApps(a); })
      .catch(() => { if (live) setError(true); });
    const timer = setInterval(refresh, 2500);
    return () => { live = false; clearInterval(timer); };
  }, [busy]);

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setError(false);
    try { await action(); }
    catch { setError(true); }
    finally { setBusy(false); }
  }
  function change(next: Apps) {
    return act(async () => {
      setApps(await saveApps(next));
      setName("");
    });
  }

  const empty = apps && !(apps.xstreaming || apps.moonlight || apps.custom.length);
  const available = options?.filter(n => !apps?.custom.includes(n)) ?? [];
  const valid = name.trim() && !/[/\x00-\x1f\x7f]/.test(name) && name.trim().length <= 128 &&
    !/^(xstreaming|moonlight(-qt)?|\.{1,2})$/i.test(name.trim()) && !apps?.custom.includes(name.trim());
  return <>
    <PanelSection>
      <PanelSectionRow>
        <ToggleField label={zh ? "自动暂停 Wi-Fi 后台扫描" : "Pause background Wi-Fi scans"}
          description={zh ? "最后一个受保护的应用结束后恢复。可能延迟漫游。" :
            "Restores after the last protected app. May delay roaming."}
          checked={!!current && current.state !== "off"} disabled={!current || busy}
          onChange={enabled => act(async () => {
            const state = await setEnabled(enabled);
            if (state === "error") throw new Error();
            update({state, apps: []});
          })} />
      </PanelSectionRow>
      <PanelSectionRow>
        <div style={{fontSize: 14, overflowWrap: "anywhere",
          color: error ? "#ffb590" : current?.state === "paused" ? "#83e5b4" : "#b8cbd8"}}>
          {error ? (zh ? "操作失败，请重新打开面板" : "Request failed. Reopen the panel.") :
            current ? labels[current.state] : "…"}
          {!error && !!current?.apps.length && <div>{current.apps.join(" · ")}</div>}
          {empty && <div>{zh ? "请至少选择一个应用" : "Select at least one app"}</div>}
        </div>
      </PanelSectionRow>
    </PanelSection>
    {apps && <>
      <PanelSection title={zh ? "仅串流期间" : "During streaming"}>
        {(["xstreaming", "moonlight"] as const).map(id =>
          <PanelSectionRow key={id}>
            <ToggleField label={id === "moonlight" ? "Moonlight" : "XStreaming"}
              checked={apps[id]} disabled={busy}
              onChange={checked => change({...apps, [id]: checked})} />
          </PanelSectionRow>)}
      </PanelSection>
      <PanelSection title={zh ? "自定义 · 运行期间" : "Custom · While running"}>
        {apps.custom.map(n =>
          <PanelSectionRow key={n}>
            <ButtonItem label={<span style={{overflowWrap: "anywhere"}}>{n}</span>} disabled={busy}
              onClick={() => change({...apps, custom: apps.custom.filter(a => a !== n)})}>
              {zh ? "移除" : "Remove"}
            </ButtonItem>
          </PanelSectionRow>)}
        {apps.custom.length < 32 && <>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy}
              description={zh ? "按可执行文件名匹配，应用在后台运行时也生效。" :
                "Matches executable names, including background apps."}
              onClick={() => act(async () => setOptions(await runningApps()))}>
              {options ? (zh ? "刷新列表" : "Refresh list") : (zh ? "从运行中选择" : "Choose running app")}
            </ButtonItem>
          </PanelSectionRow>
          {!!available.length && <PanelSectionRow>
            <DropdownItem label={zh ? "运行中" : "Running"} disabled={busy}
              rgOptions={available.map(n => ({label: n, data: n}))}
              strDefaultLabel={zh ? "选择应用" : "Choose app"}
              selectedOption={name} onChange={item => setName(item.data)} />
          </PanelSectionRow>}
          <PanelSectionRow>
            <TextField label={zh ? "可执行文件名" : "Executable name"} placeholder="chiaki-ng"
              disabled={busy} value={name} onChange={event => setName(event.target.value)} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy || !valid}
              onClick={() => change({...apps, custom: [...apps.custom, name.trim()]})}>
              {zh ? "添加应用" : "Add app"}
            </ButtonItem>
          </PanelSectionRow>
        </>}
      </PanelSection>
    </>}
  </>;
}

export default definePlugin(() => ({
  name: "WiFi Guard",
  icon: <svg width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round">
    <path d="M2 8Q12 0 22 8M5 12Q12 6 19 12M8 16Q12 12 16 16M12 20v.1"/>
  </svg>,
  content: <Panel/>
}));
