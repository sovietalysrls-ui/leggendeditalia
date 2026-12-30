#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rigenera le tavole critiche con il nuovo workflow permanente (ERA_FIX + FIGURE_FIX automatici)."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from generate_images import BASE, ERA_FIX, FIGURE_FIX, FIGURE_RE, STYLE

CRITICHE = [
    ('cranio_ospedale', [2, 3, 4, 11]),
    ('ultima_cena', [7]),
    ('moise', [5, 9]),
]

for slug, nums in CRITICHE:
    p = f"{BASE}/output/{slug}/sceneggiatura.json"
    j = json.load(open(p, encoding='utf-8'))
    for t in j['tavole']:
        if t['n'] in nums:
            print(f"Da rifare: {slug} tavola {t['n']}")
