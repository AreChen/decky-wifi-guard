import { callable, definePlugin } from "@decky/api";
import { PanelSection, PanelSectionRow, ToggleField } from "@decky/ui";
import { useEffect, useState } from "react";

type State = "off" | "idle" | "paused" | "unavailable" | "error";
const status = callable<[], State>("status");
const setEnabled = callable<[enabled: boolean], State>("set_enabled");
const zh = navigator.language.startsWith("zh");
const labels: Record<State, string> = zh ? {
  off: "已关闭", idle: "等待 Xbox 串流", paused: "串流中 · 已暂停后台扫描",
  unavailable: "当前网络不支持，未修改", error: "服务异常，请检查网络或重新开启"
} : {
  off: "Off", idle: "Waiting for a stream", paused: "Streaming · scans paused",
  unavailable: "Unavailable on this network", error: "Check Wi-Fi and toggle again"
};

function Panel() {
  const [state, update] = useState<State>();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (busy) return;
    let live = true;
    const refresh = () => status().then(s => { if (live) update(s); })
      .catch(() => { if (live) update("error"); });
    void refresh();
    const timer = setInterval(refresh, 2500);
    return () => { live = false; clearInterval(timer); };
  }, [busy]);
  return <PanelSection title="XStreaming">
    <PanelSectionRow>
      <ToggleField label={zh ? "串流时暂停 Wi-Fi 扫描" : "Pause background scans"}
        description={zh ? "断开后自动恢复。串流期间可能延迟 Wi-Fi 漫游。" :
          "Restores on disconnect. Wi-Fi roaming may be delayed during play."}
        checked={!!state && state !== "off"} disabled={!state || busy}
        onChange={async enabled => {
          setBusy(true);
          try { update(await setEnabled(enabled)); }
          catch { update("error"); }
          finally { setBusy(false); }
        }} />
    </PanelSectionRow>
    <PanelSectionRow>
      <div style={{fontSize: 14, color: state === "paused" ? "#83e5b4" : "#b8cbd8"}}>
        {state ? labels[state] : "…"}
      </div>
    </PanelSectionRow>
  </PanelSection>;
}

export default definePlugin(() => ({
  name: "WiFi Guard",
  icon: <svg width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round">
    <path d="M2 8Q12 0 22 8M5 12Q12 6 19 12M8 16Q12 12 16 16M12 20v.1"/>
  </svg>,
  content: <Panel/>
}));
