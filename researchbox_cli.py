#!/usr/bin/env python3
"""Command line client for a running ResearchBox instance.

The CLI intentionally talks to the HTTP API instead of importing the backend.
That keeps it useful to local scripts, containers, and external agents.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx

DEFAULT_URL = "http://127.0.0.1:8765"
DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=30.0)
READ_TIMEOUT = httpx.Timeout(connect=10.0, read=660.0, write=30.0, pool=30.0)


def default_conversation() -> str:
    return os.getenv("RESEARCHBOX_CONVERSATION") or os.getenv("RESEARCHBOX_AGENT_ID") or "legacy"


class CliError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class ApiClient:
    def __init__(self, base_url: str):
        base_url = base_url.strip().rstrip("/")
        base_url = base_url.removesuffix("/api")
        self.base_url = base_url or DEFAULT_URL
        self.client = httpx.Client(
            headers={"Accept": "application/json"},
            follow_redirects=True,
        )

    def close(self):
        self.client.close()

    def url(self, path: str) -> str:
        path = path.strip()
        if path == "/api" or path.startswith("/api/"):
            return self.base_url + path
        return self.base_url + "/api/" + path.lstrip("/")

    @staticmethod
    def error(response: httpx.Response) -> CliError:
        try:
            data = response.json()
            detail = data.get("detail") if isinstance(data, dict) else None
        except ValueError:
            detail = None
        return CliError(
            str(detail or response.text or f"请求失败（HTTP {response.status_code}）"),
            response.status_code,
        )

    def request(self, method: str, path: str, *, timeout=DEFAULT_TIMEOUT, **kwargs):
        try:
            response = self.client.request(method, self.url(path), timeout=timeout, **kwargs)
        except httpx.HTTPError as exc:
            raise CliError(f"无法连接 ResearchBox：{exc}") from exc
        if response.status_code >= 400:
            raise self.error(response)
        return response

    def json(self, method: str, path: str, **kwargs) -> Any:
        response = self.request(method, path, **kwargs)
        try:
            return response.json()
        except ValueError as exc:
            raise CliError("服务返回的不是 JSON") from exc

    def stream_read(self, path: str, body: dict[str, Any]) -> Iterable[dict[str, Any]]:
        try:
            response = self.client.stream(
                "POST",
                self.url(path),
                json=body,
                timeout=READ_TIMEOUT,
            )
            with response as stream:
                if stream.status_code >= 400:
                    raise self.error(stream)
                for line in stream.iter_lines():
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise CliError("阅读服务返回了无效的事件") from exc
                    if isinstance(event, dict):
                        yield event
        except CliError:
            raise
        except httpx.HTTPError as exc:
            raise CliError(f"阅读请求失败：{exc}") from exc


def dump(value: Any):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def compact(value: Any):
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def parse_bool(value: str) -> bool:
    lowered = value.lower()
    if lowered in {"1", "true", "yes", "y", "是"}:
        return True
    if lowered in {"0", "false", "no", "n", "否"}:
        return False
    raise argparse.ArgumentTypeError("需要 true 或 false")


def comma_values(values: list[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        result.extend(item.strip() for item in value.split(",") if item.strip())
    return result


def add_common(parser: argparse.ArgumentParser):
    parser.add_argument(
        "--url",
        default=os.getenv("RESEARCHBOX_URL", DEFAULT_URL),
        help="ResearchBox 地址，默认读取 RESEARCHBOX_URL",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出紧凑 JSON，方便 agent 解析",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="researchbox-cli",
        description="让脚本和 agent 使用 ResearchBox 论文库与 AI 阅读能力",
    )
    add_common(parser)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("health", help="检查服务是否可用")

    search = commands.add_parser("search", help="搜索论文")
    search.add_argument("query")
    search.add_argument("--source", action="append", dest="sources", help="限定来源，可重复")
    search.add_argument("--ai", action="store_true", help="让 AI 扩展查询并解释结果")

    papers = commands.add_parser("papers", help="管理文献库")
    paper_commands = papers.add_subparsers(dest="papers_command", required=True)
    listing = paper_commands.add_parser("list", help="列出文献")
    listing.add_argument("--query", default="")
    listing.add_argument("--collection", default="")
    listing.add_argument("--tag", default="")
    listing.add_argument("--stage", default="")
    listing.add_argument("--favorite", type=parse_bool, default=None, metavar="BOOL")
    show = paper_commands.add_parser("show", help="查看文献详情")
    show.add_argument("paper_id")
    text = paper_commands.add_parser("text", help="读取论文纯文本页")
    text.add_argument("paper_id")
    text.add_argument("--page", type=int, action="append", help="只返回指定页，可重复")
    citation = paper_commands.add_parser("citation", help="导出单篇论文引用")
    citation.add_argument("paper_id")
    citation.add_argument("--format", choices=("bibtex", "ris", "json"), default="bibtex")
    add = paper_commands.add_parser("import", help="通过 DOI、来源编号或链接加入文献库")
    add.add_argument("link")
    add.add_argument("--favorite", action="store_true")
    add.add_argument("--no-queue", action="store_true", help="不自动排队下载全文")
    add.add_argument("--tag", action="append", dest="tags")
    add.add_argument("--collection", action="append", dest="collections")
    upload = paper_commands.add_parser("upload", help="上传本地 PDF")
    upload.add_argument("path", type=Path)
    upload.add_argument("--paper-id", default="")
    download = paper_commands.add_parser("download", help="请求后台下载公开 PDF")
    download.add_argument("paper_id")
    ocr = paper_commands.add_parser("ocr", help="本地 Tesseract 识别无文字层的 PDF 页面")
    ocr.add_argument("paper_id")
    actions = ocr.add_mutually_exclusive_group()
    actions.add_argument("--status", action="store_true", help="查看进度与已识别页码")
    actions.add_argument("--stop", action="store_true", help="当前页完成后停止")
    ocr.add_argument("--install", action="store_true", help="按需下载官方中英文语言包")
    ocr.add_argument("--retry-empty", action="store_true", help="同时重试未识别出文字的空页")
    pdf = paper_commands.add_parser("pdf", help="保存已存在的 PDF 到本地文件")
    pdf.add_argument("paper_id")
    pdf.add_argument("output", type=Path)
    remove = paper_commands.add_parser("delete", help="从文献库删除论文")
    remove.add_argument("paper_id")

    compare = commands.add_parser("compare", help="比较多篇已导入论文")
    compare.add_argument("paper_ids", nargs="+", metavar="PAPER_ID")
    compare.add_argument("--question", default="")
    compare.add_argument("--stream", action="store_true", help="流式输出比较过程")

    read = commands.add_parser("read", help="流式 AI 阅读论文")
    read.add_argument("paper_id")
    read.add_argument("question")
    read.add_argument("--page", type=int, default=1)
    read.add_argument("--selection", default="")
    read.add_argument("--conversation", default=default_conversation(), dest="conversation_id")
    read.add_argument("--events", action="store_true", help="输出完整 NDJSON 事件流")

    chat = commands.add_parser("chat", help="调用非流式论文问答接口")
    chat.add_argument("paper_id")
    chat.add_argument("question")
    chat.add_argument("--page", type=int, default=1)
    chat.add_argument("--selection", default="")
    chat.add_argument("--conversation", default=default_conversation(), dest="conversation_id")

    conversations = commands.add_parser("conversations", help="管理论文 AI 会话")
    conversation_commands = conversations.add_subparsers(dest="conversations_command", required=True)
    conversation_list = conversation_commands.add_parser("list")
    conversation_list.add_argument("paper_id")
    conversation_history = conversation_commands.add_parser("history")
    conversation_history.add_argument("paper_id")
    conversation_delete = conversation_commands.add_parser("delete")
    conversation_delete.add_argument("paper_id")
    conversation_delete.add_argument("conversation_id")

    notes = commands.add_parser("notes", help="读写论文级笔记")
    note_commands = notes.add_subparsers(dest="notes_command", required=True)
    note_get = note_commands.add_parser("get")
    note_get.add_argument("paper_id")
    note_set = note_commands.add_parser("set")
    note_set.add_argument("paper_id")
    note_set.add_argument("--text")
    note_set.add_argument("--file", type=Path)

    recommend = commands.add_parser("recommend", help="根据研究情况检索最新论文")
    recommend.add_argument("profile")
    recommend.add_argument("--days", type=int, choices=(7, 30, 90), default=30)

    providers = commands.add_parser("providers", help="查看和切换模型厂商")
    provider_commands = providers.add_subparsers(dest="providers_command", required=True)
    provider_commands.add_parser("list")
    activate = provider_commands.add_parser("activate")
    activate.add_argument("provider_id")
    activate.add_argument("--model", default="")

    export = commands.add_parser("export", help="导出全部文献")
    export.add_argument("--format", choices=("json", "bibtex", "ris"), default="json")

    api = commands.add_parser("api", help="直接调用任意 ResearchBox API，覆盖所有未封装操作")
    api.add_argument("method", choices=("GET", "POST", "PATCH", "DELETE"))
    api.add_argument("path", help="例如 papers/PAPER_ID/highlights")
    api.add_argument("--body", help="JSON 请求体")
    api.add_argument("--body-file", type=Path, help="从文件读取 JSON 请求体")
    api.add_argument("--query", action="append", help="查询参数 key=value，可重复")
    api.add_argument("--output", type=Path, help="将二进制或原始响应保存到文件")
    api.add_argument("--raw", action="store_true", help="按原始文本输出响应")

    return parser


def paper_body(args) -> dict[str, Any]:
    return {
        "question": args.question,
        "page": args.page,
        "selection": args.selection,
        "conversation_id": args.conversation_id,
    }


def run(args) -> Any:
    client = ApiClient(args.url)
    try:
        if args.command == "health":
            result = client.json("GET", "health")
            return {**result, "url": client.base_url}
        if args.command == "search":
            return client.json("POST", "search", json={"q": args.query, "sources": args.sources or [], "ai": args.ai})
        if args.command == "papers":
            if args.papers_command == "list":
                params = {
                    key: value
                    for key, value in {
                        "q": args.query,
                        "collection": args.collection,
                        "tag": args.tag,
                        "stage": args.stage,
                        "favorite": args.favorite,
                    }.items()
                    if value not in ("", None)
                }
                return client.json("GET", "papers", params=params)
            if args.papers_command == "show":
                return client.json("GET", f"papers/{args.paper_id}")
            if args.papers_command == "text":
                pages = client.json("GET", f"papers/{args.paper_id}/text")
                if args.page:
                    return {str(page): pages[page - 1] for page in args.page if 1 <= page <= len(pages)}
                return pages
            if args.papers_command == "citation":
                response = client.request("GET", f"papers/{args.paper_id}/citation", params={"format": args.format})
                return response.json() if args.format == "json" else response.text
            if args.papers_command == "import":
                return client.json(
                    "POST",
                    "papers/import",
                    json={
                        "link": args.link,
                        "favorite": args.favorite,
                        "queued": not args.no_queue,
                        "tags": comma_values(args.tags),
                        "collections": comma_values(args.collections),
                    },
                )
            if args.papers_command == "upload":
                if not args.path.is_file():
                    raise CliError(f"文件不存在：{args.path}")
                with args.path.open("rb") as handle:
                    return client.json(
                        "POST",
                        "papers/upload",
                        files={"file": (args.path.name, handle, "application/pdf")},
                        data={"paper_id": args.paper_id},
                    )
            if args.papers_command == "download":
                return client.json("POST", f"papers/{args.paper_id}/download")
            if args.papers_command == "ocr":
                path = f"papers/{args.paper_id}/ocr"
                if args.status or args.stop:
                    return client.json("DELETE" if args.stop else "GET", path)
                return client.json("POST", path, json={"install": args.install, "retry_empty": args.retry_empty})
            if args.papers_command == "pdf":
                response = client.request("GET", f"papers/{args.paper_id}/document")
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_bytes(response.content)
                return {"paper_id": args.paper_id, "path": str(args.output), "bytes": len(response.content)}
            if args.papers_command == "delete":
                return client.json("DELETE", f"papers/{args.paper_id}")
        if args.command == "read":
            final: dict[str, Any] | None = None
            answer_parts: list[str] = []
            for event in client.stream_read(f"papers/{args.paper_id}/agent", paper_body(args)):
                if args.events:
                    print(json.dumps(event, ensure_ascii=False), flush=True)
                if event.get("error"):
                    raise CliError(str(event["error"]))
                if event.get("delta"):
                    answer_parts.append(str(event["delta"]))
                    if not args.events and not args.json:
                        print(event["delta"], end="", flush=True)
                if event.get("message"):
                    final = event["message"]
            if final is None:
                raise CliError("阅读服务没有返回最终消息")
            if not args.events:
                if not args.json:
                    print()
                else:
                    return final
            return None
        if args.command == "chat":
            return client.json("POST", f"papers/{args.paper_id}/chat", json=paper_body(args), timeout=READ_TIMEOUT)
        if args.command == "compare":
            body = {"ids": args.paper_ids}
            if args.question:
                body["question"] = args.question
            if args.stream:
                final = None
                for event in client.stream_read("papers/compare/stream", body):
                    if event.get("error"):
                        raise CliError(str(event["error"]))
                    if event.get("step") and not args.json:
                        print(f"\n[{event['step']}]", flush=True)
                    if event.get("delta") and not args.json:
                        print(event["delta"], end="", flush=True)
                    if event.get("message"):
                        final = event["message"]
                if not args.json:
                    print()
                return final if args.json else None
            return client.json("POST", "papers/compare", json=body, timeout=READ_TIMEOUT)
        if args.command == "conversations":
            path = f"papers/{args.paper_id}"
            if args.conversations_command == "list":
                return client.json("GET", path + "/conversation-list")
            if args.conversations_command == "history":
                return client.json("GET", path + "/conversations")
            return client.json("DELETE", path + "/conversations/" + args.conversation_id)
        if args.command == "notes":
            paper = client.json("GET", f"papers/{args.paper_id}")
            if args.notes_command == "get":
                return {"paper_id": args.paper_id, "notes": paper.get("notes", "")}
            if args.text is not None and args.file:
                raise CliError("--text 和 --file 只能选一个")
            if args.file:
                text = args.file.read_text(encoding="utf-8")
            elif args.text is not None:
                text = args.text
            else:
                raise CliError("请提供 --text 或 --file")
            return client.json("POST", f"papers/{args.paper_id}/notes", json={"notes": text})
        if args.command == "recommend":
            return client.json("POST", "recommendations", json={"profile": args.profile, "days": args.days}, timeout=READ_TIMEOUT)
        if args.command == "providers":
            if args.providers_command == "list":
                return client.json("GET", "providers")
            request = {"json": {"model": args.model}} if args.model else {}
            return client.json("POST", f"providers/{args.provider_id}/activate", **request)
        if args.command == "export":
            response = client.request("GET", "export", params={"format": args.format})
            return response.json() if args.format == "json" else response.text
        if args.command == "api":
            if args.body is not None and args.body_file:
                raise CliError("--body 和 --body-file 只能选一个")
            body = None
            if args.body_file:
                body = json.loads(args.body_file.read_text(encoding="utf-8"))
            elif args.body is not None:
                body = json.loads(args.body)
            query = {}
            for item in args.query or []:
                if "=" not in item:
                    raise CliError("查询参数需要使用 key=value 格式")
                key, value = item.split("=", 1)
                query[key] = value
            request = {"params": query} if query else {}
            if body is not None:
                request["json"] = body
            response = client.request(args.method, args.path, **request)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_bytes(response.content)
                return {"ok": True, "path": str(args.output), "bytes": len(response.content)}
            if args.raw:
                return response.text
            try:
                return response.json()
            except ValueError:
                return response.text
        raise CliError("未知命令")
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(normalize_global_options(sys.argv[1:] if argv is None else argv))
    try:
        result = run(args)
        if result is not None:
            if args.json:
                compact(result)
            elif isinstance(result, str):
                print(result, end="" if result.endswith("\n") else "\n")
            else:
                dump(result)
        return 0
    except CliError as exc:
        if args.json:
            compact({"ok": False, "error": str(exc), "status": exc.status})
        else:
            print(f"researchbox-cli: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        if args.json:
            compact({"ok": False, "error": str(exc)})
        else:
            print(f"researchbox-cli: {exc}", file=sys.stderr)
        return 1


def normalize_global_options(argv: list[str]) -> list[str]:
    """Allow --json and --url after a subcommand, which is friendlier for agents."""
    values = list(argv)
    global_options: list[str] = []
    remaining: list[str] = []
    index = 0
    while index < len(values):
        value = values[index]
        if value == "--json":
            global_options.append(value)
        elif value == "--url":
            if index + 1 >= len(values):
                remaining.append(value)
            else:
                global_options.extend((value, values[index + 1]))
                index += 1
        elif value.startswith("--url="):
            global_options.append(value)
        else:
            remaining.append(value)
        index += 1
    return global_options + remaining
if __name__ == "__main__":
    raise SystemExit(main())
