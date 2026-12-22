import { useEffect, useState } from "react";
import { CalendarDays, LoaderCircle, RefreshCw, Sparkles } from "lucide-react";
import { api, Digest, Work } from "./lib";

function authorLine(p: Work) {
  return p.authors?.slice(0, 2).join(", ") || "作者信息待补充";
}

export function useDigest() {
  const [feed, setFeed] = useState<Digest | null>(null);
  const [working, setWorking] = useState(false);
  const [days, setDays] = useState<7 | 30>(7);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Digest | null>("/digest")
      .then(setFeed)
      .catch((e) => setError(e.message));
  }, []);

  async function generate() {
    setWorking(true);
    setError("");
    try {
      setFeed(await api<Digest>("/digest", { days }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setWorking(false);
    }
  }

  const header = (
    <section className="digestPanel" aria-label="研究简报" aria-busy={working}>
      <div className="sectionTitle digestTitle">
        <h2>
          <CalendarDays /> 研究简报 {feed && <small>{feed.items.length}</small>}
        </h2>
        <div className="digestTools">
          <button className={days === 7 ? "on" : ""} onClick={() => setDays(7)}>
            近 7 天
          </button>
          <button className={days === 30 ? "on" : ""} onClick={() => setDays(30)}>
            近 30 天
          </button>
          <button className="btn" disabled={working} onClick={generate}>
            {working ? <LoaderCircle className="spin" /> : <RefreshCw />}
            {working ? "正在生成" : "生成简报"}
          </button>
        </div>
      </div>
      {error && <p className="warning">{error}</p>}
      {!feed && !error && (
        <p className="hint">从已保存搜索和关注项中整理近期论文。</p>
      )}
      {feed && (
        <>
          {feed.summary && (
            <p className="digestSummary">
              <Sparkles /> {feed.summary}
            </p>
          )}
          <p className="hint">
            {feed.start} 至 {feed.end} · 更新于 {new Date(feed.updated * 1000).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })}
          </p>
          <div className="digestItems">
            {feed.items.slice(0, 5).map((paper) => (
              <div className="digestItem" key={(paper.doi || paper.arxiv || paper.title) + paper.date}>
                <b>{paper.title}</b>
                <span>{authorLine(paper)} · {paper.date || paper.year || ""}</span>
              </div>
            ))}
          </div>
          {!feed.items.length && <p className="hint">这段时间没有找到新的论文。</p>}
        </>
      )}
    </section>
  );

  return { header, feed };
}
