"use client";
import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Bookmark,
  Check,
  ChevronDown,
  ChevronRight,
  Clock3,
  Compass,
  Database,
  Download,
  Copy,
  FileText,
  FolderOpen,
  Highlighter,
  History,
  Inbox,
  Layers3,
  LibraryBig,
  ListPlus,
  LoaderCircle,
  PanelLeft,
  Plus,
  Quote,
  Trash2,
  Search,
  ThumbsDown,
  ThumbsUp,
  Network,
  GitBranch,
  Settings2,
  Sparkles,
  UploadCloud,
  X,
  Link2,
  HardDrive,
  ArrowLeft,
  FileUp,
} from "lucide-react";
import {
  api,
  comparePapers,
  Paper,
  Provider,
  Result,
  same,
  SavedSearch,
  sources,
  Work,
  Watch,
  Skim,
} from "./lib";
import Settings, { ModelPicker } from "./Settings";
import { useRecommendations } from "./Recommendations";
import Storage from "./Storage";
import Reader from "./Reader";
import { useDigest } from "./Digest";
const nav = ["发现论文", "我的文献库", "阅读队列", "我的收藏", "笔记与高亮"];
const icons = [Compass, LibraryBig, Inbox, Bookmark, Highlighter];
type Dialog =
  | "storage"
  | "settings"
  | "import"
  | "details"
  | "history"
  | "delete"
  | "compare"
  | null;
type SearchPreset = Pick<
  SavedSearch,
  "ai" | "sources" | "sort" | "source" | "year" | "open"
>;
const stageLabels: Record<Paper["stage"], string> = {
  inbox: "待处理",
  reading: "阅读中",
  done: "已读",
  snoozed: "稍后",
  archived: "已归档",
};
function by(p: Work) {
  return p.authors.length
    ? p.authors.slice(0, 3).join(", ") + (p.authors.length > 3 ? " et al." : "")
    : "作者信息待补充";
}
export default function Home() {
  const [tab, go] = useState(0),
    [collapsed, fold] = useState(false),
    [dialog, modal] = useState<Dialog>(null);
  const [library, setLib] = useState<Paper[]>([]),
    [providers, setProviders] = useState<Provider[]>([]),
    [savedSearches, setSavedSearches] = useState<SavedSearch[]>([]),
    [watches, setWatches] = useState<Watch[]>([]),
    [detail, setDetail] = useState<Paper | null>(null),
    [paper, read] = useState<Paper | null>(null),
    [focus, inspect] = useState<Work | null>(null),
    [compareIds, setCompareIds] = useState<string[]>([]),
    [compareAnswer, setCompareAnswer] = useState("");
  const [q, type] = useState(""),
    [ai, mode] = useState(false),
    [chosen, choose] = useState(sources),
    [menu, drop] = useState(false),
    [result, show] = useState<Result | null>(null),
    [busy, wait] = useState(false);
  const [sort, order] = useState("相关性"),
    [year, since] = useState(""),
    [open, only] = useState(false),
    [source, limit] = useState("");
  const [recent, remember] = useState<string[]>([]),
    [link, edit] = useState(""),
    [msg, tell] = useState(""),
    [pending, lock] = useState(false),
    [local, find] = useState(""),
    [matches, setMatches] = useState<Paper[] | null>(null);
  const [compareQuestion, setCompareQuestion] = useState(
    "比较这些论文的研究问题、方法、数据、主要结论和局限，并指出它们之间的差异。",
  );
  const [compareBusy, setCompareBusy] = useState(false);
  const [compareSteps, setCompareSteps] = useState<string[]>([]);
  const [skimBusy, setSkimBusy] = useState(false);
  const [relations, setRelations] = useState<{ nodes: { key: string; title: string; year?: number; url?: string }[]; edges: { relation: string; key: string }[] } | null>(null);
  const [versions, setVersions] = useState<{ version: number; date: string; title: string; url: string }[]>([]);
  const [relationBusy, setRelationBusy] = useState(false);
  const [citationBusy, setCitationBusy] = useState(false);
  const upload = useRef<HTMLInputElement>(null),
    timer = useRef<ReturnType<typeof setTimeout> | null>(null),
    searchRef = useRef<HTMLTextAreaElement>(null),
    sequence = useRef(0),
    compareController = useRef<AbortController | null>(null);
  const active = providers.find((m) => m.active);
  function toast(s: string) {
    tell(s);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => tell(""), 4500);
  }
  async function refresh() {
    const [l, m, saved, followed] = await Promise.all([
      api<Paper[]>("/papers"),
      api<Provider[]>("/providers"),
      api<SavedSearch[]>("/saved-searches"),
      api<Watch[]>("/watches"),
    ]);
    setLib(l);
    setProviders(m);
    setSavedSearches(saved);
    setWatches(followed);
  }
  function route() {
    const path = location.hash.slice(1);
    if (/^paper\/[a-f0-9]{32}$/.test(path)) {
      api<Paper[]>("/papers")
        .then(setLib)
        .catch(() => {});
      api<Paper>("/papers/" + path.slice(6))
        .then((p) => {
          if (location.hash.slice(1) === path) read(p);
        })
        .catch((e) => toast(e.message));
    } else {
      read(null);
      go(/^[0-4]$/.test(path) ? Number(path) : 0);
      refresh().catch((e) => toast(e.message));
    }
  }
  useEffect(() => {
    refresh().catch((e) => toast(e.message));
    route();
    remember(JSON.parse(localStorage.getItem("recent") || "[]"));
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        modal(null);
        drop(false);
      }
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", esc);
    window.addEventListener("hashchange", route);
    return () => {
      window.removeEventListener("keydown", esc);
      window.removeEventListener("hashchange", route);
    };
  }, []);
  useEffect(() => {
    let stale = false;
    if (!local.trim()) {
      setMatches(null);
      return;
    }
    const task = setTimeout(
      () =>
        api<Paper[]>("/papers?q=" + encodeURIComponent(local))
          .then((items) => {
            if (!stale) setMatches(items);
          })
          .catch((e) => toast(e.message)),
      230,
    );
    return () => {
      stale = true;
      clearTimeout(task);
    };
  }, [local, library]);
  const savedFocus =
    focus &&
    library.find((p) => (focus.id ? p.id === focus.id : same(p, focus)));
  const baseCurrent = savedFocus
    ? { ...savedFocus, pdf: savedFocus.pdf || focus?.pdf || "" }
    : focus;
  const current = detail && focus?.id === detail.id ? detail : baseCurrent;
  const record = current?.id ? (current as Paper) : null;
  useEffect(() => {
    if (!library.some((p) => p.status === "downloading")) return;
    const id = setInterval(
      () => refresh().catch((e) => toast(e.message)),
      1400,
    );
    return () => clearInterval(id);
  }, [library]);
  function jump(i: number) {
    if (innerWidth <= 560) fold(false);
    location.hash = String(i);
    go(i);
    read(null);
    modal(null);
    find("");
    drop(false);
    window.scrollTo(0, 0);
  }
  function reset() {
    sequence.current++;
    wait(false);
    type("");
    show(null);
    since("");
    order("相关性");
    only(false);
    limit("");
  }
  async function query(value = q, preset?: SearchPreset) {
    if (!value.trim() || busy) return;
    const useAi = preset?.ai ?? ai;
    const useSources = preset?.sources ?? chosen;
    if (useAi && !active) {
      type(value);
      modal("settings");
      return;
    }
    if (preset) {
      mode(useAi);
      choose(useSources);
    }
    jump(0);
    type(value);
    wait(true);
    show(null);
    drop(false);
    order("相关性");
    since("");
    only(false);
    limit("");
    const n = ++sequence.current;
    const list = [value, ...recent.filter((v) => v !== value)].slice(0, 20);
    remember(list);
    localStorage.setItem("recent", JSON.stringify(list));
    try {
      const r = await api<Result>("/search", {
        q: value,
        ai: useAi,
        sources: useSources,
      });
      if (n === sequence.current) show(r);
    } catch (e) {
      toast((e as Error).message);
    } finally {
      if (n === sequence.current) wait(false);
    }
    if (preset) {
      order(preset.sort || "相关性");
      since(preset.year || "");
      only(Boolean(preset.open));
      limit(preset.source || "");
    }
  }
  async function saveSearch() {
    if (!q.trim()) return;
    try {
      const item = await api<SavedSearch>("/saved-searches", {
        name: q.trim(),
        query: q.trim(),
        ai,
        sources: chosen,
        sort,
        source,
        year,
        open,
      });
      setSavedSearches((items) => [item, ...items.filter((v) => v.id !== item.id)]);
      toast("已保存搜索条件");
    } catch (e) {
      toast((e as Error).message);
    }
  }
  function runSaved(item: SavedSearch) {
    query(item.query, item);
  }
  async function setStage(p: Paper, stage: Paper["stage"]) {
    await api<Paper>("/papers/" + p.id, { stage }, "PATCH");
    toast("已标记为" + stageLabels[stage]);
  }
  async function task(fn: () => Promise<void>) {
    if (pending) return;
    lock(true);
    try {
      await fn();
      await refresh();
    } catch (e) {
      toast((e as Error).message);
    } finally {
      lock(false);
    }
  }
  function details(p: Work) {
    inspect(p);
    setDetail(null);
    modal("details");
    if (p.id) {
      api<Paper>("/papers/" + p.id)
        .then(setDetail)
        .catch((e) => toast(e.message));
    }
  }
  function openPaper(p: Paper) {
    modal(null);
    location.hash = "paper/" + p.id;
  }
  async function add(p: Work, queued = true, favorite = false) {
    return api<Paper>("/papers/import", { paper: p, queued, favorite });
  }
  function toggle(p: Work, key: "favorite" | "queued") {
    task(async () => {
      const saved = library.find((v) => same(v, p));
      if (saved)
        await api("/papers/" + saved.id, { [key]: !saved[key] }, "PATCH");
      else await add(p, key === "queued", key === "favorite");
      toast(
        saved?.[key]
          ? "已移除"
          : key === "queued"
            ? "已加入阅读队列"
            : "已收藏",
      );
    });
  }
  function view(p: Work) {
    task(async () => {
      let item = library.find((v) => same(v, p));
      if (!item || (!item.pdf && p.pdf && item.status !== "ready"))
        item = await add(p);
      if (item.status === "ready") {
        openPaper(item);
        return;
      }
      if (
        item.pdf &&
        (item.status !== "downloading" ||
          Date.now() / 1000 - item.updated > 360)
      )
        item = await api<Paper>("/papers/" + item.id + "/download", {});
      auto.current = item.id;
      details(item);
    });
  }
  const auto = useRef("");
  useEffect(() => {
    if (
      dialog === "details" &&
      record?.id === auto.current &&
      record?.status === "ready"
    ) {
      auto.current = "";
      openPaper(record);
    }
  }, [record, dialog]);
  function start(p: Work) {
    auto.current = "";
    view(p);
  }
  function toggleCompare(p: Paper) {
    setCompareIds((items) =>
      items.includes(p.id)
        ? items.filter((id) => id !== p.id)
        : items.length >= 8
          ? items
          : [...items, p.id],
    );
  }
  async function compare() {
    if (compareIds.length < 2) return;
    compareController.current?.abort();
    const controller = new AbortController();
    compareController.current = controller;
    setCompareBusy(true);
    setCompareAnswer("");
    setCompareSteps([]);
    try {
      const result = await comparePapers(
        compareIds,
        compareQuestion,
        controller.signal,
        (step) => setCompareSteps((items) => [...items, step]),
        (delta) => setCompareAnswer((value) => value + delta),
      );
      if (result?.answer) setCompareAnswer(result.answer);
    } catch (e) {
      if (!controller.signal.aborted) toast((e as Error).message);
    } finally {
      if (compareController.current === controller) compareController.current = null;
      setCompareBusy(false);
    }
  }
  async function follow(kind: Watch["kind"], value: string) {
    if (!value.trim()) return;
    try {
      const item = await api<Watch>("/watches", { kind, value: value.trim() });
      setWatches((items) => [item, ...items.filter((v) => v.id !== item.id)]);
      toast(kind === "author" ? "已关注作者" : kind === "venue" ? "已关注期刊" : "已关注搜索词");
    } catch (e) {
      toast((e as Error).message);
    }
  }
  async function removeWatch(id: number) {
    try {
      await api("/watches/" + id, undefined, "DELETE");
      setWatches((items) => items.filter((item) => item.id !== id));
    } catch (e) {
      toast((e as Error).message);
    }
  }
  async function skim() {
    if (!record) return;
    setSkimBusy(true);
    try {
      const value = await api<Skim>("/papers/" + record.id + "/skim", { refresh: Boolean(record.skim) });
      setDetail((item) => (item ? { ...item, skim: value } : item));
      setLib((items) => items.map((item) => (item.id === record.id ? { ...item, skim: value } : item)));
      toast("已生成快速扫读");
    } catch (e) {
      toast((e as Error).message);
    } finally {
      setSkimBusy(false);
    }
  }
  async function copyCitation(format: "bibtex" | "ris") {
    if (!record) return;
    setCitationBusy(true);
    try {
      const response = await fetch(`/api/papers/${record.id}/citation?format=${format}`);
      if (!response.ok) throw Error("引用导出失败");
      await navigator.clipboard.writeText(await response.text());
      toast(format === "bibtex" ? "BibTeX 已复制" : "RIS 已复制");
    } catch (e) {
      toast((e as Error).message);
    } finally {
      setCitationBusy(false);
    }
  }
  useEffect(() => {
    if (dialog !== "details" || !record) return;
    setRelationBusy(true);
    Promise.all([
      api<typeof relations>("/papers/" + record.id + "/relations"),
      api<typeof versions>("/papers/" + record.id + "/versions"),
    ])
      .then(([graph, list]) => {
        setRelations(graph);
        setVersions(list);
      })
      .catch(() => {
        setRelations({ nodes: [], edges: [] });
        setVersions([]);
      })
      .finally(() => setRelationBusy(false));
  }, [dialog, record?.id]);
  function importFile(file?: File) {
    if (!file) return;
    task(async () => {
      const data = new FormData();
      data.append("file", file);
      if (dialog === "details" && current) {
        const item = record || (await add(current));
        data.append("paper_id", item.id);
      }
      const p = await api<Paper>("/papers/upload", data);
      openPaper(p);
    });
  }
  function subset(i: number, l: Paper[]) {
    return l.filter(
      (p) =>
        i === 1 ||
        (i === 2 && p.queued && !["done", "archived", "snoozed"].includes(p.stage)) ||
        (i === 3 && p.favorite) ||
        (i === 4 && p.has_notes),
    );
  }
  const recommendations = useRecommendations(active, () => modal("settings"));
  const digest = useDigest();
  const listing = tab
    ? subset(tab, matches || library)
    : result
      ? result.items
          .filter(
            (p) =>
              (!open || p.pdf) &&
              (!source || p.sources.includes(source)) &&
              (!year || (p.year || 0) >= Number(year)),
          )
          .sort((a, b) =>
            sort === "引用量"
              ? (b.citations || 0) - (a.citations || 0)
              : sort === "最新发表"
                ? (b.date || String(b.year || 0)).localeCompare(
                    a.date || String(a.year || 0),
                  )
                : 0,
          )
      : recommendations.items;
  function card(work: Work, i: number) {
    const p = library.find((v) => (work.id ? v.id === work.id : same(v, work))),
      ready = p?.status === "ready",
      loading = p?.status === "downloading";
    return (
      <article className="rowPaper" key={(work.id || work.title) + i}>
        <div className="grow min-w-0">
          <button
            className="paperName"
            onClick={() => (ready ? openPaper(p) : details(work))}
          >
            {work.title}
          </button>
          <div className="authors">{by(work)}</div>
          <div className="meta">
            {work.venue && <b>{work.venue}</b>}
            {!tab && !result && work.date ? (
              <time dateTime={work.date}>{work.date}</time>
            ) : (
              work.year && <span>{work.year}</span>
            )}
            {work.sources.map((s) => (
              <span key={s}>{s}</span>
            ))}
            {work.citations != null && (
              <span>
                <Quote />
                {work.citations.toLocaleString()}
              </span>
            )}
            {(ready || work.pdf) && (
              <span className="pdf">
                <FileText />
                {ready ? "第 " + p.page + " / " + p.count + " 页" : "PDF"}
              </span>
            )}
            {p?.stage && <span className="stageTag">{stageLabels[p.stage]}</span>}
          </div>
          {work.reason && (
            <p className="reason">
              <Sparkles />
              {work.reason}
            </p>
          )}
          {local.trim() && work.search?.snippet && (
            <p className="searchSnippet">
              <Search />
              {work.search.snippet}
            </p>
          )}
          {tab === 4 && (
            <button className="accent small mt-2" onClick={() => openPaper(p!)}>
              查看笔记与高亮 <ChevronRight />
            </button>
          )}
        </div>
        <div className="actions">
          <button
            className={"icon " + (p?.favorite ? "saved" : "")}
            title={p?.favorite ? "取消收藏" : "收藏论文"}
            onClick={() => toggle(work, "favorite")}
          >
            <Bookmark fill={p?.favorite ? "currentColor" : "none"} />
          </button>
          {tab === 1 && p && (
            <button
              className={"icon " + (compareIds.includes(p.id) ? "saved" : "")}
              title={compareIds.includes(p.id) ? "取消比较" : "加入比较"}
              onClick={() => toggleCompare(p)}
            >
              <Network />
            </button>
          )}
          <button
            className={"icon " + (p?.queued ? "saved" : "")}
            title={p?.queued ? "移出阅读队列" : "加入阅读队列"}
            onClick={() => toggle(work, "queued")}
          >
            {p?.queued ? <Check /> : <ListPlus />}
          </button>
          {tab === 1 && p && (
            <button
              className="icon trashPaper"
              title={
                loading && Date.now() / 1000 - p.updated <= 360
                  ? "下载完成后可删除"
                  : "从文献库删除"
              }
              disabled={
                pending || (loading && Date.now() / 1000 - p.updated <= 360)
              }
              onClick={() => {
                inspect(p);
                modal("delete");
              }}
            >
              <Trash2 />
            </button>
          )}
          {!tab && !result && (
            <>
              <button
                className={"icon " + (work.feedback === "read" ? "saved" : "")}
                title="标记已读"
                onClick={() => recommendations.feedback(i, work.feedback === "read" ? "" : "read")}
              >
                <Check />
              </button>
              <button
                className={"icon " + (work.feedback === "like" ? "saved" : "")}
                title="推荐这类论文"
                onClick={() => recommendations.feedback(i, work.feedback === "like" ? "" : "like")}
              >
                <ThumbsUp fill={work.feedback === "like" ? "currentColor" : "none"} />
              </button>
              <button
                className={"icon " + (work.feedback === "dislike" ? "saved" : "")}
                title="减少类似推荐"
                onClick={() => recommendations.feedback(i, work.feedback === "dislike" ? "" : "dislike")}
              >
                <ThumbsDown fill={work.feedback === "dislike" ? "currentColor" : "none"} />
              </button>
            </>
          )}
          <button
            className="btn readBtn"
            disabled={pending || loading}
            onClick={() =>
              ready ? openPaper(p) : work.pdf ? start(work) : details(work)
            }
          >
            {loading ? <LoaderCircle className="spin" /> : <BookOpen />}
            {ready ? "继续阅读" : work.pdf ? "阅读" : "详情"}
          </button>
        </div>
      </article>
    );
  }
  return (
    <div
      className={collapsed ? "shell folded" : "shell"}
      onClick={() => menu && drop(false)}
    >
      {paper ? (
        <Reader
          key={paper.id}
          p={paper}
          providers={providers}
          toast={toast}
          back={() => {
            refresh().catch((e) => toast(e.message));
            jump(tab);
          }}
          settings={() => modal("settings")}
          refresh={refresh}
        />
      ) : (
        <>
          <aside className="rail">
            <button
              className="brand"
              onClick={() => {
                jump(0);
                reset();
              }}
            >
              <Layers3 className="logo" />
              <strong>ResearchBox</strong>
            </button>
            <div className="nav">
              {nav.map((v, i) => {
                const I = icons[i];
                return (
                  <button
                    key={v}
                    title={v}
                    className={tab === i ? "selected" : ""}
                    onClick={() => {
                      jump(i);
                      if (!i) reset();
                    }}
                  >
                    <I />
                    <span>{v}</span>
                    {i === 2 && subset(i, library).length > 0 && (
                      <em>{subset(i, library).length}</em>
                    )}
                  </button>
                );
              })}
            </div>
            <div className="recents">
              <div className="sectionLabel">
                最近搜索
                <button title="搜索历史" onClick={() => modal("history")}>
                  <History />
                </button>
              </div>
              {recent.slice(0, 5).map((s) => (
                <button key={s} onClick={() => query(s)}>
                  <Clock3 />
                  <span>{s}</span>
                </button>
              ))}
              {!recent.length && (
                <span className="emptyHistory">暂无搜索记录</span>
              )}
              {savedSearches.length > 0 && (
                <>
                  <div className="sectionLabel savedSearchLabel">已保存搜索</div>
                  {savedSearches.slice(0, 3).map((item) => (
                    <button key={item.id} onClick={() => runSaved(item)}>
                      <Bookmark />
                      <span>{item.name}</span>
                    </button>
                  ))}
                </>
              )}
            </div>
            <div className="railBottom">
              <button title="数据存储" onClick={() => modal("storage")}>
                <HardDrive />
                <span>数据存储</span>
                <ChevronRight />
              </button>
              <button onClick={() => modal("settings")} title="模型设置">
                <Settings2 />
                <span>模型设置</span>
                <ChevronRight />
              </button>
            </div>
          </aside>
          <main>
            <header className="top">
              <div className="flex items-center gap-4">
                <button
                  className="icon"
                  title="切换侧边栏"
                  onClick={() => fold(!collapsed)}
                >
                  <PanelLeft />
                </button>
                <i />
                {nav[tab]}
              </div>
              <button
                className="btn"
                onClick={() => {
                  edit("");
                  modal("import");
                }}
              >
                <Plus />
                导入论文
              </button>
            </header>
            <div className="content">
              {tab === 0 ? (
                <>
                  <section className={result || busy ? "hero compact" : "hero"}>
                    {!result && !busy && <h1>今天想研究什么？</h1>}
                    <div className="searchBox">
                      <textarea
                        aria-label="论文搜索"
                        rows={1}
                        value={q}
                        maxLength={500}
                        ref={searchRef}
                        onChange={(e) => type(e.target.value)}
                        onKeyDown={(e) => {
                          if (
                            !e.nativeEvent.isComposing &&
                            e.key === "Enter" &&
                            !e.shiftKey
                          ) {
                            e.preventDefault();
                            query();
                          }
                        }}
                        placeholder={
                          ai
                            ? "描述你的研究问题，让 AI 帮你寻找相关论文…"
                            : "搜索论文标题、关键词、作者或 DOI…"
                        }
                      />
                      <div className="searchFoot">
                        <div className="modes">
                          <button
                            className={!ai ? "on" : ""}
                            onClick={() => mode(false)}
                          >
                            <Search />
                            普通搜索
                          </button>
                          <button
                            className={ai ? "on" : ""}
                            onClick={() => mode(true)}
                          >
                            <Sparkles />
                            AI 搜索
                          </button>
                        </div>
                        {ai && (
                          <ModelPicker
                            providers={providers}
                            settings={() => modal("settings")}
                            toast={toast}
                            refresh={refresh}
                          />
                        )}
                        <div
                          className="src"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <button onClick={() => drop(!menu)}>
                            <Database />
                            {chosen.length === 5
                              ? "全部来源"
                              : chosen.length + " 个来源"}
                            <ChevronDown />
                          </button>
                          {menu && (
                            <div className="dropdown">
                              {sources.map((s) => (
                                <label key={s}>
                                  <input
                                    type="checkbox"
                                    checked={chosen.includes(s)}
                                    disabled={
                                      chosen.length === 1 && chosen.includes(s)
                                    }
                                    onChange={() =>
                                      choose(
                                        chosen.includes(s)
                                          ? chosen.filter((c) => c !== s)
                                          : [...chosen, s],
                                      )
                                    }
                                  />
                                  {s}
                                </label>
                              ))}
                              <button onClick={() => choose(sources)}>
                                全选
                              </button>
                            </div>
                          )}
                        </div>
                        <button
                          title="搜索"
                          className="submit"
                          onClick={() =>
                            q.trim() ? query() : searchRef.current?.focus()
                          }
                          disabled={busy}
                        >
                          {busy ? (
                            <LoaderCircle className="spin" />
                          ) : (
                            <ArrowRight />
                          )}
                        </button>
                      </div>
                    </div>
                  </section>
                  {busy ? (
                    <div className="empty">
                      <LoaderCircle className="spin" />
                      {ai
                        ? "正在改写检索词、检索并分析候选论文…"
                        : "正在检索学术数据库…"}
                      <button className="btn" onClick={reset}>
                        取消
                      </button>
                    </div>
                  ) : result ? (
                    <>
                      <div className="sectionTitle">
                        <h2>
                          <button
                            className="icon"
                            title="返回发现"
                            onClick={reset}
                          >
                            <ArrowLeft />
                          </button>
                          搜索结果 <small>{listing.length}</small>
                        </h2>
                        <button className="cycle" onClick={saveSearch}>
                          <Bookmark />
                          保存搜索
                        </button>
                      </div>
                      <div className="filters">
                        <select
                          value={sort}
                          onChange={(e) => order(e.target.value)}
                        >
                          {["相关性", "最新发表", "引用量"].map((v) => (
                            <option key={v}>{v}</option>
                          ))}
                        </select>
                        <select
                          value={source}
                          onChange={(e) => limit(e.target.value)}
                        >
                          <option value="">全部来源</option>
                          {sources.map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                        <input
                          type="number"
                          value={year}
                          min={1000}
                          max={2100}
                          placeholder="起始年份"
                          onChange={(e) => since(e.target.value)}
                        />
                        <label>
                          <input
                            type="checkbox"
                            checked={open}
                            onChange={(e) => only(e.target.checked)}
                          />{" "}
                          有 PDF
                        </label>
                      </div>
                      <p className="hint">
                        检索词 · {result.terms.join(" / ")}
                      </p>
                      {Object.keys(result.warnings).length > 0 && (
                        <p className="warning">
                          {Object.entries(result.warnings)
                            .map(([k, v]) => k + " " + v)
                            .join(" · ")}
                        </p>
                      )}
                    </>
                  ) : (
                    <>
                      {digest.header}
                      {watches.length > 0 && <section className="watchPanel"><div className="sectionTitle"><h3><Bookmark /> 正在关注</h3><small>{watches.length} 项</small></div><div className="watchChips">{watches.map((item) => <span key={item.id}>{item.kind === "author" ? "作者" : item.kind === "venue" ? "期刊" : "搜索"} · {item.value}<button className="icon" title="取消关注" onClick={() => removeWatch(item.id)}><X /></button></span>)}</div></section>}
                      {recommendations.header}
                    </>
                  )}
                </>
              ) : (
                <>
                  <div className="sectionTitle">
                    <h2>
                      {nav[tab]} <small>{listing.length}</small>
                    </h2>
                    <div className="flex gap-2">
                      {tab === 1 && compareIds.length >= 2 && (
                        <button
                          className="btn primary"
                          onClick={() => {
                            setCompareAnswer("");
                            modal("compare");
                          }}
                        >
                          <Network />
                          比较选中论文（{compareIds.length}）
                        </button>
                      )}
                      <div className="exportLinks" aria-label="导出文献库">
                        <a className="cycle" href="/api/export?format=json" download>JSON</a>
                        <a className="cycle" href="/api/export?format=bibtex" download>BibTeX</a>
                        <a className="cycle" href="/api/export?format=ris" download>RIS</a>
                      </div>
                    </div>
                  </div>
                  <label className="localSearch">
                    <Search />
                    <input
                      placeholder="搜索标题、作者、笔记和全文"
                      value={local}
                      onChange={(e) => find(e.target.value)}
                    />
                  </label>
                </>
              )}
              {(tab !== 0 || (!busy && (result || listing.length > 0))) && (
                <div className="papers">
                  {listing.map(card)}
                  {!listing.length && (
                    <div className="empty">
                      <FolderOpen />
                      {tab && !local
                        ? [
                            "",
                            "导入 PDF 或保存搜索结果，开始整理文献",
                            "点击论文旁的列表图标，加入阅读队列",
                            "点击书签图标，收藏感兴趣的论文",
                            "阅读时添加的笔记与高亮会显示在这里",
                          ][tab]
                        : "没有匹配的论文，试试其他关键词或筛选条件"}
                      <button
                        className="btn"
                        onClick={() => {
                          jump(0);
                          reset();
                        }}
                      >
                        发现论文
                        <ArrowRight />
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          </main>
        </>
      )}
      {dialog && (
        <div
          className="overlay"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) modal(null);
          }}
        >
          <section
            role="dialog"
            className={dialog === "settings" ? "modal providerModal" : "modal"}
          >
            <button
              title="关闭"
              className="icon close"
              onClick={() => modal(null)}
            >
              <X />
            </button>
            {dialog === "storage" && <Storage />}
            {dialog === "settings" && (
              <Settings
                providers={providers}
                refresh={refresh}
                storage={() => modal("storage")}
              />
            )}
            {dialog === "delete" && record && (
              <>
                <h2 className="detailTitle">从文献库删除这篇论文？</h2>
                <p className="deleteName">{record.title}</p>
                <p className="deleteInfo">
                  论文将从文献库、收藏和阅读队列中移除，相关笔记、高亮、对话和应用内的
                  PDF 副本会一并删除。原始文件不受影响。此操作无法撤销。
                </p>
                <div className="flex justify-end gap-3 mt-6">
                  <button
                    autoFocus
                    className="btn"
                    disabled={pending}
                    onClick={() => modal(null)}
                  >
                    取消
                  </button>
                  <button
                    className="btn deleteConfirm"
                    disabled={pending}
                    onClick={() =>
                      task(async () => {
                        const response = await api<{ warning?: string }>(
                          "/papers/" + record.id,
                          undefined,
                          "DELETE",
                        );
                        setLib((items) =>
                          items.filter((p) => p.id !== record.id),
                        );
                        setMatches(
                          (items) =>
                            items?.filter((p) => p.id !== record.id) ?? null,
                        );
                        inspect(null);
                        modal(null);
                        toast(response.warning || "已从文献库删除");
                      })
                    }
                  >
                    <Trash2 />
                    确认删除
                  </button>
                </div>
              </>
            )}
            {dialog === "history" && (
              <>
                <h2>搜索历史</h2>
                <div className="history">
                  {recent.map((v) => (
                    <button key={v} onClick={() => query(v)}>
                      <Clock3 />
                      {v}
                    </button>
                  ))}
                  {savedSearches.length > 0 && (
                    <>
                      <h3 className="modalSubhead">已保存搜索</h3>
                      {savedSearches.map((item) => (
                        <div className="savedSearchRow" key={item.id}>
                          <button onClick={() => runSaved(item)}>
                            <Bookmark />
                            {item.name}
                          </button>
                          <button
                            className="icon"
                            title="删除保存的搜索"
                            onClick={async () => {
                              try {
                                await api("/saved-searches/" + item.id, undefined, "DELETE");
                                setSavedSearches((items) => items.filter((v) => v.id !== item.id));
                              } catch (e) {
                                toast((e as Error).message);
                              }
                            }}
                          >
                            <Trash2 />
                          </button>
                        </div>
                      ))}
                    </>
                  )}
                </div>
                {recent.length ? (
                  <button
                    className="btn mt-4"
                    onClick={() => {
                      remember([]);
                      localStorage.removeItem("recent");
                    }}
                  >
                    清空历史
                  </button>
                ) : (
                  <p className="hint">暂无搜索记录</p>
                )}
              </>
            )}
            {dialog === "compare" && (
              <>
                <h2><Network /> 跨论文比较</h2>
                <p className="hint">已选择 {compareIds.length} 篇论文，回答会尽量标注论文编号和页码。</p>
                <textarea
                  className="compareQuestion"
                  value={compareQuestion}
                  onChange={(e) => setCompareQuestion(e.target.value)}
                  placeholder="告诉 AI 你想比较什么…"
                />
                <div className="flex justify-end gap-2 mt-3">
                  <button className="btn" onClick={() => { compareController.current?.abort(); modal(null); }}>关闭</button>
                  {compareBusy ? (
                    <button className="btn" onClick={() => compareController.current?.abort()}>
                      <X /> 停止比较
                    </button>
                  ) : (
                    <button className="btn primary" onClick={compare}>
                      <Sparkles /> 开始比较
                    </button>
                  )}
                </div>
                {compareBusy && compareSteps.length > 0 && (
                  <ol className="compareSteps">
                    {compareSteps.map((step, index) => <li key={index}>{step}</li>)}
                  </ol>
                )}
                {compareAnswer && (
                  <div className="compareAnswer markdown">
                    <Markdown remarkPlugins={[remarkGfm]}>{compareAnswer}</Markdown>
                  </div>
                )}
              </>
            )}
            {dialog === "import" && (
              <>
                <h2>导入论文</h2>
                <button
                  className="drop"
                  disabled={pending}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    importFile(e.dataTransfer.files[0]);
                  }}
                  onClick={() => upload.current?.click()}
                >
                  {pending ? (
                    <LoaderCircle className="spin" />
                  ) : (
                    <UploadCloud />
                  )}
                  <b>{pending ? "正在处理…" : "点击上传或拖入 PDF"}</b>
                  <span>单个文件最大 50 MB</span>
                </button>
                <form
                  className="linkForm"
                  onSubmit={(e) => {
                    e.preventDefault();
                    task(async () => {
                      const p = await api<Paper>("/papers/import", { link });
                      if (p.status === "ready") openPaper(p);
                      else details(p);
                    });
                  }}
                >
                  <input
                    required
                    value={link}
                    onChange={(e) => edit(e.target.value)}
                    placeholder="输入 DOI、arXiv ID、PMID:编号或论文链接"
                  />
                  <button className="btn primary" disabled={pending}>
                    <Link2 />
                    导入
                  </button>
                </form>
              </>
            )}
            {dialog === "details" && current && (
              <>
                <h2 className="detailTitle">{current.title}</h2>
                <p className="hint">{current.authors.join(", ")}</p>
                <p className="hint">
                  {[current.venue, current.year, current.doi || current.arxiv]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <p className="abstract">{current.abstract || "暂无摘要"}</p>
                <div className="detailActions">
                  {current.authors?.[0] && (
                    <button className="chipButton" onClick={() => follow("author", current.authors[0])}>
                      <Bookmark /> 关注首位作者
                    </button>
                  )}
                  {current.venue && (
                    <button className="chipButton" onClick={() => follow("venue", current.venue)}>
                      <Bookmark /> 关注期刊 / 会议
                    </button>
                  )}
                  {record && (
                    <>
                      <button className="chipButton" disabled={citationBusy} onClick={() => copyCitation("bibtex")}>
                        <Copy /> 复制 BibTeX
                      </button>
                      <a className="chipButton" href={`/api/papers/${record.id}/citation?format=ris`} download>
                        <Download /> 下载 RIS
                      </a>
                    </>
                  )}
                </div>
                {(current.skim || record) && (
                  <section className="skimPanel">
                    <div className="sectionTitle"><h3><Sparkles /> 快速扫读</h3><button className="btn" disabled={skimBusy} onClick={skim}>{skimBusy ? <LoaderCircle className="spin" /> : <Sparkles />}{current.skim ? "重新生成" : "生成"}</button></div>
                    {current.skim ? (
                      <div className="skimGrid">
                        {[["一句话总结", current.skim.summary], ["研究问题", current.skim.question], ["方法", current.skim.methods], ["主要发现", current.skim.findings], ["局限", current.skim.limitations]].map(([label, value]) => <div key={label}><b>{label}</b><p>{value || "未知"}</p></div>)}
                        {!!current.skim.pages?.length && <p className="hint">可核对页码 · {current.skim.pages.join(", ")}</p>}
                      </div>
                    ) : <p className="hint">用 AI 提取论文的研究问题、方法、发现和局限。</p>}
                  </section>
                )}
                {current.links && (current.links.code.length || current.links.datasets.length || current.links.other.length) > 0 && (
                  <section className="detailLinks"><h3><Link2 /> 检测到的资源链接</h3>{[{ label: "代码", urls: current.links.code }, { label: "数据集", urls: current.links.datasets }, { label: "其他", urls: current.links.other }].map(({ label, urls }) => urls.length ? <div key={label}><b>{label}</b>{urls.map((url) => <a key={url} href={url} target="_blank" rel="noreferrer">{url}<ArrowUpRight /></a>)}</div> : null)}</section>
                )}
                <section className="relationPanel"><div className="sectionTitle"><h3><Network /> 论文关系</h3>{relationBusy && <LoaderCircle className="spin" />}</div>{relations?.nodes.length ? <div className="relationGraph"><div className="relationCenter"><Network /><b>{current.title}</b><small>当前论文</small></div><div className="relationNodes">{relations.nodes.map((node) => <a className="relationNode" key={node.key} href={node.url || "#"} target={node.url ? "_blank" : undefined} rel="noreferrer"><GitBranch />{node.title}<small>{node.year || ""} · {relations.edges.find((edge) => edge.key === node.key)?.relation || "相关"}</small></a>)}</div></div> : !relationBusy && <p className="hint">暂时没有可用的关联论文。</p>}</section>
                {versions.length > 0 && <section className="versionPanel"><h3><History /> arXiv 版本</h3>{versions.map((version) => <a key={version.version} href={version.url} target="_blank" rel="noreferrer">v{version.version} · {version.date || ""}<ArrowUpRight /></a>)}</section>}
                {current.url && (
                  <a
                    target="_blank"
                    rel="noreferrer"
                    className="accent"
                    href={current.url}
                  >
                    访问原文
                    <ArrowUpRight />
                  </a>
                )}
                {record?.status === "downloading" &&
                  Date.now() / 1000 - Number(record.updated) > 360 && (
                    <button className="btn" onClick={() => start(record)}>
                      下载超时，重试
                    </button>
                  )}
                {record?.error && <p className="warning">{record.error}</p>}
                {!current.pdf && record?.status !== "ready" && (
                  <p className="hint">未找到公开 PDF，可以上传你已有的全文。</p>
                )}
                <div className="flex gap-2 flex-wrap mt-5">
                  <button
                    className="btn"
                    onClick={() => toggle(current, "favorite")}
                  >
                    <Bookmark />
                    {record?.favorite ? "取消收藏" : "收藏"}
                  </button>
                  {record && (
                    <div className="stageActions" aria-label="阅读状态">
                      {(["inbox", "reading", "done", "snoozed", "archived"] as const).map((stage) => (
                        <button
                          key={stage}
                          className={record.stage === stage ? "on" : ""}
                          onClick={() =>
                            task(async () => {
                              await setStage(record, stage);
                            })
                          }
                        >
                          {stageLabels[stage]}
                        </button>
                      ))}
                    </div>
                  )}
                  <button
                    className="btn"
                    onClick={() => toggle(current, "queued")}
                  >
                    {record?.queued ? "移出队列" : "加入阅读队列"}
                  </button>
                  {record?.status !== "ready" && (
                    <button
                      className="btn"
                      disabled={pending}
                      onClick={() => upload.current?.click()}
                    >
                      <FileUp />
                      上传 PDF
                    </button>
                  )}
                  {(current.pdf || record?.status === "ready") && (
                    <button
                      className="btn primary"
                      disabled={pending || record?.status === "downloading"}
                      onClick={() => start(current)}
                    >
                      {record?.status === "downloading" ? (
                        <>
                          <LoaderCircle className="spin" />
                          下载中…
                        </>
                      ) : record?.status === "ready" ? (
                        "打开阅读器"
                      ) : record?.status === "failed" ? (
                        "重新下载"
                      ) : (
                        "下载并阅读"
                      )}
                    </button>
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      )}
      <input
        hidden
        type="file"
        ref={upload}
        accept="application/pdf,.pdf"
        onChange={(e) => {
          importFile(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      {msg && (
        <div className="toast" role="status">
          {msg}
        </div>
      )}
    </div>
  );
}
