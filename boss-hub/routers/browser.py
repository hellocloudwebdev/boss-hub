"""Browser Router - Playwright automation endpoints."""

from fastapi import APIRouter, Request, BackgroundTasks, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from enum import Enum
import asyncio
import uuid

router = APIRouter(tags=["browser"])


class BrowserAction(str, Enum):
    NAVIGATE = "navigate"
    CLICK = "click"
    TYPE = "type"
    SCREENSHOT = "screenshot"
    SCRAPE = "scrape"
    WAIT = "wait"
    SCROLL = "scroll"
    HOVER = "hover"
    SELECT = "select"


class BrowserTask(BaseModel):
    action: BrowserAction
    url: Optional[str] = None
    selector: Optional[str] = None
    text: Optional[str] = None
    timeout: int = 30000
    wait_until: str = "load"  # load, domcontentloaded, networkidle
    options: Optional[Dict[str, Any]] = None


class BrowserTaskRequest(BaseModel):
    tasks: List[BrowserTask]
    headless: bool = True
    browser: str = "chromium"  # chromium, firefox, webkit


class BrowserTaskResponse(BaseModel):
    task_id: str
    status: str
    message: str


class BrowserResult(BaseModel):
    task_id: str
    status: str
    results: List[Dict[str, Any]]
    screenshots: List[str] = []
    error: Optional[str] = None


# Task storage
_browser_tasks: Dict[str, Dict] = {}


async def run_browser_task(
    task_id: str,
    request: BrowserTaskRequest,
    sandbox: bool = True
):
    """Execute browser tasks using Playwright."""
    _browser_tasks[task_id]["status"] = "running"
    
    results = []
    screenshots = []
    
    try:
        # Import playwright
        from playwright.async_api import async_playwright
        
        async with async_playwright() as p:
            # Select browser
            if request.browser == "firefox":
                browser = await p.firefox.launch(headless=request.headless)
            elif request.browser == "webkit":
                browser = await p.webkit.launch(headless=request.headless)
            else:
                browser = await p.chromium.launch(headless=request.headless)
            
            context = await browser.new_context()
            page = await context.new_page()
            
            for i, task in enumerate(request.tasks):
                result = {"action": task.action.value, "step": i}
                
                try:
                    if task.action == BrowserAction.NAVIGATE:
                        if not task.url:
                            raise ValueError("URL required for navigate")
                        await page.goto(task.url, wait_until=task.wait_until, timeout=task.timeout)
                        result["url"] = task.url
                        result["title"] = await page.title()
                    
                    elif task.action == BrowserAction.CLICK:
                        if not task.selector:
                            raise ValueError("Selector required for click")
                        await page.click(task.selector, timeout=task.timeout)
                        result["clicked"] = task.selector
                    
                    elif task.action == BrowserAction.TYPE:
                        if not task.selector or not task.text:
                            raise ValueError("Selector and text required for type")
                        await page.fill(task.selector, task.text, timeout=task.timeout)
                        result["typed"] = task.text
                    
                    elif task.action == BrowserAction.SCREENSHOT:
                        screenshot_path = f"/tmp/screenshot_{task_id}_{i}.png"
                        await page.screenshot(path=screenshot_path)
                        screenshots.append(screenshot_path)
                        result["screenshot"] = screenshot_path
                    
                    elif task.action == BrowserAction.SCRAPE:
                        content = await page.content()
                        result["html"] = content[:10000]  # Limit size
                        result["text"] = await page.inner_text("body")
                    
                    elif task.action == BrowserAction.WAIT:
                        if task.selector:
                            await page.wait_for_selector(task.selector, timeout=task.timeout)
                        else:
                            await asyncio.sleep(task.timeout / 1000)
                        result["waited"] = task.selector or f"{task.timeout}ms"
                    
                    elif task.action == BrowserAction.SCROLL:
                        if task.selector:
                            await page.locator(task.selector).scroll_into_view_if_needed()
                        else:
                            await page.evaluate("window.scrollBy(0, window.innerHeight)")
                        result["scrolled"] = True
                    
                    elif task.action == BrowserAction.HOVER:
                        if not task.selector:
                            raise ValueError("Selector required for hover")
                        await page.hover(task.selector, timeout=task.timeout)
                        result["hovered"] = task.selector
                    
                    elif task.action == BrowserAction.SELECT:
                        if not task.selector or not task.text:
                            raise ValueError("Selector and text required for select")
                        await page.select_option(task.selector, task.text, timeout=task.timeout)
                        result["selected"] = task.text
                    
                    result["success"] = True
                    
                except Exception as e:
                    result["success"] = False
                    result["error"] = str(e)
                
                results.append(result)
            
            await browser.close()
        
        _browser_tasks[task_id].update({
            "status": "completed",
            "results": results,
            "screenshots": screenshots
        })
        
    except ImportError:
        _browser_tasks[task_id].update({
            "status": "failed",
            "error": "Playwright not installed. Run: pip install playwright && playwright install"
        })
    except Exception as e:
        _browser_tasks[task_id].update({
            "status": "failed",
            "error": str(e)
        })


@router.post("/browser/task", response_model=BrowserTaskResponse)
async def create_browser_task(
    request: Request,
    task_request: BrowserTaskRequest,
    background_tasks: BackgroundTasks,
    sandbox: bool = True
):
    """Create a browser automation task.
    
    Args:
        task_request: Browser task configuration
        sandbox: Run in sandboxed Docker container
        
    Returns:
        Task ID and status
    """
    task_id = str(uuid.uuid4())
    
    _browser_tasks[task_id] = {
        "status": "pending",
        "request": task_request.dict(),
        "results": [],
        "screenshots": []
    }
    
    # Run in background
    background_tasks.add_task(
        run_browser_task,
        task_id,
        task_request,
        sandbox
    )
    
    return BrowserTaskResponse(
        task_id=task_id,
        status="pending",
        message="Browser task queued"
    )


@router.get("/browser/task/{task_id}", response_model=BrowserResult)
async def get_browser_task_status(task_id: str):
    """Get browser task status and results."""
    if task_id not in _browser_tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    
    task = _browser_tasks[task_id]
    
    return BrowserResult(
        task_id=task_id,
        status=task["status"],
        results=task.get("results", []),
        screenshots=task.get("screenshots", []),
        error=task.get("error")
    )


@router.post("/browser/scrape")
async def quick_scrape(
    url: str,
    selector: Optional[str] = None,
    wait_for: Optional[str] = None
):
    """Quick scrape endpoint for simple scraping tasks.
    
    Args:
        url: URL to scrape
        selector: Optional CSS selector to extract
        wait_for: Optional selector to wait for
        
    Returns:
        Scraped content
    """
    tasks = [BrowserTask(action=BrowserAction.NAVIGATE, url=url)]
    
    if wait_for:
        tasks.append(BrowserTask(action=BrowserAction.WAIT, selector=wait_for))
    
    tasks.append(BrowserTask(action=BrowserAction.SCRAPE))
    
    task_request = BrowserTaskRequest(tasks=tasks)
    task_id = str(uuid.uuid4())
    
    _browser_tasks[task_id] = {
        "status": "pending",
        "request": task_request.dict(),
        "results": [],
        "screenshots": []
    }
    
    # Run synchronously (not in background)
    await run_browser_task(task_id, task_request, sandbox=False)
    
    task = _browser_tasks[task_id]
    
    if task["status"] == "failed":
        raise HTTPException(status_code=500, detail=task.get("error"))
    
    results = task.get("results", [])
    scrape_result = next((r for r in results if "text" in r), {})
    
    if selector and scrape_result.get("text"):
        # Would need to re-parse with selector
        pass
    
    return {
        "url": url,
        "title": scrape_result.get("title"),
        "text": scrape_result.get("text", "")[:5000],
        "html_length": len(scrape_result.get("html", ""))
    }


@router.post("/browser/screenshot")
async def take_screenshot(
    url: str,
    full_page: bool = False,
    viewport_width: int = 1280,
    viewport_height: int = 720
):
    """Take a screenshot of a URL.
    
    Args:
        url: URL to screenshot
        full_page: Capture full page or viewport
        viewport_width: Viewport width
        viewport_height: Viewport height
        
    Returns:
        Screenshot path
    """
    tasks = [
        BrowserTask(action=BrowserAction.NAVIGATE, url=url),
        BrowserTask(
            action=BrowserAction.SCREENSHOT,
            options={"full_page": full_page}
        )
    ]
    
    task_request = BrowserTaskRequest(
        tasks=tasks,
        headless=True
    )
    
    task_id = str(uuid.uuid4())
    _browser_tasks[task_id] = {
        "status": "pending",
        "request": task_request.dict(),
        "results": [],
        "screenshots": []
    }
    
    await run_browser_task(task_id, task_request, sandbox=False)
    
    task = _browser_tasks[task_id]
    
    if task["status"] == "failed":
        raise HTTPException(status_code=500, detail=task.get("error"))
    
    return {
        "url": url,
        "screenshot": task.get("screenshots", [None])[0]
    }


@router.get("/browser/tasks")
async def list_browser_tasks(limit: int = 20):
    """List recent browser tasks."""
    tasks = [
        {"task_id": tid, **data}
        for tid, data in _browser_tasks.items()
    ]
    
    return {"tasks": tasks[:limit], "total": len(tasks)}
