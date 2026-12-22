"""Run with Python Playwright and locally installed Chrome. No network traffic."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def check(browser, width):
    page = browser.new_page(viewport={"width":width,"height":880})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**/*", lambda route: route.abort())
    page.route("http://**/*", lambda route: route.abort())
    page.goto((ROOT / "demo.html").as_uri())
    expect(page.locator("article")).to_have_count(3)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("main").evaluate("e=>e.scrollWidth<=e.clientWidth")
    if width == 1280 and os.environ.get("UPDATE_PREVIEW"):
        page.screenshot(path=str(ROOT / "preview.png"))
    page.get_by_text("Отклонения · 3").click()
    expect(page.locator(".item:not(.heading)")).to_have_count(3)
    page.get_by_text("Как исправить").first.click()
    expect(page.get_by_text("Один IP в одной политике",exact=False)).to_be_visible()
    page.locator("#list").select_option("chat")
    expect(page.locator(".item:not(.heading)")).to_have_count(1)
    page.locator("summary").first.click()
    expect(page.locator("code").first).to_contain_text("192.0.2.8")
    page.locator("#list").select_option("")
    page.locator("#search").fill("198.51.")
    expect(page.locator(".item:not(.heading)")).to_have_count(1)
    # The embedded panel must not rely on HTMLFormControlsCollection iteration.
    page.evaluate("Object.defineProperty(HTMLFormControlsCollection.prototype,Symbol.iterator,{value:undefined})")
    page.get_by_text("Журнал", exact=True).click()
    expect(page.locator(".item")).to_have_count(0, timeout=1500)
    expect(page.locator(".event")).to_have_count(1)
    page.get_by_label("Поиск в журнале").fill("missing.example")
    page.get_by_role("button",name="Показать",exact=True).click()
    expect(page.locator(".event")).to_contain_text("Нет записей")
    page.get_by_label("Поиск в журнале").fill("chat.example")
    page.get_by_label("Поиск в журнале").press("Enter")
    expect(page.locator("#csv")).to_be_enabled()
    assert page.evaluate("requests.filter(r=>r.action==='analytics').map(r=>r.search)") == ["","missing.example","chat.example"]
    expect(page.locator(".event")).to_have_count(1)
    with page.expect_download(timeout=5000) as dl:
        page.locator("#csv").click()
    assert "chat.example,1,1,0,0" in dl.value.path().read_text()
    page.locator(".frequent button").click()
    expect(page.locator(".event")).to_contain_text("LV → SG")
    page.get_by_label("Тип события").select_option("changes")
    expect(page.locator(".event code").first).to_contain_text("192.0.2.9")
    page.get_by_label("Тип события").select_option("actions")
    expect(page.locator(".event")).to_contain_text("Нет записей")
    assert page.locator("main").evaluate("e=>e.scrollWidth<=e.clientWidth")
    toggle = page.get_by_role("switch", name="Автокоррекция · Discord")
    page.once("dialog", lambda d: d.dismiss())
    toggle.click()
    expect(toggle).to_have_attribute("aria-checked","false")
    page.once("dialog", lambda d: d.accept())
    toggle.click()
    expect(toggle).to_have_attribute("aria-checked","true")
    page.locator("#refresh").click()
    assert page.evaluate("requests.filter(r=>r.action!=='analytics').map(r=>r.action)") == ["get", "set", "refresh"]
    page.get_by_text("Приоритеты",exact=True).click()
    split=page.get_by_role("button",name="Разделять",exact=True)
    expect(split).to_have_count(1)
    page.once("dialog",lambda d:d.accept())
    split.click()
    expect(split).to_have_attribute("aria-pressed","true")
    expect(page.get_by_text("chatgpt.com · ожидается",exact=False)).to_be_visible()
    expect(page.get_by_text("В AdGuard Home",exact=False)).to_be_visible()
    page.once("dialog",lambda d:d.accept())
    split.click()
    assert page.evaluate("requests.filter(r=>r.apply_split).length")==2
    btn=page.get_by_role("button",name="Discord · Латвия")
    page.once("dialog",lambda d:d.accept())
    btn.click()
    expect(btn).to_have_attribute("aria-pressed","true")
    page.once("dialog",lambda d:d.accept())
    page.get_by_text("Сбросить",exact=True).click()
    expect(btn).to_have_attribute("aria-pressed","false")
    assert page.locator("main").evaluate("e=>e.scrollWidth<=e.clientWidth")
    page.evaluate("report.groups.chat='<img src=x onerror=alert(1)>'")
    page.locator("#refresh").click()
    expect(page.locator("article img")).to_have_count(0)
    assert not errors, errors
    page.close()
    print("Panel OK", width)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    for width in (1280, 390):
        check(browser, width)
    browser.close()
