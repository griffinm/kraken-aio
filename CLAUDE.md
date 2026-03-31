# AIO Cooler Utilities

Monitoring and control tools for an NZXT Kraken 2023 AIO liquid cooler on an AMD system (k10temp).

## Files

- `monitor.py` — Rich TUI for live CPU/liquid temps, pump/fan speeds, and a liquid temp graph. Keybinds: `v` cycles view mode (Minimal/Standard/Full), `p` cycles fan profile, Ctrl+C quits. Refreshes every 5s.
- `lcd_monitor.py` — Renders CPU and liquid temps to the Kraken's built-in 240x240 LCD via `liquidctl set lcd screen`. Uses Pillow for image generation.
- `silent.sh` / `performance.sh` — One-shot scripts to apply fan/pump curves via `liquidctl`.

## Dependencies

- Python: `rich`, `Pillow`
- System: `liquidctl` (must be on PATH)
- Hardware sensors: `k10temp` (CPU), `kraken2023` (liquid) exposed via `/sys/class/hwmon`

## Notes

- All scripts require root (they auto-elevate with `sudo` if needed).
- Temps are displayed in Fahrenheit.
- Fan/pump profiles are defined as liquidctl temp-duty pairs (°C thresholds, % duty).
