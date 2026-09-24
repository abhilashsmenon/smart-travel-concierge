import os
import glob
import time
import subprocess
from playwright.sync_api import sync_playwright

FRONTEND_URL = "https://smart-travel-frontend-88144354193.us-east1.run.app"
RECORDINGS_DIR = "demo_recordings"
ARTIFACTS_DIR = "/config/.gemini/antigravity/brain/624705d8-d255-484b-9481-d18e8ad05990"
FINAL_VIDEO_PATH = os.path.join(ARTIFACTS_DIR, "demo_recording.mp4")

os.makedirs(RECORDINGS_DIR, exist_ok=True)
os.makedirs(ARTIFACTS_DIR, exist_ok=True)

print("Starting Playwright demo recording...")

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--no-sandbox", "--disable-setuid-sandbox"]
    )
    context = browser.new_context(
        viewport={"width": 1280, "height": 800},
        record_video_dir=RECORDINGS_DIR,
        record_video_size={"width": 1280, "height": 800}
    )

    page = context.new_page()

    print(f"Navigating to {FRONTEND_URL}...")
    page.goto(FRONTEND_URL, wait_until="networkidle")
    time.sleep(2)

    # 1. Click prompt chip 1: Tokyo weather & attractions
    print("Clicking prompt chip 1...")
    page.click(".chip:has-text('Tokyo')")
    time.sleep(8)  # Wait for agent stream/response

    # 2. Type custom prompt for Kyoto luxury hotels
    print("Sending prompt for Kyoto hotels...")
    page.fill("#input", "Recommend 3 top luxury ryokan hotels in Kyoto")
    time.sleep(1)
    page.click("#form button")
    time.sleep(8)

    # 3. Type video generation prompt
    print("Sending prompt for video generation...")
    page.fill("#input", "Generate a short travel video clip of Tokyo Tower at night")
    time.sleep(1)
    page.click("#form button")
    time.sleep(14)  # Wait for video tool execution and response

    print("Demo interaction completed. Closing browser context...")
    context.close()
    browser.close()

# Find recorded webm file
webm_files = glob.glob(os.path.join(RECORDINGS_DIR, "*.webm"))
if not webm_files:
    raise RuntimeError("No recorded video found in demo_recordings directory.")

# Get newest webm file
raw_webm = sorted(webm_files, key=os.path.getmtime)[-1]
print(f"Recorded video found: {raw_webm}")

# Combine video and upbeat lo-fi audio with ffmpeg
cmd = [
    "ffmpeg", "-y",
    "-i", raw_webm,
    "-i", "lofi_background.wav",
    "-c:v", "libx264",
    "-preset", "fast",
    "-crf", "22",
    "-c:a", "aac",
    "-b:a", "192k",
    "-shortest",
    FINAL_VIDEO_PATH
]

print(f"Combining video and audio into {FINAL_VIDEO_PATH}...")
subprocess.run(cmd, check=True)

print(f"Demo video successfully created at {FINAL_VIDEO_PATH}!")
