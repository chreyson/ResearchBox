import { useState, useEffect } from "react";
import { FolderOpen, HardDrive, LoaderCircle } from "lucide-react";
import { api } from "./lib";
type Location = { path: string; editable: boolean };
export default function Storage() {
  const [location, show] = useState<Location | null>(null),
    [target, select] = useState(""),
    [pending, wait] = useState(""),
    [status, tell] = useState(""),
    [error, warn] = useState("");
  useEffect(() => {
    api<Location>("/storage")
      .then(show)
      .catch((e) => warn(e.message));
  }, []);
  async function change(browse = false) {
    const path = target.trim();
    if (
      !browse &&
      !confirm(
        "复制文献库、PDF、笔记、对话和模型配置到以下目录并切换？原目录会保留备份。\n\n" +
          path,
      )
    )
      return;
    wait(browse ? "browse" : "save");
    warn("");
    tell("");
    try {
      if (browse) {
        const result = await api<{ path: string }>("/storage/browse", {});
        if (result.path) select(result.path);
      } else {
        show(await api<Location>("/storage", { path }));
        select("");
        tell("已切换到新目录，原目录保留为备份。");
      }
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait("");
    }
  }
  return (
    <div className="storage">
      <h2>
        <HardDrive />
        数据存储
      </h2>
      <p className="hint">当前存储位置</p>
      <div className="storagePath">{location?.path || "读取中…"}</div>
      {location?.editable ? (
        <fieldset disabled={!!pending}>
          <label htmlFor="storage">新存储位置</label>
          <div className="flex gap-2 mt-2">
            <input
              id="storage"
              value={target}
              onChange={(e) => select(e.target.value)}
              placeholder="输入本机绝对路径，或选择空文件夹"
            />
            <button className="btn" onClick={() => change(true)}>
              <FolderOpen />
              {pending === "browse" ? "选择中…" : "浏览"}
            </button>
          </div>
          <p className="hint">
            将复制数据库、PDF、笔记、对话、研究偏好和模型配置，包括本地密钥文件。请使用仅自己可访问的文件夹。校验成功后立即切换，原目录保留为备份。
          </p>
          <div className="flex justify-end mt-5">
            <button
              className="btn primary"
              disabled={!target.trim() || target.trim() === location.path}
              onClick={() => change()}
            >
              {pending === "save" && <LoaderCircle className="spin" />}
              {pending === "save" ? "正在复制和校验…" : "复制并切换"}
            </button>
          </div>
        </fieldset>
      ) : (
        location && (
          <p className="hint">
            当前部署由服务器管理存储位置。Docker 部署请在宿主机配置数据卷。
          </p>
        )
      )}
      {status && (
        <p role="status" className="hint">
          {status}
        </p>
      )}
      {error && (
        <p role="alert" className="warning">
          {error}
        </p>
      )}
    </div>
  );
}
