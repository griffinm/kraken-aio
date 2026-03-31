#!/usr/bin/env python3
"""Dual temp display for NZXT Kraken 2023 LCD — CPU + Liquid in °F."""

import os
import sys
import time
import signal
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LCD_SIZE = (240, 240)
UPDATE_INTERVAL = 5  # seconds
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BG_COLOR = (0, 0, 0)
LABEL_COLOR = (150, 150, 150)
CPU_COLOR = (255, 80, 60)
LIQUID_COLOR = (60, 160, 255)

running = True


def signal_handler(sig, frame):
    global running
    running = False


def find_hwmon(name):
    """Find hwmon path by sensor name (resilient to reboot reordering)."""
    for entry in Path("/sys/class/hwmon").iterdir():
        try:
            if (entry / "name").read_text().strip() == name:
                return entry
        except OSError:
            continue
    return None


def read_cpu_temp():
    """Read CPU temp from k10temp (Tctl) in millidegrees C."""
    hwmon = find_hwmon("k10temp")
    if not hwmon:
        return None
    try:
        return int((hwmon / "temp1_input").read_text().strip()) / 1000.0
    except OSError:
        return None


def read_liquid_temp():
    """Read liquid temp from kraken2023 hwmon in millidegrees C."""
    hwmon = find_hwmon("kraken2023")
    if not hwmon:
        return None
    try:
        return int((hwmon / "temp1_input").read_text().strip()) / 1000.0
    except OSError:
        return None


def c_to_f(c):
    return c * 9.0 / 5.0 + 32.0


def render_image(cpu_f, liquid_f):
    img = Image.new("RGB", LCD_SIZE, BG_COLOR)
    draw = ImageDraw.Draw(img)

    try:
        font_label = ImageFont.truetype(FONT_PATH, 22)
        font_temp = ImageFont.truetype(FONT_PATH, 64)
        font_unit = ImageFont.truetype(FONT_PATH, 24)
    except OSError:
        font_label = ImageFont.load_default()
        font_temp = font_label
        font_unit = font_label

    w, h = LCD_SIZE

    # CPU section (top half)
    cpu_text = f"{cpu_f:.0f}" if cpu_f is not None else "--"
    draw.text((w // 2, 18), "CPU", anchor="mt", fill=LABEL_COLOR, font=font_label)
    draw.text((w // 2 - 10, 68), cpu_text, anchor="mt", fill=CPU_COLOR, font=font_temp)
    draw.text((w // 2 + 55, 74), "°F", anchor="mt", fill=LABEL_COLOR, font=font_unit)

    # Divider
    draw.line([(30, h // 2), (w - 30, h // 2)], fill=(60, 60, 60), width=1)

    # Liquid section (bottom half)
    liquid_text = f"{liquid_f:.0f}" if liquid_f is not None else "--"
    draw.text((w // 2, 135), "LIQUID", anchor="mt", fill=LABEL_COLOR, font=font_label)
    draw.text((w // 2 - 10, 185), liquid_text, anchor="mt", fill=LIQUID_COLOR, font=font_temp)
    draw.text((w // 2 + 55, 191), "°F", anchor="mt", fill=LABEL_COLOR, font=font_unit)

    return img


def push_to_lcd(img_path):
    subprocess.run(
        ["liquidctl", "set", "lcd", "screen", "static", img_path],
        capture_output=True,
        timeout=10,
    )


def main():
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    if os.geteuid() != 0:
        print("This script needs root. Re-running with sudo...")
        os.execvp("sudo", ["sudo", sys.executable] + sys.argv)

    # Initialize device
    subprocess.run(["liquidctl", "initialize"], capture_output=True, timeout=10)

    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp_path = tmp.name
    tmp.close()

    print(f"Kraken LCD monitor started (updating every {UPDATE_INTERVAL}s)")
    print("Press Ctrl+C to stop")

    try:
        while running:
            cpu_c = read_cpu_temp()
            liquid_c = read_liquid_temp()

            cpu_f = c_to_f(cpu_c) if cpu_c is not None else None
            liquid_f = c_to_f(liquid_c) if liquid_c is not None else None

            img = render_image(cpu_f, liquid_f)
            img.save(tmp_path)
            push_to_lcd(tmp_path)

            status = f"CPU: {cpu_f:.0f}°F" if cpu_f else "CPU: --"
            status += f"  Liquid: {liquid_f:.0f}°F" if liquid_f else "  Liquid: --"
            print(f"\r{status}    ", end="", flush=True)

            time.sleep(UPDATE_INTERVAL)
    finally:
        os.unlink(tmp_path)
        print("\nStopped.")


if __name__ == "__main__":
    main()
