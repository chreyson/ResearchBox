import { useState } from "react";
import { api, ModelConfig, Provider } from "./lib";
import {
  Plus,
  Trash2,
  Check,
  PlugZap,
  LoaderCircle,
  Server,
  Cpu,
  History,
  ChevronLeft,
  ChevronDown,
  Pencil,
  Download,
  ShieldCheck,
} from "lucide-react";
import "./settings.css";

const protocols = {
  openai: ["OpenAI 兼容", "https://api.openai.com/v1", "OpenAI"],
  anthropic: ["Anthropic", "https://api.anthropic.com/v1", "Anthropic"],
  google: [
    "Google Gemini",
    "https://generativelanguage.googleapis.com/v1beta",
    "Google Gemini",
  ],
} as const;
const blank = {
  name: "",
  kind: "openai" as Provider["kind"],
  base: "",
  key: "",
};
const defaults = { model: "" };
type Log = {
  created: number;
  provider?: string;
  kind: string;
  model: string;
  task: string;
  ms: number;
  tokens: number;
  error: string;
};
type Props = { providers: Provider[]; refresh: () => Promise<void> };
type Screen = "list" | "new" | "edit" | "model" | "calls";

export function ModelPicker({
  providers,
  refresh,
  settings,
  toast,
}: Props & { settings: () => void; toast: (message: string) => void }) {
  const current = providers.find((v) => v.active);
  const [busy, setBusy] = useState(false);
  const options = providers.filter((v) => v.models.length);
  if (!options.length)
    return (
      <button className="small" onClick={settings}>
        <Server size={16} />
        配置 API
      </button>
    );
  return (
    <label
      className="modelPicker"
      title={current ? current.name + " · " + current.model : "选择模型"}
    >
      <Cpu />
      <span>{current ? current.name + " · " + current.model : "选择模型"}</span>
      <ChevronDown />
      <select
        aria-label="切换模型"
        disabled={busy}
        value={current ? JSON.stringify([current.id, current.model]) : ""}
        onChange={async (e) => {
          const value = e.target.value;
          if (value === "settings") {
            settings();
            return;
          }
          if (!value) return;
          const [id, model] = JSON.parse(value);
          setBusy(true);
          try {
            await api("/providers/" + id + "/activate", { model });
            await refresh();
          } catch (e) {
            toast((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <option value="" disabled>
          选择模型
        </option>
        {options.map((v) => (
          <optgroup key={v.id} label={v.name}>
            {v.models.map((m) => (
              <option key={m.model} value={JSON.stringify([v.id, m.model])}>
                {m.model}
              </option>
            ))}
          </optgroup>
        ))}
        <option value="settings">管理厂商与模型…</option>
      </select>
    </label>
  );
}

export default function Settings({ providers, refresh }: Props) {
  const [id, setId] = useState(providers[0]?.id || "");
  const [screen, show] = useState<Screen>(id ? "list" : "new");
  const [draft, edit] = useState(blank);
  const [model, setModel] = useState<ModelConfig>(defaults);
  const [previous, rename] = useState("");
  const [catalog, choices] = useState<string[] | null>(null);
  const [busy, wait] = useState("");
  const [notice, say] = useState({ text: "", error: false });
  const [logs, log] = useState<Log[]>([]);
  const selected = providers.find((v) => v.id === id);
  const url = "/providers/" + id;
  function message(text = "", error = false) {
    say({ text, error });
  }
  function navigate(screen: Screen) {
    message();
    show(screen);
    choices(null);
    if (screen !== "edit" && screen !== "new") edit(blank);
  }
  function select(p: Provider) {
    setId(p.id);
    navigate("list");
  }
  function vendor(p?: Provider) {
    navigate(p ? "edit" : "new");
    edit(p ? { name: p.name, kind: p.kind, base: p.base, key: "" } : blank);
  }
  function begin(m?: ModelConfig) {
    rename(m?.model || "");
    setModel(m || defaults);
    navigate("model");
  }
  async function perform(label: string, action: () => Promise<void>) {
    if (busy) return;
    wait(label);
    message();
    try {
      await action();
    } catch (e) {
      message((e as Error).message, true);
    } finally {
      wait("");
    }
  }
  function saveProvider() {
    perform("save", async () => {
      const p = await api<Provider>("/providers", {
        ...draft,
        id: screen === "edit" ? id : "",
        name: draft.name.trim(),
        base: draft.base.trim(),
        key: draft.key.trim(),
      });
      await refresh();
      select(p);
      if (!p.models.length) begin();
      message("已保存厂商 " + p.name);
    });
  }
  function saveModel() {
    perform("save", async () => {
      const p = await api<Provider>(url + "/models", {
        previous,
        model: model.model.trim(),
      });
      await refresh();
      select(p);
      message(
        p.active && p.model === model.model.trim()
          ? "已保存，当前使用 " + p.model
          : "已保存模型",
      );
    });
  }
  function loadCatalog() {
    perform("catalog", async () => {
      const names = await api<string[]>(url + "/catalog");
      choices(names);
      if (!names.length) message("该接口未返回模型，请手动输入 ID");
    });
  }
  function modelAction(
    m: ModelConfig,
    action: "activate" | "test" | "models/remove",
  ) {
    const current = selected?.active && selected.model === m.model;
    if (
      action === "models/remove" &&
      !confirm(
        "从 " +
          selected?.name +
          " 移除 " +
          m.model +
          "？" +
          (current ? "移除后需要重新启用其他模型。" : ""),
      )
    )
      return;
    perform(action + m.model, async () => {
      await api(url + "/" + action, { model: m.model });
      if (action !== "test") await refresh();
      message(
        action === "test"
          ? m.model + " 连接成功"
          : action === "activate"
            ? "已启用 " + selected?.name + " · " + m.model
            : "已移除模型",
      );
    });
  }
  function removeProvider() {
    if (!confirm("删除厂商「" + selected?.name + "」及其密钥和全部模型？"))
      return;
    perform("delete", async () => {
      await api(url, undefined, "DELETE");
      const next = providers.find((v) => v.id !== id);
      await refresh();
      if (next) select(next);
      else {
        setId("");
        vendor();
      }
    });
  }
  function history() {
    perform("calls", async () => {
      log(await api<Log[]>("/calls"));
      navigate("calls");
    });
  }
  return (
    <>
      <header className="settingsHeader">
        <h2>模型设置</h2>
        <button
          className="logLink"
          disabled={!!busy}
          onClick={() =>
            screen === "calls" ? navigate(selected ? "list" : "new") : history()
          }
        >
          {screen === "calls" ? (
            <>
              <ChevronLeft />
              返回设置
            </>
          ) : (
            <>
              <History />
              调用记录
            </>
          )}
        </button>
      </header>
      <fieldset className="providerLayout" disabled={!!busy}>
        <aside className="providers">
          <div className="vendorLabel">
            厂商 <span>{providers.length}</span>
          </div>
          {providers.map((v) => (
            <button
              className={
                id === v.id && screen !== "new" && screen !== "calls"
                  ? "vendor selectedVendor"
                  : "vendor"
              }
              onClick={() => select(v)}
              key={v.id}
            >
              <span className="vendorIcon">
                {v.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="vendorText">
                <b>{v.name}</b>
                <small>{v.models.length} 个模型</small>
              </span>
              {v.active && <i title="当前使用" />}
            </button>
          ))}
          <button
            className={"addVendor " + (screen === "new" ? "on" : "")}
            onClick={() => vendor()}
          >
            <Plus />
            添加厂商
          </button>
        </aside>
        <div className="providerBody">
          {screen === "calls" ? (
            <>
              <h3>调用记录</h3>
              <div className="log">
                {!logs.length
                  ? "暂无调用记录"
                  : logs.map((v, i) => (
                      <p key={i}>
                        {new Date(v.created * 1000).toLocaleString()} · {v.task}{" "}
                        · {v.provider || v.kind} / {v.model} · {v.ms} ms ·{" "}
                        {v.error || (v.tokens ? v.tokens + " tokens" : "成功")}
                      </p>
                    ))}
              </div>
            </>
          ) : screen === "new" || screen === "edit" ? (
            <>
              <h3>{screen === "new" ? "添加厂商" : "编辑厂商"}</h3>
              <p className="subline">
                同一厂商下的模型共用接口地址和 API Key。
              </p>
              {screen === "new" && (
                <div className="presets">
                  <span>快速填入</span>
                  {(Object.keys(protocols) as Provider["kind"][]).map((k) => (
                    <button
                      key={k}
                      onClick={() =>
                        edit({
                          kind: k,
                          base: protocols[k][1],
                          name: protocols[k][2],
                          key: "",
                        })
                      }
                    >
                      {protocols[k][2]}
                    </button>
                  ))}
                </div>
              )}
              <form
                className="settings"
                onSubmit={(e) => {
                  e.preventDefault();
                  saveProvider();
                }}
              >
                <label>
                  厂商名称
                  <input
                    required
                    maxLength={100}
                    placeholder="例如 DeepSeek、我的网关"
                    value={draft.name}
                    onChange={(e) => edit({ ...draft, name: e.target.value })}
                  />
                </label>
                <label>
                  接口协议
                  <select
                    value={draft.kind}
                    onChange={(e) => {
                      const kind = e.target.value as Provider["kind"];
                      const preset = draft.base === protocols[draft.kind][1];
                      edit({
                        ...draft,
                        kind,
                        base: preset ? protocols[kind][1] : draft.base,
                        name:
                          preset && draft.name === protocols[draft.kind][2]
                            ? protocols[kind][2]
                            : draft.name,
                        key: "",
                      });
                    }}
                  >
                    {Object.entries(protocols).map(([k, v]) => (
                      <option value={k} key={k}>
                        {v[0]}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="wide">
                  Base URL
                  <input
                    type="url"
                    required
                    placeholder={protocols[draft.kind][1]}
                    value={draft.base}
                    onChange={(e) => edit({ ...draft, base: e.target.value })}
                  />
                </label>
                <label className="wide">
                  API Key
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={draft.key}
                    placeholder={
                      screen === "edit" && selected?.masked
                        ? selected.masked + "  留空保留原密钥"
                        : "输入密钥，本地免密服务可留空"
                    }
                    onChange={(e) => edit({ ...draft, key: e.target.value })}
                  />
                </label>
                <div className="wide providerActions">
                  {screen === "edit" && (
                    <button
                      type="button"
                      className="removeVendor"
                      onClick={removeProvider}
                    >
                      <Trash2 />
                      删除厂商
                    </button>
                  )}
                  <span className="grow" />
                  {selected && (
                    <button
                      className="btn"
                      type="button"
                      onClick={() => select(selected)}
                    >
                      取消
                    </button>
                  )}
                  <button className="btn primary">
                    {busy === "save" && <LoaderCircle className="spin" />}
                    {screen === "new" ? "保存厂商并添加模型" : "保存厂商"}
                  </button>
                </div>
              </form>
            </>
          ) : selected && screen === "model" ? (
            <>
              <button className="crumb" onClick={() => select(selected)}>
                <ChevronLeft />
                {selected.name}
              </button>
              <h3>{previous ? "编辑模型" : "添加模型"}</h3>
              <p className="subline">
                {protocols[selected.kind][0]} · {selected.base}
              </p>
              <form
                className="settings"
                onSubmit={(e) => {
                  e.preventDefault();
                  saveModel();
                }}
              >
                <div className="wide modelId">
                  <label>
                    模型名称
                    <input
                      required
                      maxLength={200}
                      placeholder="输入厂商提供的模型名称"
                      value={model.model}
                      onChange={(e) =>
                        setModel({ ...model, model: e.target.value })
                      }
                    />
                  </label>
                  <button type="button" className="btn" onClick={loadCatalog}>
                    {busy === "catalog" ? (
                      <LoaderCircle className="spin" />
                    ) : (
                      <Download />
                    )}
                    获取模型列表
                  </button>
                </div>
                {catalog && catalog.length > 0 && (
                  <label className="wide">
                    可用模型
                    <select
                      aria-label="可用模型"
                      value={catalog.includes(model.model) ? model.model : ""}
                      onChange={(e) =>
                        setModel({ ...model, model: e.target.value })
                      }
                    >
                      <option value="" disabled>
                        选择一个模型（{catalog.length}）
                      </option>
                      {catalog.map((v) => (
                        <option
                          key={v}
                          disabled={
                            v !== previous &&
                            selected.models.some((m) => m.model === v)
                          }
                        >
                          {v}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <div className="wide providerActions">
                  <span className="grow" />
                  <button
                    className="btn"
                    type="button"
                    onClick={() => select(selected)}
                  >
                    取消
                  </button>
                  <button className="btn primary">保存模型</button>
                </div>
              </form>
            </>
          ) : (
            selected && (
              <>
                <div className="vendorHeading">
                  <h3>{selected.name}</h3>
                  <button className="btn" onClick={() => vendor(selected)}>
                    <Pencil />
                    编辑厂商
                  </button>
                </div>
                <p className="subline">
                  {protocols[selected.kind][0]} ·{" "}
                  {selected.masked ? "密钥已配置" : "免密连接"}
                </p>
                <p className="subline endpoint">{selected.base}</p>
                <div className="vendorHeading modelsTitle">
                  <b>模型列表</b>
                  <button className="btn primary" onClick={() => begin()}>
                    <Plus />
                    添加模型
                  </button>
                </div>
                {!selected.models.length && (
                  <button className="noModels" onClick={() => begin()}>
                    <Cpu />为 {selected.name} 添加第一个模型
                  </button>
                )}
                {selected.models.map((m) => {
                  const on = selected.active && selected.model === m.model;
                  return (
                    <div key={m.model} className="modelRow">
                      <div className="modelMeta">
                        <b>{m.model}</b>
                      </div>
                      {on ? (
                        <span className="enabled">
                          <Check />
                          使用中
                        </span>
                      ) : (
                        <button
                          className="btn"
                          onClick={() => modelAction(m, "activate")}
                        >
                          启用
                        </button>
                      )}
                      <button
                        className="icon"
                        title={"测试 " + m.model}
                        onClick={() => modelAction(m, "test")}
                      >
                        {busy === "test" + m.model ? (
                          <LoaderCircle className="spin" />
                        ) : (
                          <PlugZap />
                        )}
                      </button>
                      <button
                        className="icon"
                        title={"编辑 " + m.model}
                        onClick={() => begin(m)}
                      >
                        <Pencil />
                      </button>
                      <button
                        className="icon"
                        title={"移除 " + m.model}
                        onClick={() => modelAction(m, "models/remove")}
                      >
                        <Trash2 />
                      </button>
                    </div>
                  );
                })}
              </>
            )
          )}
          {notice.text && (
            <div
              role="status"
              className={"providerNotice " + (notice.error ? "warning" : "")}
            >
              {notice.text}
            </div>
          )}
        </div>
      </fieldset>
      <footer className="privacy">
        <ShieldCheck />
        密钥在本机后端加密保存。AI 搜索和阅读将使用同一个已启用的模型。
      </footer>
    </>
  );
}
