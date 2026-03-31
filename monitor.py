#!/usr/bin/env python3
"""Terminal TUI for live temperature and cooler monitoring."""

import os
import sys
import subprocess
import threading
import termios
import tty
import time
from collections import deque
from enum import IntEnum
from pathlib import Path

from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.panel import Panel
from rich.text import Text


class Mode(IntEnum):
    MINIMAL = 0
    STANDARD = 1
    FULL = 2

MODE_NAMES = {
    Mode.MINIMAL: "Minimal",
    Mode.STANDARD: "Standard",
    Mode.FULL: "Full",
}

PROFILES = {
    "silent": {
        "fan": "20 20 25 25 30 30 35 40 40 55 45 70",
        "pump": "20 30 25 35 30 40 35 50 40 65 45 80",
    },
    "performance": {
        "fan": "20 30 25 45 30 60 35 75 40 90 45 100",
        "pump": "20 50 25 60 30 75 35 85 40 95 45 100",
    },
}
PROFILE_NAMES = list(PROFILES.keys())

GRAPH_WIDTH = 60
GRAPH_HEIGHT = 8
GRAPH_MAXLEN = GRAPH_WIDTH  # one sample per column

current_mode = Mode.MINIMAL
current_profile = None  # None = unknown/unchanged since monitor started
profile_status = ""  # status message after switching
running = True
liquid_history = deque(maxlen=GRAPH_MAXLEN)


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
    hwmon = find_hwmon("k10temp")
    if not hwmon:
        return None
    try:
        return int((hwmon / "temp1_input").read_text().strip()) / 1000.0
    except OSError:
        return None


def read_liquid_temp():
    hwmon = find_hwmon("kraken2023")
    if not hwmon:
        return None
    try:
        return int((hwmon / "temp1_input").read_text().strip()) / 1000.0
    except OSError:
        return None


def c_to_f(c):
    return c * 9.0 / 5.0 + 32.0


def fmt_temp(c):
    if c is None:
        return "--"
    return f"{c_to_f(c):.1f} F"


def parse_liquidctl_status():
    """Run liquidctl status and parse key-value pairs."""
    try:
        result = subprocess.run(
            ["liquidctl", "status"],
            capture_output=True, text=True, timeout=10,
        )
        raw = result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return {}, ""

    pairs = {}
    for line in raw.splitlines():
        # Strip tree chars: lines look like "├── Key    value  unit"
        cleaned = line
        for ch in ("├──", "└──", "│"):
            cleaned = cleaned.replace(ch, "")
        cleaned = cleaned.strip()
        if not cleaned:
            continue
        # Skip header line (no numeric value)
        parts = cleaned.rsplit(None, 2)
        if len(parts) >= 3:
            key = parts[0].strip()
            # Handle multi-word keys like "Liquid temperature", "Pump speed"
            # Re-split: everything before the last two tokens is the key
            tokens = cleaned.split()
            # value is second-to-last, unit is last
            try:
                val = float(tokens[-2])
                unit = tokens[-1]
                key = " ".join(tokens[:-2])
                pairs[key] = (val, unit)
            except (ValueError, IndexError):
                pass

    return pairs, raw


BLOCK_CHARS = " ▁▂▃▄▅▆▇█"


def render_graph(history, height=GRAPH_HEIGHT):
    """Render a line graph using block characters with box outline. Returns list of strings."""
    if len(history) < 2:
        return ["[dim]Collecting data...[/]"]

    values = list(history)
    lo = min(values) - 1
    hi = max(values) + 1
    if hi == lo:
        hi = lo + 1

    width = len(values)
    graph_rows = []
    for row in range(height - 1, -1, -1):
        row_bottom = lo + (hi - lo) * row / height
        row_top = lo + (hi - lo) * (row + 1) / height
        chars = []
        for v in values:
            if v >= row_top:
                chars.append(BLOCK_CHARS[8])
            elif v <= row_bottom:
                chars.append(" ")
            else:
                frac = (v - row_bottom) / (row_top - row_bottom)
                idx = max(0, min(8, int(frac * 8)))
                chars.append(BLOCK_CHARS[idx])
        # Pad to consistent width
        row_str = "".join(chars).ljust(GRAPH_WIDTH)
        graph_rows.append(row_str)

    # Build outlined output
    hi_label = f"{hi:.0f}F"
    lo_label = f"{lo:.0f}F"
    lines = []
    lines.append(f"{hi_label:>5} ┌{'─' * GRAPH_WIDTH}┐")
    for i, row_str in enumerate(graph_rows):
        if i == 0:
            lines.append(f"      │{row_str}│")
        elif i == len(graph_rows) - 1:
            lines.append(f"      │{row_str}│")
        else:
            lines.append(f"      │{row_str}│")
    lines.append(f"{lo_label:>5} └{'─' * GRAPH_WIDTH}┘")

    # Time axis
    total_secs = (len(values) - 1) * 5
    time_label = f"{total_secs}s ago"
    pad = GRAPH_WIDTH - len("now") - len(time_label)
    if pad < 1:
        pad = 1
    lines.append(f"       {time_label}{' ' * pad}now")

    return lines


def build_display():
    cpu_c = read_cpu_temp()
    liquid_c = read_liquid_temp()

    # Track liquid temp history in F
    if liquid_c is not None:
        liquid_history.append(c_to_f(liquid_c))

    if current_mode == Mode.FULL:
        pairs, raw = parse_liquidctl_status()
    elif current_mode == Mode.STANDARD:
        pairs, _ = parse_liquidctl_status()
    else:
        pairs = {}

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("label", style="bold cyan", min_width=20)
    table.add_column("value", style="bold white")

    table.add_row("CPU Temperature", f"[bold red]{fmt_temp(cpu_c)}[/]")
    table.add_row("Liquid Temperature", f"[bold blue]{fmt_temp(liquid_c)}[/]")

    if current_mode >= Mode.STANDARD:
        pump_speed = pairs.get("Pump speed")
        pump_duty = pairs.get("Pump duty")
        fan_speed = pairs.get("Fan speed")
        fan_duty = pairs.get("Fan duty")

        table.add_row("", "")
        table.add_row(
            "Pump Speed",
            f"{pump_speed[0]:.0f} {pump_speed[1]}" if pump_speed else "--",
        )
        table.add_row(
            "Pump Duty",
            f"{pump_duty[0]:.0f}{pump_duty[1]}" if pump_duty else "--",
        )
        table.add_row(
            "Fan Speed",
            f"{fan_speed[0]:.0f} {fan_speed[1]}" if fan_speed else "--",
        )
        table.add_row(
            "Fan Duty",
            f"{fan_duty[0]:.0f}{fan_duty[1]}" if fan_duty else "--",
        )

    if current_mode == Mode.FULL:
        table.add_row("", "")
        table.add_row("[dim]Raw liquidctl output:[/]", "")
        for line in raw.splitlines():
            table.add_row("", f"[dim]{line}[/]")

    # Liquid temp graph
    table.add_row("", "")
    graph_lines = render_graph(liquid_history)
    table.add_row("[bold cyan]Liquid Temp[/]", "")
    for line in graph_lines:
        table.add_row("", f"[blue]{line}[/]")

    # Profile row
    if current_profile:
        profile_display = f"[bold green]{current_profile}[/]{profile_status}"
    else:
        profile_display = "[dim]none[/]"
    table.add_row("", "")
    table.add_row("Profile", profile_display)

    mode_label = MODE_NAMES[current_mode]
    subtitle = "[dim]v: cycle view | p: cycle profile | Ctrl+C: quit[/]"
    panel = Panel(
        table,
        title=f"[bold]Cooler Monitor[/] [dim]({mode_label})[/]",
        subtitle=subtitle,
        border_style="bright_blue",
        padding=(1, 2),
    )
    return panel


def apply_profile(name):
    """Apply a fan/pump profile via liquidctl."""
    global current_profile, profile_status
    profile = PROFILES[name]
    try:
        subprocess.run(
            ["liquidctl", "set", "fan", "speed"] + profile["fan"].split(),
            capture_output=True, timeout=10,
        )
        subprocess.run(
            ["liquidctl", "set", "pump", "speed"] + profile["pump"].split(),
            capture_output=True, timeout=10,
        )
        current_profile = name
        profile_status = ""
    except (subprocess.TimeoutExpired, FileNotFoundError):
        profile_status = "  [red](failed to apply)[/]"


def cycle_profile():
    """Cycle to the next profile."""
    if current_profile is None:
        idx = 0
    else:
        idx = (PROFILE_NAMES.index(current_profile) + 1) % len(PROFILE_NAMES)
    apply_profile(PROFILE_NAMES[idx])


def key_listener():
    """Listen for keypresses in cbreak terminal mode."""
    global current_mode, running
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        while running:
            ch = sys.stdin.read(1)
            if ch in ("v", "V"):
                current_mode = Mode((current_mode + 1) % 3)
            elif ch in ("p", "P"):
                cycle_profile()
            elif ch == "\x03":  # Ctrl+C
                running = False
                break
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def main():
    if os.geteuid() != 0:
        print("This script needs root. Re-running with sudo...")
        os.execvp("sudo", ["sudo", sys.executable] + sys.argv)

    console = Console()

    listener = threading.Thread(target=key_listener, daemon=True)
    listener.start()

    try:
        with Live(build_display(), console=console, refresh_per_second=1, screen=True) as live:
            while running:
                live.update(build_display())
                time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        console.print("\n[dim]Monitor stopped.[/]")


if __name__ == "__main__":
    main()
