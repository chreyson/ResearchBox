"""Run python -m tests.browser_ocr after building. Uses a simulated local recognition result."""

import os
import socket
import threading
import time
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from .test_app import app, engine
from .test_ocr import scan


def preview(page, name):
    if os.getenv("UI_PREVIEW"):
        # Wait for the PDF canvas, not just the status returned by the server.
        page.locator(".sheet canvas").first.wait_for()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=f"tmp/ocr-{name}.png", animations="disabled")


def import_scan(page, pages=1):
    page.get_by_text("导入论文", exact=True).click()
    page.locator("input[type=file]").set_input_files(
        {
            "name": "scan.pdf",
            "mimeType": "application/pdf",
            "buffer": scan(False, pages),
        }
    )


def check_panel_layout(page):
    """Check the PDF column, which can be much narrower than the window."""
    bottom = 0
    for selector in (".reader .top", ".toolbar", ".ocrPanel", ".find", ".paperScroll"):
        element = page.locator(selector)
        box = element.bounding_box()
        assert box["y"] >= bottom - 1, (selector, box)
        bottom = box["y"] + box["height"]
        if selector != ".paperScroll":
            assert element.evaluate("el => el.scrollWidth <= el.clientWidth"), selector
    assert box["height"] >= 80, (page.viewport_size, box)
    assert bottom <= page.viewport_size["height"] + 1, (page.viewport_size, box)
    if page.viewport_size["width"] <= 760:
        assert page.locator(".sideTabs").bounding_box()["y"] >= bottom - 1
    expect(page.locator(".ocrToggle span")).to_be_visible()


def check_ocr_states(page):
    # Freeze intermediate job states so progress and retry UI are deterministic.
    status = {
        "state": "idle",
        "pending": 5,
        "page": 0,
        "done": 0,
        "total": 0,
        "recognized": [],
        "empty": [],
        "languages": ["eng"],
        "engine": True,
        "error": "",
    }
    panel = page.locator(".ocrPanel")
    toggle = page.get_by_title("本地 OCR")
    with patch("backend.ocr.status", return_value=status):
        page.get_by_title("返回", exact=True).click()
        import_scan(page, pages=5)
        expect(panel.get_by_text("补齐语言包并识别")).to_be_visible()
        expect(panel.get_by_text("本地识别", exact=True)).to_be_visible()
        page.get_by_title("搜索正文").click()
        handle = page.get_by_role("separator", name="调整 AI 侧栏宽度")
        handle.press("End")
        check_panel_layout(page)
        for width, height in (
            (1024, 800),
            (768, 800),
            (568, 320),
            (390, 800),
            (320, 568),
        ):
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_function(
                """() => {
                    const doc = document.querySelector('.paperScroll');
                    return doc.scrollWidth <= doc.clientWidth;
                }"""
            )
            check_panel_layout(page)
            preview(page, f"options-{width}")
        page.get_by_title("收起 OCR 提示").click()
        expect(toggle).to_be_focused()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        status.update(state="queued", total=5)
        toggle.click()
        expect(panel).to_contain_text("已加入本地 OCR 队列")
        status.update(state="installing")
        expect(panel).to_contain_text("正在下载并校验")
        expect(panel.get_by_role("progressbar")).to_have_count(0)
        status.update(state="running", pending=3, page=3, done=2)
        progress = panel.get_by_role("progressbar", name="OCR 处理进度")
        expect(progress).to_be_visible()
        expect(progress).to_have_attribute("value", "2")
        expect(progress).to_have_attribute("max", "5")
        expect(panel).to_contain_text("正在识别第 3 页")
        check_panel_layout(page)
        preview(page, "running")
        page.emulate_media(reduced_motion="reduce")
        expect(panel.locator(".spin")).to_have_css("animation-name", "none")
        status.update(state="stopping")
        panel.get_by_text("停止", exact=True).click()
        expect(panel.get_by_text("停止", exact=True)).to_be_disabled()
        status.update(
            state="idle", error="第 3 页识别失败，请检查 PDF 和语言包后重试。"
        )
        expect(panel.get_by_text("重试识别")).to_be_visible()
        check_panel_layout(page)
        preview(page, "retry")
        status.update(
            error="语言包下载或校验失败，请重试，或将官方语言包放到数据目录的 tessdata 文件夹。",
        )
        toggle.click()
        toggle.click()
        expect(panel).to_contain_text("tessdata")
        check_panel_layout(page)
        status.update(pending=0, empty=[1, 2, 3, 4, 5], error="")
        toggle.click()
        toggle.click()
        expect(panel).to_contain_text("5 页未识别出文字")
        expect(panel.get_by_text("重试空页")).to_be_visible()
        check_panel_layout(page)
        status.update(engine=False)
        toggle.click()
        toggle.click()
        expect(panel).to_contain_text("缺少本地 OCR 引擎")
        expect(panel.locator(".ocrActions button")).to_have_count(0)
        page.route(
            "**/ocr",
            lambda route: route.fulfill(status=503, json={"detail": "服务暂不可用"}),
            times=1,
        )
        page.reload()
        expect(panel).to_contain_text("无法获取 OCR 状态")
        panel.get_by_role("button", name="重试", exact=True).click()
        expect(panel).to_contain_text("5 页未识别出文字")


def exercise(url):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            channel=os.getenv("BROWSER_CHANNEL", "chrome") or None, headless=True
        )
        page = browser.new_page(viewport={"width": 1350, "height": 900})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        import_scan(page)
        expect(page.locator(".ocrPanel")).to_contain_text("1 页没有文字层")
        preview(page, "panel")
        page.get_by_text("下载并识别", exact=True).click()
        expect(page.locator(".ocrPanel")).to_contain_text("已识别 1 页")
        word = page.locator(".textLayer span").first
        expect(word).to_contain_text("Research")
        rect = word.bounding_box()
        x, y = rect["x"], rect["y"] + rect["height"] / 2
        page.mouse.move(x + 1, y)
        page.mouse.down()
        page.mouse.move(x + rect["width"] * 0.9, y, steps=10)
        page.mouse.up()
        page.locator(".selection").get_by_text("高亮").click()
        page.locator(".highlight").first.wait_for()
        page.get_by_title("放大", exact=True).click()
        page.get_by_title("搜索正文", exact=True).click()
        query = page.get_by_placeholder("输入关键词，按回车")
        query.fill("research evidence")
        query.press("Enter")
        expect(page.locator(".textLayer .hit")).to_have_count(2)
        expect(page.locator(".find")).to_contain_text("1/1")
        check_panel_layout(page)
        preview(page, "search")
        page.reload()
        expect(word).to_contain_text("Research")
        expect(page.locator(".highlight").first).to_be_visible()
        expect(page.locator(".ocrPanel")).to_have_count(0)
        page.get_by_title("本地 OCR").click()
        expect(page.locator(".ocrPanel")).to_contain_text("已识别 1 页")
        check_ocr_states(page)
        assert not errors, errors
        browser.close()


def run():
    languages = []

    def install(stop):
        assert not stop.is_set()
        languages.extend(["eng", "chi_sim"])

    with (
        socket.socket() as sock,
        patch("backend.ocr.installed", return_value=languages),
        patch("backend.ocr.install_models", side_effect=install) as download,
        patch(
            "backend.ocr.recognize",
            return_value=[
                [0.033, 0.052, 0.33, 0.045, "Research "],
                [0.38, 0.052, 0.32, 0.045, "evidence"],
            ],
        ) as recognize,
    ):
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            exercise(f"http://127.0.0.1:{sock.getsockname()[1]}")
            assert download.call_count == 1
            assert recognize.call_count == 1
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            engine.dispose()
    print("OCR browser smoke test passed")


if __name__ == "__main__":
    run()
