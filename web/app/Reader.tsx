import { useEffect, useRef, useState, type MouseEvent } from "react";
import type { PDFDocumentProxy, TextLayer, RenderTask } from "pdfjs-dist";
import Markdown from "react-markdown";
import { ModelPicker } from "./Settings";
import remarkGfm from "remark-gfm";
import {
  ArrowLeft,
  ArrowUp,
  Square,
  Plus,
  MessagesSquare,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  Highlighter,
  LoaderCircle,
  Minus,
  Search,
  ScanText,
  Settings2,
  Sparkles,
  Trash2,
  X,
  NotebookPen,
  MessageSquarePlus,
} from "lucide-react";
import { readPaper, ReadingActivity } from "./ReadingActivity";
import { api, Chat, ModelUsage, ReadingStep, Mark, Paper, Provider } from "./lib";

type Pdf = typeof import("pdfjs-dist");
type Conversation = { id: string; title: string; messages: Chat[]; lastIndex: number };
function newConversationId() {
  return "chat-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
}
function conversationGroups(messages: Chat[]): Conversation[] {
  const groups = new Map<string, Conversation>();
  for (const [index, message] of messages.entries()) {
    const id = message.conversation_id || "legacy";
    const group = groups.get(id) || {
      id,
      title: message.question?.trim().slice(0, 80) || "历史对话",
      messages: [],
      lastIndex: index,
    };
    group.messages.push(message);
    group.lastIndex = index;
    groups.set(id, group);
  }
  return Array.from(groups.values()).sort((a, b) => b.lastIndex - a.lastIndex);
}
type Props = {
  p: Paper;
  providers: Provider[];
  back: () => void;
  toast: (s: string) => void;
  settings: () => void;
  refresh: () => Promise<void>;
};
type Selection = Mark & { left: number; top: number };
const noteCardKeys = ["结论", "方法", "数据集", "局限", "我的想法"] as const;
type NoteCards = Record<(typeof noteCardKeys)[number], string>;
function parseNoteCards(notes: string): NoteCards {
  const result = Object.fromEntries(noteCardKeys.map((key) => [key, ""])) as NoteCards;
  for (const [index, key] of noteCardKeys.entries()) {
    const next = noteCardKeys[index + 1];
    const pattern = new RegExp(`## ${key}\\s*\\n([\\s\\S]*?)(?=\\n## ${next || "$"}|$)`, "i");
    result[key] = (notes.match(pattern)?.[1] || "").trim();
  }
  return result;
}
function writeNoteCards(cards: NoteCards) {
  return noteCardKeys.map((key) => `## ${key}\n${cards[key].trim()}`).join("\n\n");
}
function replaceNoteCards(notes: string, cards: NoteCards) {
  let freeform = notes;
  for (const [index, key] of noteCardKeys.entries()) {
    const next = noteCardKeys[index + 1];
    freeform = freeform.replace(
      new RegExp(`(?:^|\\n)## ${key}\\s*\\n[\\s\\S]*?(?=\\n## ${next || "$"}|$)`, "i"),
      "",
    );
  }
  freeform = freeform.trim();
  return freeform ? `${freeform}\n\n${writeNoteCards(cards)}` : writeNoteCards(cards);
}
function Sheet({
  pdf,
  doc,
  num,
  width,
  marks,
  onSelect,
  term,
  onMark,
}: {
  pdf: Pdf;
  doc: PDFDocumentProxy;
  num: number;
  width: number;
  marks: Mark[];
  onSelect: (s: Selection | null) => void;
  term: string;
  onMark: () => void;
}) {
  const root = useRef<HTMLDivElement>(null),
    canvas = useRef<HTMLCanvasElement>(null),
    layer = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false),
    [aspect, ratio] = useState(1.36),
    [error, fail] = useState("");
  useEffect(() => {
    const obs = new IntersectionObserver(([v]) => setNear(v.isIntersecting), {
      rootMargin: "950px 0px",
    });
    obs.observe(root.current!);
    return () => obs.disconnect();
  }, []);
  useEffect(() => {
    const cv = canvas.current!,
      el = layer.current!;
    if (!near) {
      cv.width = cv.height = 1;
      el.replaceChildren();
      return;
    }
    let disposed = false,
      render: RenderTask | undefined,
      text: TextLayer | undefined;
    async function paint() {
      const page = await doc.getPage(num);
      if (disposed) return;
      const scale = width / page.getViewport({ scale: 1 }).width;
      const viewport = page.getViewport({ scale });
      ratio(viewport.height / viewport.width);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      cv.width = Math.floor(viewport.width * dpr);
      cv.height = Math.floor(viewport.height * dpr);
      el.style.setProperty("--total-scale-factor", String(scale));
      el.replaceChildren();
      render = page.render({
        canvas: cv,
        viewport,
        transform: [dpr, 0, 0, dpr, 0, 0],
      });
      text = new pdf.TextLayer({
        container: el,
        textContentSource: page.streamTextContent(),
        viewport,
      });
      await Promise.all([render.promise, text.render()]);
      if (disposed) return;
      if (term)
        for (const span of text.textDivs) {
          if (span.textContent?.toLowerCase().includes(term.toLowerCase()))
            span.classList.add("hit");
        }
    }
    paint().catch(() => {
      if (!disposed) fail("页面渲染失败，请下载原文查看。");
    });
    return () => {
      disposed = true;
      render?.cancel();
      text?.cancel();
    };
  }, [doc, pdf, num, width, near, term]);
  function pick() {
    const s = window.getSelection();
    if (!s || !s.rangeCount || !s.toString().trim()) {
      onSelect(null);
      return;
    }
    const range = s.getRangeAt(0);
    if (!layer.current?.contains(range.commonAncestorContainer)) {
      onSelect(null);
      return;
    }
    const area = root.current!.getBoundingClientRect(),
      box = range.getBoundingClientRect();
    const rects = Array.from(range.getClientRects())
      .filter((v) => v.width > 1 && v.height > 2)
      .map((v) =>
        [
          (v.x - area.x) / area.width,
          (v.y - area.y) / area.height,
          v.width / area.width,
          v.height / area.height,
        ].map((t) => Math.min(1, Math.max(t, 0))),
      );
    if (rects.length)
      onSelect({
        id: "",
        page: num,
        rects,
        text: s.toString().trim(),
        comment: "",
        left: Math.max(8, Math.min(window.innerWidth - 430, box.x)),
        top: box.top < 120 ? box.bottom + 6 : box.top - 52,
      });
  }
  return (
    <div
      className="sheet"
      data-page={num}
      ref={root}
      style={{ width, height: width * aspect }}
      onMouseUp={pick}
    >
      <canvas ref={canvas} />
      <div className="textLayer" ref={layer} />
      {marks.map((m) =>
        m.rects.map(([x, y, w, h], i) => (
          <button
            key={m.id + i}
            className="highlight"
            title={m.comment || m.text}
            onClick={onMark}
            style={{
              left: x * 100 + "%",
              top: y * 100 + "%",
              width: w * 100 + "%",
              height: h * 100 + "%",
            }}
          />
        )),
      )}
      {error && <p className="warning">{error}</p>}
    </div>
  );
}
function Annotation({
  mark,
  goto,
  save,
  remove,
}: {
  mark: Mark;
  goto: () => void;
  save: (m: Mark) => void;
  remove: () => void;
}) {
  const [comment, set] = useState(mark.comment);
  return (
    <div className="annotation">
      <button className="accent" onClick={goto}>
        第 {mark.page} 页
      </button>
      <button className="icon float-right" onClick={remove} title="删除高亮">
        <Trash2 />
      </button>
      <blockquote>{mark.text}</blockquote>
      <textarea
        placeholder="添加批注…"
        value={comment}
        onChange={(e) => set(e.target.value)}
        onBlur={() => {
          if (comment !== mark.comment) save({ ...mark, comment });
        }}
      />
    </div>
  );
}

export default function Reader({
  p,
  providers,
  back,
  toast,
  settings,
  refresh,
}: Props) {
  const base = "/papers/" + p.id,
    active = providers.find((m) => m.active);
  const [loaded, setDoc] = useState<{ pdf: Pdf; doc: PDFDocumentProxy } | null>(
      null,
    ),
    [error, fail] = useState(""),
    [page, change] = useState(p.page),
    [width, resize] = useState(730),
    [scale, zoom] = useState(1);
  const [sel, select] = useState<Selection | null>(null),
    [quote, cite] = useState<Mark | null>(null),
    [marks, mark] = useState(p.marks),
    [notes, edit] = useState(p.notes),
    [noteCards, setNoteCards] = useState<NoteCards>(() => parseNoteCards(p.notes)),
    [skimData, setSkimData] = useState(p.skim || null),
    [saved, sync] = useState(""),
    [tab, go] = useState(0),
    [stage, setStage] = useState(p.stage || "inbox");
  const [q, type] = useState(""),
    [allHistory, setAllHistory] = useState(p.history),
    [conversationId, setConversationId] = useState(
      () => conversationGroups(p.history)[0]?.id || newConversationId(),
    ),
    [showConversations, setShowConversations] = useState(false),
    [busy, wait] = useState(false),
    [search, find] = useState(false),
    [term, match] = useState(""),
    [hits, results] = useState<number[]>([]),
    [index, move] = useState(0);
  const [questionSent, sent] = useState({ text: "", selection: "" });
  const [steps, progress] = useState<ReadingStep[]>([]);
  const [liveUsage, setLiveUsage] = useState<ModelUsage | undefined>();
  const [problem, report] = useState("");
  const [draft, setDraft] = useState("");
  const controller = useRef<AbortController | null>(null);
  const conversations = conversationGroups(allHistory);
  const currentConversation =
    conversations.find((item) => item.id === conversationId) || {
      id: conversationId,
      title: "新会话",
      messages: [],
      lastIndex: -1,
    };
  const history = currentConversation.messages;
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    if (stage === "inbox") {
      api(base, { stage: "reading" }, "PATCH")
        .then(() => setStage("reading"))
        .catch(() => {});
    }
  }, [base]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (target.closest("input, textarea, button, select")) return;
      if (event.key === "ArrowRight" || event.key.toLowerCase() === "j") {
        event.preventDefault();
        jump(page + 1);
      } else if (event.key === "ArrowLeft" || event.key.toLowerCase() === "k") {
        event.preventDefault();
        jump(page - 1);
      } else if (event.key.toLowerCase() === "n") {
        event.preventDefault();
        go(2);
      } else if (event.key.toLowerCase() === "h") {
        event.preventDefault();
        go(3);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [page, p.count]);
  const scroll = useRef<HTMLDivElement>(null),
    input = useRef<HTMLTextAreaElement>(null),
    bottom = useRef<HTMLDivElement>(null),
    want = useRef(p.page),
    prev = useRef<string | null>(p.notes),
    writes = useRef(Promise.resolve());
  function jump(n: number) {
    if (!Number.isInteger(n) || n < 1 || n > p.count) return;
    want.current = n;
    change(n);
    const el = scroll.current?.querySelector<HTMLElement>(
      '[data-page="' + n + '"]',
    );
    if (el && scroll.current) scroll.current.scrollTop = el.offsetTop - 18;
  }
  useEffect(() => {
    let disposed = false,
      stop = () => {};
    import("pdfjs-dist")
      .then(async (pdf) => {
        if (disposed) return;
        pdf.GlobalWorkerOptions.workerSrc = "/pdf/pdf.worker.min.mjs";
        const task = pdf.getDocument({
          url: "/api" + base + "/document",
          cMapUrl: "/pdf/cmaps/",
          cMapPacked: true,
          standardFontDataUrl: "/pdf/standard_fonts/",
          wasmUrl: "/pdf/wasm/",
          isEvalSupported: false,
        });
        stop = () => {
          task.destroy();
        };
        const doc = await task.promise;
        if (!disposed) setDoc({ pdf, doc });
      })
      .catch(() => fail("无法打开此 PDF，可尝试下载原文。"));
    const obs = new ResizeObserver((entries) =>
      resize(Math.max(310, Math.min(1000, entries[0].contentRect.width - 40))),
    );
    obs.observe(scroll.current!);
    return () => {
      disposed = true;
      stop();
      obs.disconnect();
    };
  }, [base]);
  useEffect(() => {
    if (loaded) jump(want.current);
  }, [loaded, width, scale]);
  useEffect(() => {
    if (!loaded) return;
    if (page === p.page && want.current !== page) return;
    const id = setTimeout(
      () => api(base, { page }, "PATCH").catch((e) => toast(e.message)),
      250,
    );
    return () => clearTimeout(id);
  }, [page, loaded]);
  function track() {
    select(null);
    const el = scroll.current!;
    const hit = document
      .elementFromPoint(
        el.getBoundingClientRect().left + el.clientWidth / 2,
        el.getBoundingClientRect().top + Math.min(190, el.clientHeight / 3),
      )
      ?.closest<HTMLElement>("[data-page]");
    if (hit) {
      want.current = Number(hit.dataset.page);
      change(want.current);
    }
  }
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [history, tab, busy, steps, problem]);
  function saveNote(text: string) {
    if (prev.current === text) return;
    prev.current = text;
    sync("保存中…");
    writes.current = writes.current.then(async () => {
      try {
        await api(base + "/notes", { notes: text });
        if (prev.current === text) sync("已保存");
      } catch {
        prev.current = null;
        sync("保存失败，请重试");
        toast("笔记保存失败");
      }
    });
  }
  useEffect(() => {
    const id = setTimeout(() => saveNote(notes), 650);
    const flush = () => {
      if (prev.current !== notes)
        navigator.sendBeacon(
          "/api" + base + "/notes",
          new Blob([JSON.stringify({ notes })], { type: "application/json" }),
        );
    };
    window.addEventListener("pagehide", flush);
    return () => {
      clearTimeout(id);
      window.removeEventListener("pagehide", flush);
    };
  }, [notes]);
  async function highlight(m: Mark, del = false) {
    try {
      const value = {
        page: m.page,
        rects: m.rects,
        comment: m.comment,
        text: m.text,
        id: m.id,
      };
      mark(
        await api<Mark[]>(
          base + "/highlights" + (del ? "/" + m.id : ""),
          del ? undefined : value,
          del ? "DELETE" : undefined,
        ),
      );
      select(null);
      window.getSelection()?.removeAllRanges();
      if (!del && !m.id) toast("已保存高亮");
    } catch (e) {
      toast((e as Error).message);
    }
  }
  async function ask(question: string, source: Mark | null = quote) {
    if (!question.trim() || busy) return;
    if (!active) {
      go(0);
      select(null);
      type(question);
      cite(source);
      settings();
      return;
    }
    const request = new AbortController();
    controller.current = request;
    report("");
    sent({ text: question, selection: source?.text || "" });
    progress([]);
    setLiveUsage(undefined);
    setDraft("");
    wait(true);
    type("");
    cite(null);
    go(0);
    select(null);
    window.getSelection()?.removeAllRanges();
    try {
      const message = await readPaper(
        base,
        {
          question,
          page: source?.page || page,
          selection: source?.text || "",
          conversation_id: conversationId,
        },
        request.signal,
        (item) => progress((list) => [...list, item]),
        (text) => setDraft((value) => value + text),
        () => setDraft(""),
        (usage) => setLiveUsage(usage),
      );
      setAllHistory((v) => [...v, message]);
    } catch (e) {
      report(
        request.signal.aborted
          ? "已停止阅读，问题已保留。"
          : (e as Error).message,
      );
      type(question);
      cite(source);
    } finally {
      controller.current = null;
      wait(false);
    }
  }
  function startConversation() {
    if (busy) return;
    setConversationId(newConversationId());
    setShowConversations(false);
    report("");
    type("");
    cite(null);
  }
  function openConversation(id: string) {
    if (busy) return;
    setConversationId(id);
    setShowConversations(false);
    report("");
    type("");
    cite(null);
  }
  async function deleteConversation(id: string, event: MouseEvent) {
    event.stopPropagation();
    if (busy) return;
    const item = conversations.find((value) => value.id === id);
    if (!item || !confirm(`删除对话「${item.title}」？`)) return;
    try {
      await api(base + "/conversations/" + encodeURIComponent(id), undefined, "DELETE");
      const next = allHistory.filter(
        (message) => (message.conversation_id || "legacy") !== id,
      );
      setAllHistory(next);
      if (id === conversationId) {
        const fallback = conversationGroups(next)[0];
        setConversationId(fallback?.id || newConversationId());
      }
    } catch (e) {
      toast((e as Error).message);
    }
  }
  function saveAnswer(message: Chat) {
    const pages = (message.refs?.length ? message.refs : message.context_pages || [])
      .map((n) => `第 ${n} 页`)
      .join("、");
    const block = `## ${message.question}\n\n${message.answer}${pages ? `\n\n来源：${pages}` : ""}`;
    edit((current) => (current.trim() ? current.trimEnd() + "\n\n" + block : block));
    go(2);
    toast("已加入笔记");
  }
  function updateNoteCard(key: (typeof noteCardKeys)[number], value: string) {
    const next = { ...noteCards, [key]: value };
    setNoteCards(next);
    edit(replaceNoteCards(notes, next));
    sync("编辑中");
  }
  async function markDone() {
    try {
      await api(base, { stage: "done" }, "PATCH");
      setStage("done");
      toast("已标记为已读");
    } catch (e) {
      toast((e as Error).message);
    }
  }
  async function lookup(value: string) {
    match(value);
    if (!value) {
      results([]);
      return;
    }
    try {
      const pages = await api<string[]>(base + "/text");
      const list = pages
        .map((s, i) =>
          s.toLowerCase().includes(value.toLowerCase()) ? i + 1 : 0,
        )
        .filter(Boolean);
      results(list);
      move(0);
      if (list.length) jump(list[0]);
      else toast("未找到匹配文本");
    } catch (e) {
      toast((e as Error).message);
    }
  }
  function step(n: number) {
    if (!hits.length) return;
    const i = (index + n + hits.length) % hits.length;
    move(i);
    jump(hits[i]);
  }
  return (
    <div
      className="reader"
      onMouseDown={(e) => {
        if (!(e.target as HTMLElement).closest(".selection")) select(null);
      }}
    >
      <header className="top">
        <button
          className="icon"
          title="返回"
          onClick={async () => {
            saveNote(notes);
            await writes.current;
            if (prev.current === notes) back();
          }}
        >
          <ArrowLeft />
        </button>
        <b className="truncate grow">{p.title}</b>
        <a
          title="下载原文"
          className="icon"
          href={"/api" + base + "/document"}
          download={p.title + ".pdf"}
        >
          <Download />
        </a>
        <button
          className={"btn readerDone " + (stage === "done" ? "saved" : "")}
          onClick={markDone}
        >
          {stage === "done" ? "已读" : "标记已读"}
        </button>
        <button title="模型设置" className="icon" onClick={settings}>
          <Settings2 />
        </button>
      </header>
      <div className="readerBody">
        <div className="doc">
          <div className="toolbar">
            <button
              className="icon"
              title="上一页"
              onClick={() => jump(page - 1)}
              disabled={page <= 1}
            >
              <ChevronLeft />
            </button>
            <input
              key={page}
              aria-label="页码"
              defaultValue={page}
              onKeyDown={(e) => {
                if (e.key === "Enter") jump(Number(e.currentTarget.value));
              }}
              onBlur={(e) => jump(Number(e.target.value))}
            />{" "}
            / {p.count}
            <button
              className="icon"
              title="下一页"
              onClick={() => jump(page + 1)}
              disabled={page >= p.count}
            >
              <ChevronRight />
            </button>
            <i />
            <button
              className="icon"
              title="缩小"
              onClick={() => zoom(Math.max(0.5, scale - 0.1))}
            >
              <Minus />
            </button>
            <button title="自适应宽度" onClick={() => zoom(1)}>
              {Math.round(scale * 100)}%
            </button>
            <button
              className="icon"
              title="放大"
              onClick={() => zoom(Math.min(2.5, scale + 0.1))}
            >
              <Plus />
            </button>
            <i />
            <button
              className="icon"
              title="搜索正文"
              onClick={() => {
                find(!search);
                match("");
                results([]);
              }}
            >
              <Search />
            </button>
          </div>
          {search && (
            <form
              className="find"
              onSubmit={(e) => {
                e.preventDefault();
                const text = String(
                  new FormData(e.currentTarget).get("q") || "",
                );
                if (text === term) step(1);
                else lookup(text);
              }}
            >
              <input name="q" placeholder="输入关键词，按回车" autoFocus />
              <span>
                {hits.length ? index + 1 : 0}/{hits.length} 页
              </span>
              <button type="button" onClick={() => step(-1)}>
                <ChevronLeft />
              </button>
              <button>
                <ChevronRight />
              </button>
            </form>
          )}
          <div className="paperScroll" ref={scroll} onScroll={track}>
            {loaded ? (
              Array.from({ length: p.count }, (_, i) => (
                <Sheet
                  key={i}
                  pdf={loaded.pdf}
                  doc={loaded.doc}
                  num={i + 1}
                  width={Math.floor(width * scale)}
                  marks={marks.filter((m) => m.page === i + 1)}
                  onSelect={select}
                  term={term}
                  onMark={() => go(3)}
                />
              ))
            ) : (
              <div className="empty">
                {error || <LoaderCircle className="spin" />}
              </div>
            )}
          </div>
        </div>
        <section className="side">
          <div className="sideTabs">
            {["AI 对话", "速读", "笔记", "高亮"].map((s, i) => {
              const I = [Sparkles, ScanText, NotebookPen, Highlighter][i];
              return (
                <button
                  key={i}
                  className={tab === i ? "on" : ""}
                  onClick={() => go(i)}
                >
                  <I />
                  {s}
                  {i === 3 ? " " + marks.length : ""}
                </button>
              );
            })}
          </div>
          {tab === 1 ? (
            <div className="skimReader">
              <div className="skimReaderHead"><div><ScanText /><b>论文快速扫读</b></div><button className="btn" onClick={async () => { try { const value = await api<Paper["skim"]>(base + "/skim", { refresh: Boolean(skimData) }); if (value) { setSkimData(value); toast("已生成快速扫读"); } } catch (e) { toast((e as Error).message); } }}>生成 / 刷新</button></div>
              {skimData ? <div className="skimGrid">{[["一句话总结", skimData.summary], ["研究问题", skimData.question], ["方法", skimData.methods], ["主要发现", skimData.findings], ["局限", skimData.limitations]].map(([label, value]) => <div key={label}><b>{label}</b><p>{value || "未知"}</p></div>)}{!!skimData.pages?.length && <p className="hint">可核对页码 · {skimData.pages.join(", ")}</p>}</div> : <div className="empty"><ScanText /><p>先生成一份结构化速读，快速判断是否值得深入阅读。</p></div>}
            </div>
          ) : tab === 2 ? (
            <div className="notes">
              <div className="noteCards">
                {noteCardKeys.map((key) => <label key={key}><b>{key}</b><textarea value={noteCards[key]} onChange={(e) => updateNoteCard(key, e.target.value)} placeholder={`写下这篇论文的${key}…`} /></label>)}
              </div>
              <textarea
                value={notes}
                onChange={(e) => {
                  edit(e.target.value);
                  setNoteCards(parseNoteCards(e.target.value));
                  sync("编辑中");
                }}
                onBlur={() => saveNote(notes)}
                placeholder="记录这篇论文的观点、问题和灵感…"
              />
              <div className="flex justify-between items-center">
                <span>{saved}</span>
                <button className="btn" onClick={() => saveNote(notes)}>
                  保存笔记
                </button>
              </div>
            </div>
          ) : tab === 3 ? (
            <div className="chatScroll">
              {!marks.length && (
                <div className="empty">在 PDF 上选择文字并点击「高亮」</div>
              )}
              {marks.map((m) => (
                <Annotation
                  key={m.id}
                  mark={m}
                  goto={() => jump(m.page)}
                  save={highlight}
                  remove={() => highlight(m, true)}
                />
              ))}
            </div>
          ) : (
            <>
              <div className="conversationBar">
                <button
                  className="newConversation"
                  onClick={startConversation}
                  disabled={busy}
                  title="新建对话"
                >
                  <Plus />
                  新会话
                </button>
                <button
                  className="conversationCurrent"
                  onClick={() => setShowConversations((value) => !value)}
                  disabled={busy}
                  title="切换对话"
                >
                  <MessagesSquare />
                  <span>{currentConversation.title}</span>
                  <ChevronDown className={showConversations ? "up" : ""} />
                </button>
              </div>
              {showConversations && (
                <div className="conversationList">
                  <div className="conversationListTitle">历史对话</div>
                  {conversations.length ? (
                    conversations.map((item) => (
                      <button
                        className={
                          "conversationItem" +
                          (item.id === conversationId ? " selected" : "")
                        }
                        key={item.id}
                        onClick={() => openConversation(item.id)}
                      >
                        <span className="conversationItemText">
                          <b>{item.title}</b>
                          <small>{item.messages.length} 条消息</small>
                        </span>
                        <span
                          className="conversationDelete"
                          role="button"
                          title="删除对话"
                          onClick={(event) => deleteConversation(item.id, event)}
                        >
                          <Trash2 />
                        </span>
                      </button>
                    ))
                  ) : (
                    <p className="conversationEmpty">还没有历史对话</p>
                  )}
                </div>
              )}
              <div className="chatScroll">
                {p.error && <p className="warning">{p.error}</p>}
                {!history.length && !busy && (
                  <div className="intro">
                    <Sparkles />
                    <h2>论文阅读助手</h2>
                    <p>选中原文即可解释、翻译或追问，也可以直接提问。</p>
                    {[
                      "总结这篇论文的主要贡献",
                      "作者采用了哪些研究方法？",
                      "这项研究有哪些局限？",
                    ].map((s) => (
                      <button key={s} onClick={() => ask(s)}>
                        {s}
                        <ChevronRight />
                      </button>
                    ))}
                  </div>
                )}
                {history.map((m, i) => (
                  <div className="turn" key={i}>
                    <div className="userMsg">
                      {m.selection && <blockquote>{m.selection}</blockquote>}
                      {m.question}
                    </div>
                    <b>
                      <Sparkles />
                      {m.provider ? m.provider + " · " : ""}
                      {m.model}
                    </b>
                    {m.steps && (
                      <ReadingActivity
                        steps={m.steps}
                        jump={jump}
                        seconds={m.seconds ?? 0}
                        usage={m.usage}
                      />
                    )}
                    <div className="markdown">
                      <Markdown
                        remarkPlugins={[remarkGfm]}
                        components={{
                          img: () => null,
                          a: ({ href, children }) =>
                            href?.startsWith("#p") ? (
                              <button
                                className="cite"
                                onClick={() => jump(Number(href.slice(2)))}
                              >
                                {children}
                              </button>
                            ) : (
                              <span>{children}</span>
                            ),
                        }}
                      >
                        {m.answer.replace(/\[p\.(\d+)\]/g, "[第 $1 页](#p$1)")}
                      </Markdown>
                    </div>
                    <div className="refs">
                      {m.refs.length ? "引用" : "提供给模型的参考页"}
                      {(m.refs.length ? m.refs : m.context_pages).map((n) => (
                        <button key={n} onClick={() => jump(n)}>
                          P.{n}
                        </button>
                      ))}
                      <button className="saveAnswer" onClick={() => saveAnswer(m)}>
                        <NotebookPen />
                        加入笔记
                      </button>
                    </div>
                  </div>
                ))}
                {busy && (
                  <div className="turn">
                    <div className="userMsg">
                      {questionSent.selection && (
                        <blockquote>
                          {questionSent.selection.slice(0, 180)}
                        </blockquote>
                      )}
                      {questionSent.text}
                    </div>
                    <ReadingActivity
                      steps={steps}
                      jump={jump}
                      usage={liveUsage}
                    />
                    {draft && (
                      <div className="streamDraft markdown">{draft}</div>
                    )}
                  </div>
                )}
                {!busy && problem && (
                  <p className="warning" role="alert">
                    {problem}
                  </p>
                )}
                <div ref={bottom} />
              </div>
              <div className="composer">
                {quote && (
                  <blockquote>
                    <button className="float-right" onClick={() => cite(null)}>
                      <X />
                    </button>
                    {quote.text.slice(0, 180)}
                  </blockquote>
                )}
                <textarea
                  ref={input}
                  placeholder="向这篇论文提问…"
                  value={q}
                  maxLength={4000}
                  disabled={busy}
                  onChange={(e) => type(e.target.value)}
                  onKeyDown={(e) => {
                    if (
                      !e.nativeEvent.isComposing &&
                      e.key === "Enter" &&
                      !e.shiftKey
                    ) {
                      e.preventDefault();
                      ask(q);
                    }
                  }}
                />
                <div className="flex justify-between items-center">
                  <ModelPicker
                    disabled={busy}
                    providers={providers}
                    refresh={refresh}
                    toast={toast}
                    settings={settings}
                  />
                  {busy ? (
                    <button
                      className="submit stopReading"
                      title="停止阅读"
                      onClick={() => controller.current?.abort()}
                    >
                      <Square fill="currentColor" />
                    </button>
                  ) : (
                    <button
                      title="发送"
                      className="submit"
                      disabled={!q.trim() || busy}
                      onClick={() => ask(q)}
                    >
                      <ArrowUp />
                    </button>
                  )}
                </div>
              </div>
            </>
          )}
        </section>
      </div>
      {sel && (
        <div
          className="selection"
          style={{ top: sel.top, left: sel.left }}
          onMouseDown={(e) => e.preventDefault()}
        >
          <button onClick={() => highlight(sel)}>
            <Highlighter />
            高亮
          </button>
          {["解释", "总结", "翻译", "质疑"].map((s) => (
            <button
              key={s}
              onClick={() =>
                ask(
                  s === "翻译"
                    ? "请将所选文字翻译成中文"
                    : "请" + s + "所选文字",
                  sel,
                )
              }
            >
              {s}
            </button>
          ))}
          <button
            onClick={() => {
              go(0);
              cite(sel);
              select(null);
              setTimeout(() => input.current?.focus(), 10);
            }}
          >
            <MessageSquarePlus />
            追问
          </button>
        </div>
      )}
    </div>
  );
}
