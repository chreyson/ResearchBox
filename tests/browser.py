"""Run with python -m tests.browser after building the web bundle."""

import json
import os
import socket
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import uvicorn
from playwright.sync_api import expect, sync_playwright


class MockChat(BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.path == "/v1/models"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"mock"},{"id":"second"}]}')

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if payload.get("stream"):
            print("MOCK STREAM", flush=True)
        prompt = payload["messages"][0]["content"]
        if "研究情况如下" in prompt:
            assert "卫星影像" in prompt
            answer = '["urban heat island"]'
        elif "候选：" in prompt:
            assert "Urban heat" in prompt
            answer = '[[0,"该研究利用卫星影像估算城市绿地降温效果，适合参考其数据处理方法。"]]'
        else:
            assert payload["model"] == ("second" if "Reply OK" in prompt else "mock")
            assert "Green is visible" in prompt or "Reply OK" in prompt
            if "Green is visible" in prompt:
                time.sleep(1.1)
            answer = "The second page has the evidence [p.2]."
        if payload.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for piece in (answer[:5], answer[5:]):
                chunk = json.dumps(
                    {"choices": [{"delta": {"content": piece}}]}
                ).encode()
                self.wfile.write(b"data: " + chunk + b"\n\n")
                self.wfile.flush()
                time.sleep(1.0)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return
        data = json.dumps({"choices": [{"message": {"content": answer}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


def exercise(url, model_url, data, target):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            channel=os.getenv("BROWSER_CHANNEL", "chrome") or None, headless=True
        )
        page = browser.new_page(viewport={"width": 1350, "height": 900})
        page.set_default_timeout(9000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        profile = page.get_by_label("说说你的研究情况")
        profile.wait_for()
        expect(page.locator(".rowPaper")).to_have_count(0)
        if os.getenv("UI_PREVIEW"):
            page.screenshot(path="tmp/profile.png")
        profile.fill("我研究如何使用卫星影像分析城市热岛")
        page.get_by_role("region", name="研究简报").get_by_role(
            "button", name="近 7 天"
        ).click()
        page.get_by_text("配置模型", exact=True).click()
        page.get_by_label("厂商名称").fill("研究网关")
        page.locator("input[type=url]").fill(model_url)
        page.get_by_text("保存厂商并添加模型").click()
        expect(page.locator(".providerModal input[type=number]")).to_have_count(0)
        page.get_by_label("模型名称", exact=True).fill("mock")
        page.get_by_text("保存模型", exact=True).click()
        page.get_by_role("button", name="添加模型", exact=True).click()
        page.get_by_text("获取模型列表").click()
        page.get_by_label("可用模型").select_option("second")
        page.get_by_text("保存模型", exact=True).click()
        page.get_by_title("测试 second").click()
        page.get_by_text("连接成功", exact=False).wait_for()
        expect(page.locator(".modelRow").first).to_contain_text("使用中")
        page.locator(".modelRow").last.get_by_text("启用", exact=True).click()
        expect(page.locator(".modelRow").last).to_contain_text("使用中")
        page.get_by_role("button", name="添加厂商", exact=True).click()
        page.get_by_label("厂商名称").fill("本地推理")
        page.locator("input[type=url]").fill(model_url)
        page.get_by_text("保存厂商并添加模型").click()
        expect(page.locator(".providerModal input[type=number]")).to_have_count(0)
        page.get_by_label("模型名称", exact=True).fill("mock")
        page.get_by_text("保存模型", exact=True).click()
        page.locator(".vendor").filter(has_text="研究网关").click()
        expect(page.locator(".modelRow")).to_have_count(2)
        if os.getenv("UI_PREVIEW"):
            page.locator(".providerModal").screenshot(path="tmp/settings.png")
        page.get_by_title("关闭").click()
        page.get_by_text("AI 搜索", exact=True).click()
        expect(page.get_by_label("切换模型")).to_be_visible()
        page.get_by_label("切换模型").click()
        expect(page.locator(".modelGroup")).to_have_count(2)
        page.get_by_placeholder("搜索厂商或模型").fill("second")
        expect(page.locator(".modelChoice")).to_have_count(1)
        page.keyboard.press("Escape")
        expect(profile).to_have_value("我研究如何使用卫星影像分析城市热岛")
        page.get_by_text("生成推荐", exact=True).click()
        page.locator(".reason").wait_for()
        page.reload()
        expect(page.locator(".reason")).to_contain_text("数据处理方法")
        if os.getenv("UI_PREVIEW"):
            page.screenshot(path="tmp/feed.png")
        page.get_by_text("编辑研究情况", exact=True).click()
        expect(profile).to_have_value("我研究如何使用卫星影像分析城市热岛")
        expect(
            page.get_by_role("group", name="发表时间").get_by_role("button", name="近 7 天")
        ).to_be_visible()
        page.get_by_text("取消", exact=True).click()
        page.get_by_text("更新推荐", exact=True).click()
        page.get_by_text("更新推荐", exact=True).wait_for()
        page.locator(".rowPaper").first.get_by_title("收藏论文").click()
        page.locator(".rowPaper").first.get_by_title("取消收藏").wait_for()
        page.get_by_text("导入论文", exact=True).click()
        page.locator("input[type=file]").set_input_files(
            {"name": "two.pdf", "mimeType": "application/pdf", "buffer": data}
        )
        line = (
            page.locator(".textLayer span").get_by_text("Page one.", exact=False).first
        )
        line.wait_for()
        rect = line.bounding_box()
        x, y = rect["x"], rect["y"] + rect["height"] / 2
        page.mouse.move(x + 1, y)
        page.mouse.down()
        page.mouse.move(x + rect["width"] * 0.8, y, steps=10)
        page.mouse.up()
        page.locator(".selection").get_by_text("高亮").click()
        page.locator(".highlight").first.wait_for()
        page.get_by_title("放大", exact=True).click()
        page.get_by_role("button", name="笔记", exact=True).click()
        page.locator(".notes textarea").last.fill("Persistent notes")
        page.get_by_text("保存笔记").click()
        page.get_by_text("已保存", exact=True).wait_for()
        page.get_by_text("AI 对话").click()
        page.get_by_label("切换模型").click()
        if os.getenv("UI_PREVIEW"):
            page.screenshot(path="tmp/picker.png")
        page.get_by_title("研究网关 · mock", exact=True).click()
        expect(page.locator(".modelPicker span")).to_contain_text("研究网关 · mock")
        page.get_by_text("总结这篇论文的主要贡献").click()
        page.locator(".currentStep").filter(has_text="请求 mock").wait_for()
        if os.getenv("UI_PREVIEW"):
            page.screenshot(path="tmp/reading.png")
        page.locator(".streamDraft").wait_for()
        page.locator(".pastActivity summary").click()
        expect(page.locator(".pastActivity")).to_contain_text("阅读过程")
        page.get_by_title("切换对话").click()
        expect(page.locator(".conversationItem")).to_have_count(1)
        page.get_by_title("新建对话").click()
        expect(page.locator(".turn")).to_have_count(0)
        page.get_by_title("切换对话").click()
        page.locator(".conversationItem").first.click()
        expect(page.locator(".turn")).to_have_count(1)
        if page.locator(".cite").count():
            page.locator(".cite").first.click()
            expect(page.get_by_label("页码")).to_have_value("2")
        page.wait_for_timeout(650)
        page.reload()
        expect(page.locator(".turn")).to_have_count(1)
        if page.locator(".cite").count():
            expect(page.get_by_label("页码")).to_have_value("2")
        if (
            page.locator(".cite").count()
            and page.get_by_title("上一页", exact=True).is_enabled()
        ):
            page.get_by_title("上一页", exact=True).click()
        page.locator(".highlight").first.wait_for()
        page.get_by_role("button", name="笔记", exact=True).click()
        expect(page.locator(".notes textarea").last).to_have_value("Persistent notes")
        page.get_by_title("返回", exact=True).click()
        page.get_by_title("数据存储").click()
        page.get_by_label("新存储位置").fill(target)
        if os.getenv("UI_PREVIEW"):
            page.screenshot(path="tmp/storage.png")
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="复制并切换").click()
        expect(page.locator(".storagePath")).to_have_text(target)
        page.get_by_title("关闭").click()
        page.reload()
        page.get_by_title("我的文献库").click()
        page.get_by_text("继续阅读", exact=True).click()
        if page.locator(".cite").count():
            page.locator(".cite").first.wait_for()
        expect(
            page.locator(".textLayer").filter(has_text="Green is visible").first
        ).to_be_attached()
        page.get_by_title("返回", exact=True).click()
        page.locator(".localSearch input").fill("Green is visible")
        # The weighted search also returns the other title containing "green".
        # Check the top-ranked full-text hit, then narrow to a unique body term.
        expect(page.locator(".searchSnippet").first).to_contain_text("Green is visible")
        expect(page.locator(".paperName").first).to_have_text("Data analysis")
        page.locator(".localSearch input").fill("visible")
        expect(page.locator(".rowPaper")).to_have_count(1)
        expect(page.locator(".paperName")).to_have_text("Data analysis")
        page.get_by_title("从文献库删除").click()
        expect(page.locator(".deleteName")).to_have_text("Data analysis")
        if os.getenv("UI_PREVIEW"):
            page.screenshot(path="tmp/delete.png")
        page.get_by_text("取消", exact=True).click()
        expect(page.locator(".paperName")).to_have_text("Data analysis")
        page.get_by_title("从文献库删除").click()
        page.get_by_text("确认删除", exact=True).click()
        expect(page.locator(".rowPaper")).to_have_count(0)
        page.locator(".localSearch input").fill("")
        expect(page.locator(".paperName")).to_contain_text("Urban heat")
        page.get_by_title("从文献库删除").click()
        page.get_by_text("确认删除", exact=True).click()
        expect(page.locator(".rowPaper")).to_have_count(0)
        page.get_by_title("我的收藏").click()
        expect(page.locator(".rowPaper")).to_have_count(0)
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_title("切换侧边栏").click()
        page.get_by_title("发现论文").click()
        page.get_by_title("收藏论文").wait_for()
        page.get_by_text("编辑研究情况", exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


def run():
    # Bind the test database before importing any application module.
    from tests.test_app import app, engine, pdf, sources

    def lookup(q, period):
        assert q == "urban heat island" and period[1] >= period[0]
        return [
            {
                "title": "Urban heat islands and the cooling effect of green spaces from satellite imagery",
                "date": period[1].isoformat(),
                "authors": ["Chen Li", "Amy Wu"],
                "venue": "Remote Sensing",
                "doi": "10.1000/demo",
                "url": "https://example.org/article",
            }
        ]

    sources.SOURCES = {"OpenAlex": lookup, "Crossref": lookup}

    with (
        tempfile.TemporaryDirectory() as target,
        socket.socket() as sock,
        ThreadingHTTPServer(("127.0.0.1", 0), MockChat) as model,
    ):
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        threading.Thread(target=model.serve_forever, daemon=True).start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            exercise(
                f"http://127.0.0.1:{sock.getsockname()[1]}",
                f"http://127.0.0.1:{model.server_port}/v1",
                pdf(),
                target,
            )
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            model.shutdown()
            from backend import store

            store.engine.dispose()
            engine.dispose()
    print("Browser smoke test passed")


if __name__ == "__main__":
    run()
