#!/usr/bin/env python3
# This file is part of hl2270dw-macos.
#
# Added in V2, December 2026 (see NOTICE).
#
# hl2270dw-macos is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.

"""Proves two builds of rastertohl2270dw write identical print streams.

Usage: compare_outputs.py REF_FILTER NEW_FILTER [--ppd PPD] [--work DIR]

Runs both filters on the same set of synthetic jobs (every paper size,
custom sizes, 300/600/1200 dpi, simplex and both duplex modes, copies,
media types, trays, first-page tray, blank-page skipping, every Brother
option, odd job titles, multi-page jobs that change settings) and
compares the output byte for byte. It also decodes both streams with
prndecode.py and compares the decoded commands and page bitmaps.

On Linux, time() is pinned with an LD_PRELOAD shim (fixed_time.c) so the
job-log timestamp matches; elsewhere that one PJL line is masked.
"""

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import prndecode  # noqa: E402

RASTERGEN = os.path.join(HERE, 'rastergen.py')
PAPER_SIZES = ['Letter', 'A4', 'Legal', 'Executive', 'A5', 'A5Rotated', 'A6',
               'ISOB5', 'ISOB6', 'Env10', 'EnvDL', 'EnvC5', 'EnvMonarch',
               '3x5', 'FanFoldGermanLegal', 'EnvPRC5Rotated', 'B5',
               'Postcard', 'EnvYou4', 'EnvChou3']


def cases():
    """(name, rastergen args or list of them, filter options, title)."""
    c = []
    for size in PAPER_SIZES:
        c.append(('size-%s' % size, ['--size', size, '--res', '300'], '', 'Doc'))
    for size in ['Letter', 'A4', 'Legal']:
        for res in ['600', '1200']:
            c.append(('%s-%s' % (size, res), ['--size', size, '--res', res],
                      '', 'Doc'))
    for wh in ['200x300', '400x500', '612x1355', '100x100', '600x200']:
        c.append(('custom-' + wh, ['--custom', wh, '--res', '300'], '', 'Doc'))
    c.append(('edge-600', ['--pattern', 'edge', '--res', '600'], '', 'Edge'))
    for dup in ['long', 'short']:
        c.append(('duplex-' + dup, ['--pages', '3', '--duplex', dup,
                                    '--res', '300'], '', 'Duplex'))
    c.append(('copies-3', ['--copies', '3', '--res', '300'], '', 'Copies'))
    for m in range(1, 13):
        c.append(('media-%d' % m, ['--media', str(m), '--res', '300',
                                   '--size', 'A6'], '', 'Media'))
    c.append(('blank-noskip', ['--pages', '4', '--blank-pages', '2,4',
                               '--res', '300', '--size', 'A6'], '', 'Blank'))
    c.append(('blank-skip', ['--pages', '4', '--blank-pages', '2,4',
                             '--res', '300', '--size', 'A6'],
              'BRSkipBlank=ON', 'Blank'))
    c.append(('all-blank-skip', ['--pages', '2', '--pattern', 'blank',
                                 '--res', '300', '--size', 'A6'],
              'BRSkipBlank=ON', 'Blank'))
    opts = [
        'TonerSaveMode=ON',
        'BRImproveOutput=BRLessPaperCurl',
        'BRImproveOutput=BRFixIntensity',
        'BRReduceGhost=ON',
        'BRSleepTime=10', 'BRSleepTime=Custom.42', 'BRSleepTime=999',
        'BRDensityAdjustment=-6', 'BRDensityAdjustment=6',
        'BRDensityAdjustment=Custom.2', 'BRDensityAdjustment=9',
        'InputSlot=Tray1', 'InputSlot=Manual', 'ManualFeed',
        'AP_FIRSTPAGE_InputSlot=Manual',
        'AP_FIRSTPAGE_InputSlot=Tray1 InputSlot=Manual',
        'AP_FIRSTPAGE_ManualFeed=true',
        'TonerSaveMode=ON BRReduceGhost=ON BRSleepTime=5 '
        'BRDensityAdjustment=-2 BRImproveOutput=BRFixIntensity',
    ]
    for i, o in enumerate(opts):
        c.append(('opt-%02d' % i, ['--pages', '3', '--res', '300',
                                   '--size', 'A6'], o, 'Options'))
    c.append(('title-quotes', ['--res', '300', '--size', 'A6'], '',
              'He said "hi" \\ caf\u00e9 \x01' + 'x' * 120))
    c.append(('title-empty', ['--res', '300', '--size', 'A6'], '', ''))
    # Pages that change settings mid-job (new PJL section).
    c.append(('mixed', [['--size', 'Letter', '--res', '300'],
                        ['--size', 'A4', '--res', '600'],
                        ['--size', 'A4', '--res', '600', '--duplex', 'long'],
                        ['--size', 'A6', '--res', '300', '--media', '3']],
              'TonerSaveMode=ON', 'Mixed'))
    return c


def make_raster(path, gen):
    if isinstance(gen[0], list):
        data = b''
        for i, g in enumerate(gen):
            part = path + '.%d' % i
            subprocess.run([sys.executable, RASTERGEN, part] + g, check=True)
            with open(part, 'rb') as f:
                chunk = f.read()
            os.unlink(part)
            data += chunk if i == 0 else chunk[4:]
        with open(path, 'wb') as f:
            f.write(data)
    else:
        subprocess.run([sys.executable, RASTERGEN, path] + gen, check=True)


def build_shim(work):
    if not sys.platform.startswith('linux'):
        return None
    so = os.path.join(work, 'fixed_time.so')
    cc = os.environ.get('CC', 'cc')
    r = subprocess.run([cc, '-shared', '-fPIC', '-o', so,
                        os.path.join(HERE, 'fixed_time.c')])
    return so if r.returncode == 0 else None


def run_filter(exe, raster, options, title, ppd, shim):
    env = dict(os.environ)
    env.pop('PPD', None)
    if ppd:
        env['PPD'] = ppd
    if shim:
        env['LD_PRELOAD'] = shim
        env['FIXED_TIME'] = '1792556435'
    p = subprocess.run([exe, '7', 'john', title, '1', options, raster],
                       capture_output=True, env=env, close_fds=True)
    return p.returncode, p.stdout, p.stderr.decode('utf-8', 'replace')


def mask(data):
    return re.sub(rb'@PJL PRINTLOG ITEM = 2,[^\n]*\n',
                  b'@PJL PRINTLOG ITEM = 2,<time>\n', data)


def decoded_digest(data):
    s = prndecode.decode(data)
    h = hashlib.sha256()
    for line in s.pjl:
        h.update(line if isinstance(line, bytes) else str(line).encode())
    h.update(repr(s.commands).encode())
    for p in s.pages:
        for line in p.normalized():
            h.update(line + b'\n')
        h.update(b'\f')
    return h.hexdigest(), len(s.pages)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ref')
    ap.add_argument('new')
    ap.add_argument('--ppd')
    ap.add_argument('--work')
    a = ap.parse_args()
    work = a.work or tempfile.mkdtemp(prefix='hlcmp-')
    os.makedirs(work, exist_ok=True)
    shim = build_shim(work)
    print('mode: %s' % ('byte-for-byte (time pinned)' if shim
                        else 'byte-for-byte except the job-log time line'))
    bad = 0
    total_bytes = 0
    for name, gen, options, title in cases():
        ras = os.path.join(work, name + '.ras')
        if not os.path.exists(ras):
            make_raster(ras, gen)
        rc1, out1, err1 = run_filter(a.ref, ras, options, title, a.ppd, shim)
        rc2, out2, err2 = run_filter(a.new, ras, options, title, a.ppd, shim)
        if not shim:
            out1, out2 = mask(out1), mask(out2)
        same_bytes = out1 == out2
        d1, n1 = decoded_digest(out1) if out1 else ('-', 0)
        d2, n2 = decoded_digest(out2) if out2 else ('-', 0)
        ok = same_bytes and d1 == d2 and rc1 == rc2 == 0
        total_bytes += len(out2)
        print('%-4s %-22s %9d bytes  %d page(s)  sha256 %s' % (
            'ok' if ok else 'DIFF', name, len(out2), n2,
            hashlib.sha256(out2).hexdigest()[:16]))
        if not ok:
            bad += 1
            print('     rc %d/%d bytes-equal %s decoded-equal %s' % (
                rc1, rc2, same_bytes, d1 == d2))
    print('%d case(s), %d differ, %d bytes compared' % (
        len(cases()), bad, total_bytes))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
