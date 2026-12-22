import { useEffect, useState } from "react";
import { Check, LoaderCircle, Sparkles, ChevronRight } from "lucide-react";
import { Chat, ModelUsage, ReadingStep } from "./lib";

export async function readPaper(
  base: string,
  body: {
    question: string;
    selection: string;
    page: number;
    conversation_id: string;
    images?: string[];
  },
  signal: AbortSignal,
  onStep: (step: ReadingStep) => void,
  onDelta: (text: string) => void,
  onReset: () => void,
  onUsage?: (usage: ModelUsage) => void,
): Promise<Chat> {
  const res = await fetch("/api" + base + "/agent", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok)
    throw Error((await res.json().catch(() => ({}))).detail || "阅读请求失败");
  if (!res.body) throw Error("未收到阅读响应");
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n")) !== -1) {
      const line = buffer.slice(0, end);
      buffer = buffer.slice(end + 1);
      if (!line) continue;
      const event = JSON.parse(line);
      if (event.error) throw Error(event.error);
      if (event.step) onStep(event.step);
      if (event.usage && onUsage) onUsage(event.usage);
      if (event.delta) onDelta(event.delta);
      if (event.reset) onReset();
      if (event.message) return event.message;
    }
  }
  throw Error("阅读连接已中断，请重试");
}

type ActivityProps = {
  steps: ReadingStep[];
  jump: (page: number) => void;
  seconds?: number;
  usage?: ModelUsage;
};
function usageLabel(usage?: ModelUsage) {
  if (!usage || !usage.input_tokens) return "";
  const rate =
    usage.cache_rate == null ? "—" : Math.round(usage.cache_rate * 100) + "%";
  return `缓存读取 ${rate} · 输入 ${usage.input_tokens.toLocaleString()} · 输出 ${usage.output_tokens.toLocaleString()}`;
}
export function ReadingActivity({
  steps,
  jump,
  seconds,
  usage,
}: ActivityProps) {
  const [elapsed, tick] = useState(0);
  const running = seconds == null;
  useEffect(() => {
    if (!running) return;
    const start = Date.now();
    const id = setInterval(
      () => tick(Math.floor((Date.now() - start) / 1000)),
      1000,
    );
    return () => clearInterval(id);
  }, [running]);
  const list = (
    <ol className="readingSteps">
      {steps.map((s, i) => {
        const last = running && i === steps.length - 1;
        return (
          <li key={i} className={last ? "currentStep" : ""}>
            {last ? <LoaderCircle className="spin" /> : <Check />}
            <div>
              {s.label}
              {s.pages.length > 0 && (
                <div className="stepPages">
                  {s.pages.map((n) => (
                    <button key={n} onClick={() => jump(n)}>
                      P.{n}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
  if (!running)
    return (
      <details className="pastActivity">
        <summary>
          <ChevronRight />
          阅读过程 · {steps.length} 步 · {seconds} 秒
        </summary>
        {list}
        {usageLabel(usage) && <p className="usageLine">{usageLabel(usage)}</p>}
      </details>
    );
  return (
    <div className="liveActivity">
      <div className="activityTitle">
        <Sparkles />
        论文阅读助手<small>{elapsed} 秒</small>
      </div>
      <div role="status">
        {steps.length ? list : <p className="hint">正在连接阅读助手…</p>}
      </div>
      {usageLabel(usage) && <p className="usageLine">{usageLabel(usage)}</p>}
      {elapsed >= 60 && (
        <p className="hint">仍在等待模型响应，单次响应最长等待 10 分钟。</p>
      )}
    </div>
  );
}
