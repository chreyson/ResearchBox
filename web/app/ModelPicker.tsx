import { useRef, useState, useEffect, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import {
  Check,
  ChevronDown,
  Cpu,
  LoaderCircle,
  Search,
  Settings2,
} from "lucide-react";
import { api, Provider, ThinkingLevel } from "./lib";

const thinkingOptions: { value: ThinkingLevel; label: string }[] = [
  { value: "off", label: "关闭" },
  { value: "low", label: "低" },
  { value: "medium", label: "中" },
  { value: "high", label: "高" },
];

function supportsThinking(p: Provider | undefined) {
  if (!p) return false;
  const model = p.model.toLowerCase().replace(/^models\//, "");
  if (p.kind === "openai") return /^(gpt-5|o[134])(?:-|$)/.test(model);
  if (p.kind === "anthropic")
    return /^(claude-3-7|claude-4|claude-opus-4|claude-sonnet-4)/.test(model);
  return /^(gemini-2\.5|gemini-3)/.test(model);
}

export function ModelPicker({
  providers,
  refresh,
  settings,
  toast,
  disabled = false,
}: {
  providers: Provider[];
  refresh: () => Promise<void>;
  settings: () => void;
  toast: (msg: string) => void;
  disabled?: boolean;
}) {
  const current = providers.find((p) => p.active);
  const button = useRef<HTMLButtonElement>(null),
    panel = useRef<HTMLDivElement>(null);
  const [position, place] = useState<CSSProperties | null>(null);
  const [filter, search] = useState(""),
    [pending, wait] = useState(false);
  const options = providers.filter((p) => p.models.length);
  const groups = options
    .map((p) => ({
      ...p,
      models: p.models.filter((m) =>
        (p.name + " " + m.model)
          .toLowerCase()
          .includes(filter.trim().toLowerCase()),
      ),
    }))
    .filter((p) => p.models.length);
  function close() {
    place(null);
    search("");
  }
  function open() {
    if (!options.length) return settings();
    const r = button.current!.getBoundingClientRect();
    const up = r.top > innerHeight - r.bottom;
    const width = Math.min(320, innerWidth - 24);
    place({
      width,
      left: Math.max(12, Math.min(r.left, innerWidth - width - 12)),
      maxHeight: Math.min(420, (up ? r.top : innerHeight - r.bottom) - 18),
      ...(up ? { bottom: innerHeight - r.top + 8 } : { top: r.bottom + 8 }),
    });
  }
  const isOpen = !!position;
  useEffect(() => {
    if (!isOpen) return;
    panel.current?.querySelector("input")?.focus({ preventScroll: true });
    // Layout shifts can emit a scroll event just as the popup opens.
    // Follow the trigger until it leaves the viewport.
    function follow(e: Event) {
      if (!button.current || panel.current?.contains(e.target as Node)) return;
      const rect = button.current.getBoundingClientRect();
      if (rect.bottom <= 0 || rect.top >= innerHeight) close();
      else open();
    }
    function outside(e: Event) {
      if (
        !panel.current?.contains(e.target as Node) &&
        !button.current?.contains(e.target as Node)
      )
        close();
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("scroll", follow, true);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("scroll", follow, true);
      window.removeEventListener("resize", close);
    };
  }, [isOpen]);
  async function activate(
    id: string,
    model: string,
    thinking: ThinkingLevel,
    closeAfter = true,
  ) {
    if (closeAfter) {
      close();
      button.current?.focus();
    }
    if (
      current?.id === id &&
      current.model === model &&
      current.thinking === thinking
    )
      return;
    wait(true);
    try {
      await api("/providers/" + id + "/activate", { model, thinking });
      await refresh();
    } catch (e) {
      toast((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function choose(id: string, model: string) {
    activate(id, model, current?.thinking || "medium");
  }
  function chooseThinking(level: ThinkingLevel) {
    if (current) activate(current.id, current.model, level, false);
  }
  const label = current
    ? current.name + " · " + current.model
    : options.length
      ? "选择模型"
      : "配置模型";
  return (
    <>
      <button
        ref={button}
        aria-label="切换模型"
        aria-expanded={!!position}
        aria-haspopup="dialog"
        title={label}
        className="modelPicker"
        disabled={pending || disabled}
        onClick={() => (position ? close() : open())}
      >
        {pending ? <LoaderCircle className="spin" /> : <Cpu />}
        <span>{label}</span>
        <ChevronDown />
      </button>
      {position &&
        createPortal(
          <div
            role="dialog"
            aria-label="选择对话模型"
            className="modelPopup"
            style={position}
            ref={panel}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.stopPropagation();
                close();
                button.current?.focus();
              }
              if (["ArrowDown", "ArrowUp", "Enter"].includes(e.key)) {
                const list = Array.from(
                  panel.current!.querySelectorAll<HTMLButtonElement>(
                    ".modelChoice",
                  ),
                );
                const i = list.indexOf(
                  document.activeElement as HTMLButtonElement,
                );
                if (e.key === "Enter") {
                  if (i === -1 && e.target instanceof HTMLInputElement)
                    list[0]?.click();
                  return;
                }
                e.preventDefault();
                list[
                  (i +
                    (e.key === "ArrowDown" ? 1 : i < 0 ? 0 : -1) +
                    list.length) %
                    list.length
                ]?.focus();
              }
            }}
          >
            <label className="filterModels">
              <Search />
              <input
                placeholder="搜索厂商或模型"
                value={filter}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <div className="modelGroups">
              {!groups.length && (
                <p className="p-4 text-center text-sm text-neutral-500">
                  没有匹配的模型
                </p>
              )}
              {groups.map((p) => (
                <div className="modelGroup" key={p.id}>
                  <h4>{p.name}</h4>
                  {p.models.map((m) => {
                    const selected =
                      current?.id === p.id && current.model === m.model;
                    return (
                      <button
                        className={
                          "modelChoice" + (selected ? " chosenModel" : "")
                        }
                        key={m.model}
                        title={p.name + " · " + m.model}
                        aria-pressed={selected}
                        onClick={() => choose(p.id, m.model)}
                      >
                        <span>{m.model}</span>
                        {selected && <Check />}
                      </button>
                    );
                  })}
                </div>
              ))}
            </div>
            <div className="thinkingPicker">
              <div className="thinkingHeading">
                <span>思考强度</span>
                <small>
                  {supportsThinking(current)
                    ? "影响回答的推理深度"
                    : "该模型可能忽略此设置"}
                </small>
              </div>
              <div className="thinkingOptions" role="radiogroup" aria-label="思考强度">
                {thinkingOptions.map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    className={
                      "thinkingOption" +
                      ((current?.thinking || "medium") === option.value
                        ? " selectedThinking"
                        : "")
                    }
                    role="radio"
                    aria-checked={(current?.thinking || "medium") === option.value}
                    disabled={!current || pending}
                    onClick={() => chooseThinking(option.value)}
                  >
                    <i />
                    {option.label}
                  </button>
                ))}
              </div>
            </div>
            <button
              className="manageModels"
              onClick={() => {
                close();
                settings();
              }}
            >
              <Settings2 />
              管理厂商与模型
            </button>
          </div>,
          document.body,
        )}
    </>
  );
}
