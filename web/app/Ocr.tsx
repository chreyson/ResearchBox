import { useEffect, useId, useRef, useState } from "react";
import {
  CircleAlert,
  CircleCheck,
  Clock3,
  Download,
  LoaderCircle,
  RotateCw,
  ScanText,
  Square,
  X,
} from "lucide-react";
import { api } from "./lib";

type Status = {
  state: "idle" | "queued" | "installing" | "running" | "stopping";
  pending: number;
  page: number;
  done: number;
  total: number;
  recognized: number[];
  empty: number[];
  languages: string[];
  engine: boolean;
  error: string;
};
export type OcrBox = [number, number, number, number, string];

export function useOcr(base: string) {
  const [status, setStatus] = useState<Status>();
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [open, setOpen] = useState(true);
  const panelId = useId();
  const toggleRef = useRef<HTMLButtonElement>(null);
  const version = useRef(0);
  const active = !!status && status.state !== "idle";
  const url = base + "/ocr";

  async function request(action: "status" | "start" | "install" | "stop") {
    const id = ++version.current;
    if (action !== "status") setSending(true);
    try {
      const next = await api<Status>(
        url,
        action === "install" || action === "start"
          ? { install: action === "install", retry_empty: !status?.pending }
          : undefined,
        action === "stop" ? "DELETE" : undefined,
      );
      if (id !== version.current) return;
      setStatus(next);
      setError("");
      if (next.error || action === "start" || action === "install")
        setOpen(true);
      else if (!status && !next.pending && !next.empty.length) setOpen(false);
    } catch (e) {
      if (id === version.current) {
        setError((e as Error).message);
        if (active && status) setStatus({ ...status });
      }
    } finally {
      if (id === version.current) setSending(false);
    }
  }

  useEffect(() => {
    request("status");
    return () => {
      version.current++;
    };
  }, [url]);

  useEffect(() => {
    if (!active || sending) return;
    const timer = window.setTimeout(
      () => request("status"),
      error ? 3500 : 1100,
    );
    return () => window.clearTimeout(timer);
  }, [status, active, sending, error]);

  const visible = !!(
    status?.pending ||
    status?.recognized.length ||
    status?.empty.length ||
    error ||
    active ||
    status?.error
  );
  if (!visible) return { toggle: null, panel: null, status };

  const missing = !status?.languages.length;
  const ready = !!status && !status.pending && !status.empty.length;
  const problem =
    error ||
    status?.error ||
    (status && !status.engine && !ready
      ? "缺少本地 OCR 引擎，请更新项目依赖后重启。"
      : "");
  const running = status?.state === "running";
  let tone: "pending" | "active" | "warning" | "success" = "pending";
  let title = "无法获取 OCR 状态";
  let detail = "";
  if (status) {
    if (status.state !== "idle") {
      tone = "active";
      title = {
        queued: "已加入本地 OCR 队列",
        installing: "正在下载并校验中英文语言包",
        running: status.page ? `正在识别第 ${status.page} 页` : "正在准备识别",
        stopping: "正在停止识别",
      }[status.state];
      detail =
        status.state === "stopping"
          ? "已完成的页面会保留。"
          : "离开阅读器后，任务仍会在本机继续。";
    } else if (status.pending) {
      title = problem
        ? `仍有 ${status.pending} 页待识别`
        : `${status.pending} 页没有文字层`;
      if (missing) {
        detail = "首次从 GitHub 下载中英文语言包（约 6.3 MB），论文留在本机。";
      } else if (status.languages.length === 1) {
        const english = status.languages[0] === "eng";
        detail = english
          ? "英文可离线识别。简体中文包从 GitHub 下载。"
          : "简体中文可离线识别。英文包从 GitHub 下载。";
      } else {
        detail = "中英文可离线识别，完成后可选字、搜索和提问。";
      }
    } else if (status.empty.length) {
      tone = "warning";
      const count = status.empty.length;
      const pages = status.empty.slice(0, 5).join("、");
      title = status.recognized.length
        ? `已识别 ${status.recognized.length} 页，${count} 页未识别出文字`
        : `${count} 页未识别出文字`;
      detail =
        count > 5
          ? `请核对原文。未识别的前 5 页为第 ${pages} 页。`
          : `请检查第 ${pages} 页是否为空白页。`;
    } else {
      tone = "success";
      title = `已识别 ${status.recognized.length} 页`;
      detail = "可选字、搜索和提问。请对照原文核实公式和表格。";
    }
  }
  if (problem) tone = "warning";
  const indicator = {
    pending: <ScanText />,
    active:
      status?.state === "queued" ? (
        <Clock3 />
      ) : (
        <LoaderCircle className="spin" />
      ),
    warning: <CircleAlert />,
    success: <CircleCheck />,
  }[tone];
  const toggle = (
    <button
      ref={toggleRef}
      className="ocrToggle"
      data-tone={tone}
      aria-expanded={open}
      aria-controls={open ? panelId : undefined}
      aria-label="本地 OCR"
      title="本地 OCR"
      onClick={() => {
        if (!open && !sending) request("status");
        setOpen(!open);
      }}
    >
      {open ? <ScanText /> : indicator}
      <span>OCR</span>
    </button>
  );
  const panel = open && (
    <section
      id={panelId}
      className="ocrPanel"
      data-tone={tone}
      aria-label="本地文字识别"
    >
      <div className="ocrInfo" role="status" aria-atomic="true">
        <span className="ocrGlyph" aria-hidden="true">
          {indicator}
        </span>
        <div className="ocrHeading">
          <strong>{title}</strong>
          {running && (
            <span>
              已处理 {status.done} / {status.total} 页
            </span>
          )}
        </div>
        <p className={problem ? "ocrError" : undefined}>{problem || detail}</p>
      </div>
      <div className="ocrActions">
        {!status ? (
          <button className="btn" onClick={() => request("status")}>
            <RotateCw /> 重试
          </button>
        ) : active ? (
          <button
            className="btn"
            disabled={sending || status.state === "stopping"}
            onClick={() => request("stop")}
          >
            <Square /> 停止
          </button>
        ) : !ready && status.engine ? (
          <>
            {!missing && (
              <button
                className="btn primary"
                disabled={sending}
                onClick={() => request("start")}
              >
                {(!status.pending || status.error) && <RotateCw />}
                {!status.pending
                  ? "重试空页"
                  : status.error
                    ? "重试识别"
                    : "本地识别"}
              </button>
            )}
            {status.languages.length < 2 && (
              <button
                className={missing ? "btn primary" : "btn"}
                disabled={sending}
                onClick={() => request("install")}
              >
                <Download /> {missing ? "下载并识别" : "补齐语言包并识别"}
              </button>
            )}
          </>
        ) : null}
      </div>
      <button
        className="icon ocrClose"
        title="收起 OCR 提示"
        onClick={() => {
          setOpen(false);
          toggleRef.current?.focus({ preventScroll: true });
        }}
      >
        <X />
      </button>
      {running && status.total > 0 && (
        <progress
          aria-label="OCR 处理进度"
          max={status.total}
          value={status.done}
        />
      )}
    </section>
  );
  return { toggle, panel, status };
}

// Build the selectable layer in the same coordinate system as PDF.js highlights.
export function paintOcr(
  layer: HTMLDivElement,
  boxes: OcrBox[],
  width: number,
  height: number,
  term: string,
) {
  const ctx = document.createElement("canvas").getContext("2d")!;
  const fragment = document.createDocumentFragment();
  const body = boxes
    .map((b) => b[4])
    .join("")
    .toLowerCase();
  const query = term.toLowerCase();
  let hit = query ? body.indexOf(query) : -1;
  let offset = 0;
  for (const [x, y, w, h, text] of boxes) {
    const word = document.createElement("span");
    word.textContent = text;
    const size = Math.max(1, h * height);
    ctx.font = size + "px sans-serif";
    const measured = ctx.measureText(text.trimEnd()).width || 1;
    word.style.left = x * 100 + "%";
    word.style.top = y * 100 + "%";
    word.style.font = ctx.font;
    word.style.lineHeight = "1";
    word.style.transform = `scaleX(${(w * width) / measured})`;
    while (hit >= 0 && hit + query.length <= offset)
      hit = body.indexOf(query, hit + 1);
    offset += text.toLowerCase().length;
    if (hit >= 0 && hit < offset) word.classList.add("hit");
    fragment.appendChild(word);
  }
  layer.replaceChildren(fragment);
}
