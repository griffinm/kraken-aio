#!/bin/bash
# Performance mode - aggressive fan/pump curve for max cooling

liquidctl initialize
liquidctl set fan speed 20 30 25 45 30 60 35 75 40 90 45 100
liquidctl set pump speed 20 50 25 60 30 75 35 85 40 95 45 100

echo "Kraken AIO set to performance mode"
liquidctl status
