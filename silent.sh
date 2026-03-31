#!/bin/bash
# Silent mode - low fan/pump speeds, prioritizes quiet operation

liquidctl initialize
liquidctl set fan speed 20 20 25 25 30 30 35 40 40 55 45 70
liquidctl set pump speed 20 30 25 35 30 40 35 50 40 65 45 80

echo "Kraken AIO set to silent mode"
liquidctl status
