#!/usr/bin/env python3
# This file is part of hl2270dw-macos.
#
# Added in V2, December 2026 (see NOTICE).
#
# hl2270dw-macos is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.

"""Measures how long rastertohl2270dw takes to write its first byte and to
finish when the CUPS side channel (fd 4) never answers SNMP, as with a
printer that does not respond. No network access.

Usage: latency_sim.py RASTER FILTER [FILTER...]
"""
import os, socket, subprocess, sys, time, select
# Simulated CUPS backend side channel on fd 4 that never answers SNMP.
def run(exe, ras):
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    def pre():
        os.dup2(b.fileno(), 4)
    p = subprocess.Popen([exe, '1', 'j', 'T', '1', '', ras], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, preexec_fn=pre, pass_fds=(b.fileno(),))
    b.close()
    t0 = time.monotonic(); first = None
    while True:
        r, _, _ = select.select([p.stdout], [], [], 0.05)
        if r:
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk: break
            if first is None: first = time.monotonic() - t0
    p.wait(); total = time.monotonic() - t0
    a.close()
    return first, total
for exe in sys.argv[2:]:
    f, t = run(exe, sys.argv[1])
    print('%-60s first byte %.2fs  total %.2fs' % (exe, f, t))
