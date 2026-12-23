"""Optional live Chromium smoke test. Requires playwright and Chromium on PATH."""
import os, subprocess, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as d:
    env=os.environ|{"LEAD_DB":d+"/browser.db"}
    server=subprocess.Popen(["python","-m","uvicorn","app:app","--host","127.0.0.1","--port","8765"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for i in range(40):
            try:
                urllib.request.urlopen("http://127.0.0.1:8765/api/health",timeout=1).close()
                break
            except OSError:time.sleep(.15)
        else:raise RuntimeError("Server not ready")
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM","/usr/bin/chromium"),args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":1440,"height":1000})
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto("http://127.0.0.1:8765/")
            page.get_by_role("button",name="Load sample cases").click()
            page.wait_for_function("document.querySelector('#total').textContent==='5'")
            page.get_by_role("button",name="Load sample cases").click()
            page.get_by_text("Sample events loaded.",exact=False).wait_for()
            assert page.locator("#total").inner_text()=="5"
            page.locator(".lead").filter(has_text="Avery").click()
            page.get_by_role("button",name="Approve to outbox").click()
            page.wait_for_function("document.querySelector('#approved').textContent==='1'")
            assert "avery@example.com" in page.locator("#outlist").inner_text()
            page.locator(".lead").filter(has_text="Jordan").click()
            page.get_by_text("Proposed follow-up",exact=True).wait_for()
            page.screenshot(path="benchmarks/desktop-preview.png",full_page=True)
            mobile=browser.new_page(viewport={"width":390,"height":844})
            mobile.goto("http://127.0.0.1:8765/")
            mobile.wait_for_function("document.querySelector('#total').textContent==='5'")
            assert mobile.evaluate("document.documentElement.scrollWidth<=innerWidth"),"Mobile horizontal overflow"
            assert not errors,errors
            print("Browser smoke PASS: sample ingest, replay, review, outbox, mobile sizing")
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
