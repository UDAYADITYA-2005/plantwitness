#!/usr/bin/env python3
"""First working Sarvam call: is this headline a workplace accident?"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plantwitness.judge import classify
from plantwitness.sarvam import connect

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Hindi and Tamil on a Windows terminal
r = classify(connect(), {"published": "2026-12-26", "text": "फैक्टरी में मशीन की चपेट में आने से कर्मचारी की मौत"})
print(f"Prism says: {r['kind']} (probability {r['p']:.2f}) -> {r['action']}")
