#!/usr/bin/env python3
"""Browser verification and screenshots for the sakura-ob theme.

Start a disposable site first:

    SAKURA_SERVE=1 tests/fixture/run.sh

then copy SAKURA_URL / SAKURA_POST from its output and run:

    PYTHONPATH=$HOME/.local/lib/python3.13/site-packages \
      SAKURA_URL=... SAKURA_POST=... python3 tests/browser/verify.py

Screenshots are written to docs/screenshots/.
"""
import asyncio
import os
import sys
import urllib.parse
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "screenshots"
BASE = os.environ.get("SAKURA_URL", "").rstrip("/")
POST = os.environ.get("SAKURA_POST", "")
failures: list[str] = []
console_errors: list[str] = []
bad_responses: list[str] = []


def check(condition, message):
    if condition:
        print(f"  ok   {message}")
    else:
        print(f"  FAIL {message}")
        failures.append(message)


async def shot(page, name, full_page=False):
    await page.screenshot(path=str(OUT / name), full_page=full_page, animations="disabled")
    print(f"  shot {name}")


async def no_overflow(page, label):
    width = await page.evaluate(
        "() => ({ scroll: document.documentElement.scrollWidth, inner: window.innerWidth })"
    )
    check(width["scroll"] <= width["inner"] + 1, f"{label}: no horizontal overflow ({width})")


def watch(page, label):
    page.on("pageerror", lambda error: console_errors.append(f"{label}: pageerror {error}"))
    page.on(
        "console",
        lambda message: console_errors.append(f"{label}: console {message.text}")
        if message.type == "error" and "status of 404" not in message.text
        else None,
    )
    page.on(
        "response",
        lambda response: bad_responses.append(f"{label}: {response.status} {response.url}")
        if response.status >= 400 and not response.url.endswith("/404")
        else None,
    )


async def fallbacks(browser):
    print("\n== progressive enhancement ==")
    page = await browser.new_page(java_script_enabled=False)
    watch(page, "no-js")
    await page.goto(BASE + "/")
    gallery = await page.locator('[data-post-card] .sk-card-thumb img').evaluate_all(
        "els => els.map(el => [el.closest('a').href,el.src]).filter(([,url])=>url.includes('/theme-assets/'))"
    )
    check(len({url for _, url in gallery}) > 1, "no JS: stable cover selection uses multiple images")
    if gallery:
        article, image = gallery[-1]
        await page.goto(article)
        check(await page.locator('.sk-banner-img').evaluate('el => el.src') == image, 'no JS: same image on card and article')
        await page.goto(BASE + '/')
    await page.click('[data-pagination] [rel=next]')
    check(await page.locator('[data-pagination] [rel=prev]').is_visible(), "no JS: next page")
    await page.click(".sk-tools [data-search]")
    await page.fill('.sk-search-inline input[name=q]', "江之电")
    await page.click('.sk-search-inline button')
    await page.wait_for_selector('.sk-result')
    check(True, "no JS: archive search form")
    await page.close()

    page = await browser.new_page()
    watch(page, "fallbacks")
    await page.goto(BASE + "/")
    await page.wait_for_selector('.sk-load-more')
    await page.route('**/hero-sea.webp', lambda route: route.fulfill(content_type='image/webp', body='broken'))
    await page.click('[data-hero-next]')
    await page.locator('.sk-hero-status:has-text("失败")').wait_for(state='attached')
    check(await page.locator('.sk-hero-img').evaluate('el => el.naturalWidth > 0 && el.src.endsWith("hero-spring.webp")'), 'failed slide keeps old picture')
    await page.unroute('**/hero-sea.webp')
    await page.click('.sk-tools [data-search]')
    await page.fill('#search-modal input[type=search]', '江之电')
    await page.keyboard.press('Escape')
    await page.click('.sk-tools [data-search]')
    await page.wait_for_selector('#search-modal .sk-search-results a')
    check(True, "search: reopen resumes interrupted query")
    await page.route('**/api/search?*', lambda route: route.fulfill(content_type='application/json', body='invalid'), times=1)
    await page.fill('#search-modal input[type=search]', '平交道')
    await page.wait_for_selector('#search-modal [role=status]:has-text("暂不可用")')
    fallback = await page.locator('#search-modal [data-fallback]').get_attribute('href')
    check(urllib.parse.unquote(fallback) == '/archives?q=平交道', 'search: error preserves query')
    await page.keyboard.press('Escape')
    link = page.locator('[data-pagination] [rel=next]')
    target = await link.evaluate('el => el.href')
    await page.route(target, lambda route: route.fulfill(content_type='text/html', body=''), times=1)
    await page.click('.sk-load-more')
    await page.wait_for_selector('.sk-load-more', state='detached')
    check(await link.evaluate('el => el === document.activeElement && el.hasAttribute("data-ob-native")'), 'load more: fallback focused')
    await link.click()
    await page.wait_for_url(target)
    check(await page.locator('[data-post-card]').count() > 0, 'load more: native pagination works')
    await page.close()


async def desktop(browser):
    print("\n== desktop 1440x900 ==")
    context = await browser.new_context(
        viewport={"width": 1440, "height": 900},
        permissions=["clipboard-read", "clipboard-write"],
    )
    page = await context.new_page()
    watch(page, "desktop")

    await page.goto(BASE + "/", wait_until="networkidle")
    await page.wait_for_selector("[data-post-card]")
    check(await page.locator("[data-post-card]").count() >= 10, "home: cards rendered")
    check(await page.locator(".sk-feature").count() == 2, "home: two manual feature cards")
    check(await page.locator("#hero .sk-hero-img").count() == 1, "home: hero image present")
    loaded = await page.evaluate(
        "() => { const i = document.querySelector('.sk-hero-img'); return !!i && i.complete && i.naturalWidth > 0 }"
    )
    check(loaded, "home: hero image loaded")
    check(await page.locator(".sk-notice").count() == 1, "home: notice shown")
    check(not await page.locator("[data-header]").evaluate("el => el.classList.contains('is-solid')"), "home: header transparent at top")
    await no_overflow(page, "home")
    await shot(page, "desktop-home.png")
    await shot(page, "desktop-home-full.png", full_page=True)

    await page.click('[data-hero-next]')
    await page.locator('.sk-hero-img[src$="hero-sea.webp"]').first.wait_for()
    await page.locator('.sk-hero-img[src$="hero-spring.webp"]').wait_for(state='detached')
    await page.click('[data-hero-prev]')
    await page.locator('.sk-hero-img[src$="hero-sea.webp"]').wait_for(state='detached')
    check(await page.locator('.sk-hero-img').evaluate('el => el.naturalWidth > 0'), 'gallery: forward and back with decoded images')
    await page.evaluate("window.scrollTo(0, 400)")
    await page.locator('[data-header].is-solid').first.wait_for(state="attached")
    check(True, "home: header becomes solid after scroll")
    await page.evaluate("window.scrollTo(0, 0)")

    # Live search dialog.
    await page.click(".sk-tools [data-search]")
    await page.wait_for_selector("#search-modal[open]")
    await page.fill("#search-modal input[type=search]", "江之电")
    await page.wait_for_selector("#search-modal .sk-search-results li")
    status = await page.locator("#search-modal [role=status]").inner_text()
    check("找到" in status, f"search: results status ({status!r})")
    check(await page.locator("#search-modal .sk-search-results a").count() >= 1, "search: result links")
    await shot(page, "desktop-search.png")
    await page.keyboard.press("Escape")
    await page.locator('#search-modal:not([open])').first.wait_for(state="attached")
    check(True, "search: Escape closes dialog")

    await page.click(".sk-tools [data-search]")
    await page.wait_for_selector("#search-modal[open]")
    await page.fill("#search-modal input[type=search]", "不存在的关键词zzzz")
    await page.locator('#search-modal [role=status]:has-text("没有匹配")').first.wait_for(state="attached")
    check(True, "search: empty state")
    fallback = await page.locator("#search-modal [data-fallback]").get_attribute("href")
    check(fallback and "/archives?q=" in fallback, f"search: fallback archive link ({fallback})")
    await page.keyboard.press("Escape")

    await page.locator('[data-appearance]:visible').first.click()
    await page.wait_for_selector('#appearance-modal[open]')
    await page.click('[data-pref="background"][value="blossom"]')
    await page.click('[data-size-step="1"]')
    await page.locator('[data-pref="petals"]').evaluate('el => el.click()')
    await page.wait_for_selector('canvas', state='attached')
    await shot(page, 'desktop-appearance.png')
    await page.keyboard.press('Escape')
    await page.reload(wait_until='networkidle')
    check(await page.evaluate("document.documentElement.dataset.sakuraBackground === 'blossom' && +document.documentElement.dataset.sakuraFontSize > 16"), 'appearance: size and background persist')
    await page.locator('[data-appearance]:visible').first.click()
    await page.locator('[data-pref="motion"]').evaluate('el => el.click()')
    check(await page.evaluate("document.documentElement.dataset.sakuraMotion === 'off'"), 'appearance: disable animations')
    await page.click('[data-appearance-reset]')
    await page.keyboard.press('Escape')
    check(await page.evaluate("document.documentElement.dataset.sakuraBackground === 'plain' && document.documentElement.dataset.sakuraPetals !== 'on'"), 'appearance: reset')

    # Visitor preferences: dark mode and serif font persist in localStorage.
    for _ in range(3):
        if await page.evaluate("document.documentElement.dataset.theme") == "dark":
            break
        await page.click("[data-mode]")
    check(await page.evaluate("document.documentElement.dataset.theme") == "dark", "mode: dark applied")
    await page.evaluate("document.querySelector('#discovery').scrollIntoView()")
    await page.wait_for_timeout(350)
    await shot(page, "desktop-home-dark.png")
    await page.evaluate("window.scrollTo(0, 0)")
    await page.reload(wait_until="networkidle")
    check(await page.evaluate("document.documentElement.dataset.theme") == "dark", "mode: dark persists after reload")
    for _ in range(3):
        if await page.locator("[data-mode]").get_attribute("data-mode-state") == "site":
            break
        await page.click("[data-mode]")
    check(
        await page.locator("[data-mode]").get_attribute("data-mode-state") == "site",
        "mode: returns to site palette",
    )

    await page.click("[data-font]")
    check(await page.evaluate("document.documentElement.dataset.sakuraFont") == "serif", "font: serif applied")
    await page.reload(wait_until="networkidle")
    check(await page.evaluate("document.documentElement.dataset.sakuraFont") == "serif", "font: serif persists")
    await page.click("[data-font]")
    check(await page.evaluate("document.documentElement.dataset.sakuraFont") != "serif", "font: back to sans")

    # Load more reuses the next page's rendered cards.
    before = await page.locator("[data-post-card]").count()
    await page.wait_for_selector(".sk-load-more")
    await page.click(".sk-load-more")
    await page.locator("[data-post-card]").nth(before).wait_for()
    after = await page.locator("[data-post-card]").count()
    check(after > before, f"load more: cards appended ({before} -> {after})")
    check(await page.locator(".sk-load-more").count() == 0, "load more: button removed on last page")
    check(await page.locator("[data-pagination] [rel=next]").count() == 0, "load more: pagination replaced")
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    await page.wait_for_timeout(200)
    await shot(page, "desktop-home-more.png")

    # Local navigation keeps the document and the module lifecycle intact.
    await page.evaluate("window.__obMarker = 'keep'")
    await page.evaluate("window.scrollTo(0, 0)")
    await page.locator(".sk-card-title a").first.click()
    await page.wait_for_url("**/posts/**")
    await page.wait_for_selector(".sk-banner-title")
    check(await page.evaluate("window.__obMarker") == "keep", "local nav: article opened without full reload")
    check(await page.locator(".sk-outline a").count() >= 3, "post: outline links")
    check(await page.locator(".article-body h2").count() >= 3, "post: rich content headings")
    check(await page.locator(".article-body pre code").count() >= 1, "post: code block")
    check(await page.locator(".article-body table").count() >= 1, "post: table")
    check(await page.locator(".article-body math").count() >= 1, "post: math")
    check(await page.locator(".copy-code").count() >= 1, "post: copy button added")
    check(await page.locator("[data-progress]").count() == 1, "post: progress bar")
    check(await page.locator(".sk-adjacent-card").count() >= 1, "post: adjacent card")
    check(await page.locator(".sk-related-card").count() >= 1, "post: related cards")
    check(await page.locator(".sk-author").count() == 1, "post: author card")
    await no_overflow(page, "post")
    await shot(page, "desktop-post.png")
    await shot(page, "desktop-post-full.png", full_page=True)

    await page.locator('[data-appearance]:visible').first.click()
    await page.click('[data-pref="readingMode"]')
    await page.keyboard.press('Escape')
    check(not await page.locator('[data-header]').is_visible(), 'reading: hide distractions')
    await page.click('[data-reading-exit]')
    check(await page.locator('[data-header]').is_visible(), 'reading: exit and restore header')

    # Copy code.
    copy = page.locator(".copy-code").first
    await copy.click()
    await page.locator('.copy-code:is(:has-text("已复制"), :has-text("选中"))').first.wait_for(state="attached")
    check(True, f"post: copy button feedback ({(await copy.inner_text())!r})")

    # Lightbox.
    await page.locator(".article-body img").first.click()
    await page.wait_for_selector("#photo-modal[open]")
    check(await page.locator("#photo-modal img").evaluate("i => i.naturalWidth > 0 || i.src.length > 0"), "lightbox: image opened")
    await shot(page, "desktop-lightbox.png")
    await page.keyboard.press('ArrowRight')
    await page.locator('[data-photo-count]:has-text("2 / 2")').wait_for()
    await page.click('[data-photo-next]')
    await page.locator('[data-photo-count]:has-text("1 / 2")').wait_for()
    check(True, 'lightbox: keyboard next & button wrap around, reward images excluded')
    await page.click("#photo-modal [data-close]")
    await page.locator('#photo-modal:not([open])').first.wait_for(state="attached")
    check(True, "lightbox: closed")

    check(await page.locator('.article-body img').first.evaluate('el => el === document.activeElement'), 'lightbox: focus restored')
    await page.click('[data-share-copy="link"]')
    check(await page.evaluate('navigator.clipboard.readText()') == page.url.split('#')[0], 'share: copy article URL')
    await page.click('[data-share-copy="markdown"]')
    check('](' + page.url.split('#')[0] + ')' in await page.evaluate('navigator.clipboard.readText()'), 'share: markdown link')
    await page.click('details.sk-reward > summary')
    check(await page.locator('details.sk-reward img').count() == 2, 'reward: both images')
    await page.locator('.sk-reward').evaluate("el => el.scrollIntoView({block:'center'})")
    await shot(page, 'desktop-actions.png')

    # Outline scroll spy.
    await page.locator(".sk-outline a").last.click()
    await page.locator(".sk-outline a.is-active").wait_for()

    check(await page.evaluate("window.scrollY > 200"), "post: article scrolled")
    await page.wait_for_timeout(250)
    await shot(page, "desktop-post-outline.png")

    # Back to the list through the theme's own local navigation.
    await page.click(".sk-brand")
    await page.wait_for_selector("[data-post-card]")
    check(await page.evaluate("window.__obMarker") == "keep", "local nav: brand link returns to list without full reload")

    # Local history navigation keeps the document alive as well.
    await page.evaluate("window.scrollTo(0, 0)")
    await page.locator(".sk-card-title a").first.click()
    await page.wait_for_url("**/posts/**")
    await page.wait_for_selector(".sk-banner-title")
    await page.go_back()
    await page.wait_for_selector("[data-post-card]")
    check(await page.evaluate("window.__obMarker") == "keep", "local nav: back restores list without full reload")

    # Archive, filtered search, timeline, friends, page, 404.
    await page.goto(BASE + "/archives", wait_until="networkidle")
    check(await page.locator(".sk-chip").count() > 0, "archive: category/tag chips")
    check(await page.locator(".sk-year").count() > 0, "archive: year groups")
    await no_overflow(page, "archive")
    await shot(page, "desktop-archive.png")

    await page.goto(BASE + "/archives?tag=" + urllib.parse.quote("精选"), wait_until="networkidle")
    check(await page.locator('.sk-chip[aria-current="true"]').count() >= 1, "archive: selected tag chip")
    check("匹配" in await page.locator(".sk-archive-filtered").inner_text(), "archive: filtered summary")
    await shot(page, "desktop-archive-tag.png")

    await page.goto(BASE + "/archives?q=" + urllib.parse.quote("江之电"), wait_until="networkidle")
    check(await page.locator(".sk-result").count() >= 1, "search page: results")
    await shot(page, "desktop-search-page.png")

    await page.goto(BASE + "/pages/timeline", wait_until="networkidle")
    check(await page.locator(".sk-timeline-item").count() >= 10, "timeline: entries")
    check(await page.locator(".sk-timeline-month h2").count() >= 2, "timeline: month groups")
    check(await page.locator(".sk-pagination [rel=next]").count() == 1, "timeline: pagination")
    await no_overflow(page, "timeline")
    await shot(page, "desktop-timeline.png")

    await page.goto(BASE + "/pages/friends", wait_until="networkidle")
    check(await page.locator(".friend-link-card").count() >= 2, "friends: cards")
    await no_overflow(page, "friends")
    await shot(page, "desktop-friends.png")

    await page.goto(BASE + "/pages/about", wait_until="networkidle")
    check(await page.locator(".sk-banner-sub").count() == 1, "page: subtitle")
    await shot(page, "desktop-about.png")

    response = await page.goto(BASE + "/404", wait_until="networkidle")
    check(response.status == 404, f"404: HTTP status ({response.status})")
    check(await page.locator(".sk-404-code").count() == 1, "404: content")
    await shot(page, "desktop-404.png")
    await context.close()


async def mobile(browser):
    print("\n== mobile 390x844 ==")
    context = await browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    page = await context.new_page()
    watch(page, "mobile")

    await page.goto(BASE + "/", wait_until="networkidle")
    await page.wait_for_selector("[data-post-card]")
    await no_overflow(page, "mobile home")
    check(await page.locator('.sk-hero-img').evaluate('el => el.currentSrc.endsWith("hero-night.webp")'), 'gallery: mobile source')
    await shot(page, "mobile-home.png")
    await shot(page, "mobile-home-full.png", full_page=True)

    summary = page.locator(".sk-mobile-menu > summary")
    check(await summary.is_visible(), "mobile: menu toggle visible")
    await summary.click()
    await page.wait_for_selector(".sk-mobile-menu[open]")
    check(await page.locator(".sk-mobile-menu[open] .sk-mobile-nav a").count() >= 2, "mobile: menu links")
    await shot(page, "mobile-menu.png")
    await page.locator(".sk-mobile-menu [data-search]").click()
    await page.wait_for_selector("#search-modal[open]")
    check(True, "mobile: search dialog opens from menu")
    await page.fill("#search-modal input[type=search]", "平交道")
    await page.wait_for_selector("#search-modal .sk-search-results li")
    await shot(page, "mobile-search.png")
    await page.click("#search-modal [data-close]")
    await page.locator('#search-modal:not([open])').first.wait_for(state="attached")

    await summary.click()
    await page.click('.sk-mobile-menu [data-appearance]')
    await page.wait_for_selector('#appearance-modal[open]')
    check(await page.locator('dialog[open]').count() == 1, 'mobile appearance: exclusive dialog')
    await no_overflow(page, 'mobile appearance')
    await shot(page, 'mobile-appearance.png')
    await page.keyboard.press('Escape')
    await page.goto(urllib.parse.urljoin(BASE, POST), wait_until="networkidle")
    await page.wait_for_selector(".sk-banner-title")
    await no_overflow(page, "mobile post")
    outline_open = await page.locator(".sk-outline details").evaluate("el => el.open")
    check(outline_open is False, "mobile: outline collapsed by default")
    await page.locator(".sk-outline summary").click()
    check(await page.locator(".sk-outline details").evaluate("el => el.open"), "mobile: outline opens")
    await shot(page, "mobile-post.png")
    await shot(page, "mobile-post-full.png", full_page=True)

    await page.locator(".article-body img").first.click()
    await page.wait_for_selector("#photo-modal[open]")
    await shot(page, "mobile-lightbox.png")
    await page.click("#photo-modal [data-close]")

    await page.goto(BASE + "/archives", wait_until="networkidle")
    await no_overflow(page, "mobile archive")
    await shot(page, "mobile-archive.png")

    await page.goto(BASE + "/pages/timeline", wait_until="networkidle")
    await no_overflow(page, "mobile timeline")
    await shot(page, "mobile-timeline.png")

    await page.goto(BASE + "/pages/friends", wait_until="networkidle")
    await no_overflow(page, "mobile friends")
    await shot(page, "mobile-friends.png")

    response = await page.goto(BASE + "/404", wait_until="networkidle")
    check(response.status == 404, "mobile: 404 status")
    await shot(page, "mobile-404.png")
    await context.close()


async def responsive(browser):
    print("\n== responsive layouts and navigation ==")
    page = await browser.new_page(reduced_motion="reduce")
    watch(page, "responsive")
    await page.add_init_script("Object.defineProperty(window, 'localStorage', {get(){throw new Error('disabled')}})")
    await page.goto(BASE + '/', wait_until='networkidle')
    for width in [320, 430, 768, 769, 860, 861, 1099, 1100, 1280, 1920]:
        await page.set_viewport_size({'width': width, 'height': 830})
        await no_overflow(page, f'home {width}')
        metrics = await page.evaluate("""() => ({
          header: document.querySelector('[data-header]').offsetHeight,
          card: document.querySelector('[data-post-card]').offsetWidth,
          visible: getComputedStyle(document.querySelector('[data-post-card]')).opacity
        })""")
        check(metrics['header'] == (60 if width <= 860 else 75) and metrics['card'] <= 800
              and metrics['visible'] == '1', f'layout {width}: {metrics}')
    await page.click('[data-mode]')
    check(await page.locator('[data-mode]').get_attribute('data-mode-state') == 'light', 'storage disabled: palette still changes')
    await page.set_viewport_size({'width': 390, 'height': 844})
    toggle = page.locator('.sk-mobile-menu > summary')
    await toggle.click()
    await page.keyboard.press('Escape')
    await page.locator('.sk-mobile-menu[open]').wait_for(state='detached')
    check(await toggle.evaluate('el => document.activeElement === el'), 'drawer: returns focus')
    await toggle.click()
    await page.set_viewport_size({'width': 1200, 'height': 840})
    await page.locator('.sk-mobile-menu[open]').wait_for(state='detached')
    check(await page.locator('dialog[open]').count() == 0, 'drawer: resizing releases modal')
    await page.evaluate("""() => {
      window.badFrames = 0;
      function frame() {
        if (getComputedStyle(document.querySelector('[data-header]')).position !== 'fixed') window.badFrames++;
        requestAnimationFrame(frame);
      }
      frame();
    }""")
    for path in ['/archives', '/pages/about', '/pages/friends', '/']:
        await page.evaluate('url => window.OBTheme.navigate(url)', path)
        await page.wait_for_url(BASE + path)
        await page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
    check(await page.evaluate('window.badFrames') == 0, 'navigation: header stays fixed across views')
    await page.close()


async def main():
    if not BASE or not POST:
        sys.exit("set SAKURA_URL and SAKURA_POST (see SAKURA_SERVE=1 tests/fixture/run.sh)")
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            await fallbacks(browser)
            await desktop(browser)
            await mobile(browser)
            await responsive(browser)
        finally:
            await browser.close()
    if console_errors:
        print("\nconsole errors:")
        for line in console_errors:
            print("  " + line)
        failures.extend(console_errors)
    if bad_responses:
        print("\nunexpected error responses:")
        for line in bad_responses:
            print("  " + line)
        failures.extend(bad_responses)
    print(f"\n{len(failures)} failed check(s)")
    for line in failures:
        print("  - " + line)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
