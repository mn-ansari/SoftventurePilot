import os
import socket
import subprocess
import threading
import time

import uvicorn
from playwright.sync_api import expect, sync_playwright

from apps.api.main import create_app
from bot.core.db import connect, migrate
from bot.core.owner import set_password
from bot.core.queue import tick


def test_dashboard_four_target_demo(tmp_path, moment):
    migrate(tmp_path)
    with connect(tmp_path, write=True) as db:
        set_password(db, "local-fixture-password")
    app = create_app(tmp_path, lambda: moment[0])
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            video = tmp_path / "sample.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=teal:s=64x96:r=5:d=0.4",
                    "-c:v",
                    "libx264",
                    str(video),
                ],
                check=True,
            )
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    channel=os.getenv("PLAYWRIGHT_CHANNEL") or None
                )
                page = browser.new_page()
                outside = []

                def local_only(route):
                    if route.request.url.startswith(origin + "/"):
                        route.continue_()
                    else:
                        outside.append(route.request.url)
                        route.abort()

                page.route("**/*", local_only)
                page.goto(origin)
                page.get_by_label("Local password").fill("local-fixture-password")
                page.get_by_role("button", name="Sign in").click()
                page.get_by_label("Photo or video").set_input_files(video)
                page.get_by_label("Brief", exact=True).fill(
                    "Show how customers can book a salon appointment."
                )
                page.get_by_role("link", name="Queue", exact=True).click()
                expect(page.get_by_text("No posts yet")).to_be_visible()
                page.get_by_role("link", name="Compose", exact=True).click()
                expect(page.get_by_label("Brief", exact=True)).to_have_value(
                    "Show how customers can book a salon appointment."
                )
                page.get_by_role("button", name="Prepare draft").click()
                page.get_by_role("button", name="Edit content or accounts").click()
                expect(page.get_by_text("sample.mp4", exact=True)).to_be_visible()
                expect(page.get_by_label("Brief", exact=True)).to_have_value(
                    "Show how customers can book a salon appointment."
                )
                page.get_by_role("button", name="Prepare draft").click()
                page.get_by_label("Preview destination").select_option(
                    label="TikTok · @softventures (business)"
                )
                page.get_by_label("Audience").select_option("private")
                page.get_by_role("button", name="Save edits").click()
                page.get_by_role("button", name="Review & schedule").click()
                page.get_by_label("Schedule for later").check()
                page.get_by_label("Schedule in Pakistan").fill("2027-01-15T19:00")
                page.get_by_label("I confirm media rights").check()
                page.get_by_role(
                    "button", name="Schedule 3 simulated posts and 1 manual export"
                ).click()
                expect(page.get_by_text("Simulation approved.", exact=False)).to_be_visible()
                page.get_by_role("link", name="View queue").click()
                page.locator(".campaign > summary").click()
                expect(
                    page.get_by_text("Publishing is paused. Check", exact=False).first
                ).to_be_visible()
                page.get_by_role("button", name="Resume dispatch").click()
                expect(page.get_by_role("button", name="Pause dispatch")).to_be_visible()
                moment[0] = moment[0].replace(hour=14)
                tick(tmp_path, lambda: moment[0])
                page.get_by_role("button", name="Refresh history").click()
                expect(page.get_by_text("Simulated publication", exact=False)).to_have_count(3)
                expect(page.get_by_role("link", name="Download manual export")).to_have_count(1)
                page.get_by_text("Save a publishing profile", exact=True).click()
                profile = page.locator("form.profile")
                profile.get_by_label("Facebook", exact=False).check()
                profile.get_by_label("I checked the simulated result.", exact=False).check()
                profile.get_by_role("button", name="Enable simulated profile").click()
                page.get_by_role("link", name="Settings", exact=True).click()
                expect(page.get_by_text("Publishing profile enabled")).to_be_visible()
                page.get_by_label("Profile media").set_input_files(video)
                page.get_by_label("I checked this content", exact=False).check()
                page.get_by_role("button", name="Upload and publish", exact=False).click()
                expect(page.get_by_text("Simulation queued.")).to_be_visible()
                expect(page.locator(".campaign > summary")).to_have_count(2)
                page.set_viewport_size({"width": 375, "height": 812})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not outside
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)
