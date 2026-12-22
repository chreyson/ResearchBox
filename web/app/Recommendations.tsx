import { useEffect, useState } from "react";
import {
  Pencil,
  Sparkles,
  LoaderCircle,
  RefreshCw,
  Settings2,
} from "lucide-react";
import { api, Result, Provider } from "./lib";

type Feed = Result & {
  profile: string;
  days: number;
  updated: number;
  start: string;
  end: string;
};

export function useRecommendations(
  active: Provider | undefined,
  settings: () => void,
) {
  const [feed, setFeed] = useState<Feed | null>(null);
  const [editing, edit] = useState(false);
  const [profile, describe] = useState("");
  const [days, period] = useState(30);
  const [loading, load] = useState(true);
  const [working, wait] = useState(false);
  const [error, warn] = useState("");

  useEffect(() => {
    let stale = false;
    api<Feed | null>("/recommendations")
      .then((saved) => {
        if (!stale) setFeed(saved);
      })
      .catch((e) => {
        if (!stale) warn(e.message);
      })
      .finally(() => {
        if (!stale) load(false);
      });
    return () => {
      stale = true;
    };
  }, []);

  const form = !feed || editing;
  async function generate() {
    if (working || loading) return;
    if (!active) return settings();
    const request = form
      ? { profile: profile.trim(), days }
      : { profile: feed.profile, days: feed.days };
    if (!request.profile) return;
    wait(true);
    warn("");
    try {
      const result = await api<Feed>("/recommendations", request);
      setFeed(result);
      edit(false);
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }

  async function feedback(index: number, value: "" | "like" | "dislike" | "read") {
    if (!feed) return;
    try {
      const result = await api<Feed>("/recommendations/feedback", { index, value }, "PATCH");
      setFeed(result);
    } catch (e) {
      warn((e as Error).message);
    }
  }

  const header = (
    <section aria-label="精选论文" aria-busy={working || loading}>
      <div className="sectionTitle feedTitle">
        <h2>精选论文{feed && <small>{feed.items.length}</small>}</h2>
        {feed && !editing && (
          <>
            <button
              className="cycle"
              disabled={working}
              onClick={() => {
                describe(feed.profile);
                period(feed.days);
                warn("");
                edit(true);
              }}
            >
              <Pencil />
              编辑研究情况
            </button>
            <button className="btn" disabled={working} onClick={generate}>
              {working ? (
                <LoaderCircle className="spin" />
              ) : active ? (
                <RefreshCw />
              ) : (
                <Settings2 />
              )}
              {working ? "正在更新" : active ? "更新推荐" : "配置模型"}
            </button>
          </>
        )}
      </div>
      {loading ? (
        <p className="hint">正在读取推荐…</p>
      ) : (
        form && (
          <div className="profilePanel">
            <div className="profileIntro">
              <span>
                <Sparkles />
              </span>
              <div>
                <label htmlFor="research">说说你的研究情况</label>
                <p>
                  介绍你的研究方向、当前进展和想解决的问题，AI
                  会从多个学术数据库中筛选近期论文。
                </p>
              </div>
            </div>
            <div className="profileInput">
              <textarea
                id="research"
                value={profile}
                maxLength={2000}
                rows={3}
                disabled={working}
                onChange={(e) => describe(e.target.value)}
                placeholder="例如，我是做城市规划的研一学生，正在研究街道绿化对夏季热环境的影响。想找结合遥感和实地测温的论文，优先看有公开数据的研究。"
              />
              <div className="profileTools">
                <div className="topics" role="group" aria-label="发表时间">
                  {[7, 30, 90].map((d) => (
                    <button
                      key={d}
                      className={days === d ? "on" : ""}
                      aria-pressed={days === d}
                      disabled={working}
                      onClick={() => period(d)}
                    >
                      近 {d} 天
                    </button>
                  ))}
                </div>
                {feed && (
                  <button
                    className="btn"
                    disabled={working}
                    onClick={() => {
                      edit(false);
                      warn("");
                    }}
                  >
                    取消
                  </button>
                )}
                <button
                  className="btn primary"
                  disabled={working || (!!active && !profile.trim())}
                  onClick={generate}
                >
                  {working ? (
                    <LoaderCircle className="spin" />
                  ) : active ? (
                    <Sparkles />
                  ) : (
                    <Settings2 />
                  )}
                  {working ? "正在检索" : active ? "生成推荐" : "配置模型"}
                </button>
              </div>
            </div>
            <p className="hint">
              生成时，研究描述会发送给
              {active
                ? "当前模型（" + active.name + " · " + active.model + "）"
                : "你配置的模型"}
              ，检索词会发送给学术数据库。请勿填写个人敏感信息。
            </p>
          </div>
        )
      )}
      {working && (
        <p role="status" className="hint">
          AI 正在提取关键词、检索论文并筛选相关研究…
        </p>
      )}
      {error && (
        <p role="alert" className="warning">
          {error}
          {feed && " 已保留上次的推荐。"}
        </p>
      )}
      {feed && (
        <div className="feedInfo">
          <p className="hint">
            {editing || working ? "上次推荐 · " : ""}
            {feed.start} 至 {feed.end} 发表 · 按发表时间排序 · 更新于{" "}
            {new Date(feed.updated * 1000).toLocaleString("zh-CN", {
              month: "numeric",
              day: "numeric",
              hour: "2-digit",
              minute: "2-digit",
            })}
          </p>
          <p className="hint">检索词 · {feed.terms.join(" / ")}</p>
          {Object.keys(feed.warnings).length > 0 && (
            <p className="warning">
              部分请求未完成 ·{" "}
              {Object.entries(feed.warnings)
                .map(([s, w]) => s + " " + w)
                .join(" · ")}
            </p>
          )}
        </div>
      )}
    </section>
  );
  return { header, items: feed?.items || [], feedback };
}
