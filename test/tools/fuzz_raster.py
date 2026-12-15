#!/usr/bin/env python3
# This file is part of hl2270dw-macos.
#
# Added in V2, December 2026 (see NOTICE).
#
# hl2270dw-macos is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.

"""Mutation fuzzer for rastertohl2270dw.

Usage: fuzz_raster.py FILTER [--count N] [--seed S] [--crashes DIR]

Builds a few small valid rasters, then runs the filter on N mutated
copies: header fields set to boundary values, random byte flips,
truncation, inserted junk, a swapped sync word, and combinations. Every
run must end with exit status 0 or 1 and no assertion, signal, timeout
or sanitizer report. Failing inputs are saved to DIR. Build the filter
with -DHL2270DW_SANITIZE=address,undefined to catch memory errors.
"""

import argparse
import os
import random
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rastergen  # noqa: E402

HEADER = 1796
# Offsets of the uint32 header fields the filter or libcups look at.
FIELDS = {
    'Duplex': 272, 'HWResolution[0]': 276, 'HWResolution[1]': 280,
    'NumCopies': 340, 'PageSize[0]': 352, 'PageSize[1]': 356,
    'Tumble': 368, 'cupsWidth': 372, 'cupsHeight': 376,
    'cupsMediaType': 380, 'cupsBitsPerColor': 384, 'cupsBitsPerPixel': 388,
    'cupsBytesPerLine': 392, 'cupsColorOrder': 396, 'cupsColorSpace': 400,
    'cupsCompression': 404, 'cupsNumColors': 420,
}
INTERESTING = [0, 1, 2, 3, 7, 8, 255, 256, 999, 1000, 1440, 1441, 2400, 2401,
               4096, 8000, 8001, 10000, 16350, 65535, 65536, 100000, 100001,
               0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF]


def base_rasters():
    out = []
    for size, res, pages, duplex in (('A6', 300, 1, False),
                                     ('Letter', 300, 2, True),
                                     ('3x5', 600, 1, False),
                                     ('EnvPRC5Rotated', 300, 1, False)):
        w_pt, h_pt = rastergen.PAPER[size]
        data = b'3SaR'
        for p in range(1, pages + 1):
            hdr, w, h, bpl = rastergen.build_header(
                width_pt=w_pt, height_pt=h_pt, res=res, bits=1,
                size_name=size, duplex=duplex, tumble=False, media_type=1,
                position=7, copies=1, ints={})
            data += hdr + b''.join(rastergen.page_rows(w, h, res, 1, bpl,
                                                       'test', p))
        out.append(data)
    return out


def header_offsets(data):
    """Offsets of page headers, assuming the unmutated layout."""
    offs = []
    pos = 4
    while pos + HEADER <= len(data):
        offs.append(pos)
        bpl, height = struct.unpack_from('<II', data, pos + 392)[0], \
            struct.unpack_from('<I', data, pos + 376)[0]
        pos += HEADER + bpl * height
    return offs


def mutate(rng, data):
    data = bytearray(data)
    ops = []
    for _ in range(rng.choice((1, 1, 1, 2, 3))):
        kind = rng.choice(('field', 'field', 'field', 'flip', 'truncate',
                           'insert', 'sync', 'shrink'))
        if kind == 'field':
            hdr = rng.choice(header_offsets(bytes(data)) or [4])
            name = rng.choice(list(FIELDS))
            val = (rng.choice(INTERESTING) if rng.random() < 0.8
                   else rng.getrandbits(32))
            if hdr + FIELDS[name] + 4 <= len(data):
                struct.pack_into('<I', data, hdr + FIELDS[name], val)
            ops.append('%s=%d' % (name, val))
        elif kind == 'flip':
            n = rng.randint(1, 64)
            for _ in range(n):
                i = rng.randrange(len(data))
                data[i] ^= 1 << rng.randrange(8)
            ops.append('flip%d' % n)
        elif kind == 'truncate':
            cut = rng.randrange(len(data))
            del data[cut:]
            ops.append('cut@%d' % cut)
        elif kind == 'insert':
            i = rng.randrange(len(data) + 1)
            junk = bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 300)))
            data[i:i] = junk
            ops.append('ins%d@%d' % (len(junk), i))
        elif kind == 'sync':
            data[0:4] = rng.choice((b'2SaR', b'RaS2', b'RaS3', b'3SaR',
                                    b'RaSt', b'tSaR', b'\0\0\0\0'))
            ops.append('sync=%r' % bytes(data[0:4]))
        elif kind == 'shrink':
            # A smaller page that still claims the original size.
            hdr = rng.choice(header_offsets(bytes(data)) or [4])
            if hdr + 400 <= len(data):
                struct.pack_into('<I', data, hdr + 376, rng.randint(0, 50))
            ops.append('shrink')
        if len(data) < 4:
            break
    return bytes(data), ' '.join(ops)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('filter')
    ap.add_argument('--count', type=int, default=300)
    ap.add_argument('--seed', type=int, default=2270)
    ap.add_argument('--crashes', default='fuzz-crashes')
    ap.add_argument('--timeout', type=float, default=60)
    a = ap.parse_args()

    rng = random.Random(a.seed)
    bases = base_rasters()
    env = dict(os.environ)
    env.pop('PPD', None)
    env.setdefault('ASAN_OPTIONS', 'abort_on_error=0:detect_leaks=1')
    env.setdefault('UBSAN_OPTIONS', 'print_stacktrace=1:halt_on_error=1')
    counts = {0: 0, 1: 0}
    bad = []
    for i in range(a.count):
        data, ops = mutate(rng, rng.choice(bases))
        try:
            p = subprocess.run([a.filter, '1', 'fuzz', 'fuzz', '1', ''],
                               input=data, capture_output=True,
                               timeout=a.timeout, env=env, close_fds=True)
            rc = p.returncode
            err = p.stderr.decode('utf-8', 'replace')
        except subprocess.TimeoutExpired:
            rc, err = 'timeout', ''
        problem = None
        if rc not in (0, 1):
            problem = 'exit %s' % rc
        elif ('Sanitizer' in err or 'runtime error' in err
              or 'Assertion' in err or 'terminate called' in err):
            problem = 'diagnostic'
        if problem:
            os.makedirs(a.crashes, exist_ok=True)
            path = os.path.join(a.crashes, 'case-%04d.ras' % i)
            with open(path, 'wb') as f:
                f.write(data)
            line = next((l for l in err.splitlines()
                         if 'Assertion' in l or 'ERROR: AddressSanitizer' in l
                         or 'runtime error' in l or 'terminate' in l), '')
            bad.append((i, problem, ops, line.strip()[:160]))
        else:
            counts[rc] += 1
    print('%d runs: %d exit 0, %d exit 1 (clean error), %d crash/abort/hang'
          % (a.count, counts[0], counts[1], len(bad)))
    for i, problem, ops, line in bad[:40]:
        print('  #%d %s [%s] %s' % (i, problem, ops, line))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
