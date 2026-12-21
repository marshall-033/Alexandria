"""Сервис рендера веб-страниц в headless Chromium через Playwright."""
import asyncio
import hmac
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, Header, HTTPException
from playwright.async_api import Browser, TimeoutError as PlaywrightTimeoutError, async_playwright
from pydantic import BaseModel, Field

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_USER_SELECTOR = (
    "input[type=email], input[name*=login i], input[name*=email i], "
    "input[name*=phone i], input[type=tel], input[type=text]"
)
DEFAULT_PASS_SELECTOR = "input[type=password]"
DEFAULT_SUBMIT_SELECTOR = "button[type=submit], input[type=submit]"
BLOCKED_TYPES = {"image", "media", "font"}
_semaphore = asyncio.Semaphore(2)


class Cookie(BaseModel):
    name: str
    value: str
    domain: str
    path: str = "/"


class Login(BaseModel):
    url: str
    username: str
    password: str
    user_selector: str | None = None
    pass_selector: str | None = None
    submit_selector: str | None = None


class RenderRequest(BaseModel):
    url: str
    cookies: list[Cookie] = Field(default_factory=list)
    wait_ms: int = 2500
    wait_selector: str | None = None
    timeout_ms: int = 30000
    login: Login | None = None


def require_token(x_pricebot_token: str | None = Header(None, alias="X-Pricebot-Token")) -> None:
    expected = os.getenv("PRICEBOT_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="PRICEBOT_TOKEN is not configured")
    if not x_pricebot_token or not hmac.compare_digest(x_pricebot_token, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=["--no-sandbox"])
        app.state.browser = browser
        try:
            yield
        finally:
            await browser.close()


app = FastAPI(lifespan=lifespan)


async def _block(route: Any) -> None:
    if route.request.resource_type in BLOCKED_TYPES:
        await route.abort()
    else:
        await route.continue_()


async def _login(page: Any, login: Login, timeout_ms: int) -> None:
    await page.goto(login.url, wait_until="domcontentloaded", timeout=timeout_ms)
    user_sel = login.user_selector or DEFAULT_USER_SELECTOR
    await page.locator(f"css={user_sel} >> visible=true").first.fill(login.username, timeout=timeout_ms)
    pass_sel = login.pass_selector or DEFAULT_PASS_SELECTOR
    await page.locator(pass_sel).first.fill(login.password, timeout=timeout_ms)
    submit = page.locator(login.submit_selector or DEFAULT_SUBMIT_SELECTOR)
    if await submit.count() > 0 and await submit.first.is_visible():
        await submit.first.click(timeout=timeout_ms)
    else:
        await page.keyboard.press("Enter")
    try:
        await page.wait_for_load_state("networkidle", timeout=10000)
    except PlaywrightTimeoutError:
        pass
    await page.wait_for_timeout(1500)


@app.get("/health")
async def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/render", dependencies=[Depends(require_token)])
async def render(req: RenderRequest) -> dict[str, Any]:
    if not req.url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="url must start with http:// or https://")
    if req.login and not req.login.url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="login.url must start with http:// or https://")
    wait_ms = max(0, min(req.wait_ms, 15000))
    timeout_ms = max(5000, min(req.timeout_ms, 60000))
    browser: Browser = app.state.browser
    async with _semaphore:
        context = None
        try:
            context = await browser.new_context(
                locale="ru-RU",
                user_agent=USER_AGENT,
                viewport={"width": 1366, "height": 900},
            )
            await context.route("**/*", _block)
            if req.cookies:
                await context.add_cookies([c.model_dump() for c in req.cookies])
            page = await context.new_page()
            if req.login:
                await _login(page, req.login, timeout_ms)
            resp = await page.goto(req.url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                await page.wait_for_load_state("networkidle", timeout=8000)
            except PlaywrightTimeoutError:
                pass
            if req.wait_selector:
                try:
                    await page.wait_for_selector(req.wait_selector, timeout=10000)
                except PlaywrightTimeoutError:
                    pass
            await page.wait_for_timeout(wait_ms)
            cookies = await context.cookies()
            return {
                "status": resp.status if resp else 0,
                "final_url": page.url,
                "html": await page.content(),
                "cookies": [
                    {"name": c["name"], "value": c["value"], "domain": c["domain"], "path": c["path"]}
                    for c in cookies
                ],
            }
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}"[:300]
            raise HTTPException(status_code=502, detail=detail) from None
        finally:
            if context is not None:
                await context.close()
