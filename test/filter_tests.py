#!/usr/bin/env python3
# This file is part of hl2270dw-macos.
#
# Added in V2, December 2026 (see NOTICE).
#
# hl2270dw-macos is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.

"""Runs the built filters on good, malformed and truncated input.

Usage: filter_tests.py BUILD_DIR

Every case checks the exit status and the messages CUPS would see, and
that the filter exited by itself (no signal, no sanitizer report). The
filters run without a CUPS backend, so the SNMP side channel (fd 4) is
closed, as it is for a USB printer.
"""

import os
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'tools'))
import rastergen  # noqa: E402

UEL = b'\x1b%-12345X'
ARGS = ['1', 'john', 'Test page', '1', '']

failures = []


def check(name, cond, detail=''):
    if not cond:
        failures.append(name)
        print('FAIL: %s %s' % (name, detail))
    else:
        print('ok:   %s' % name)


def run(exe, data, args=ARGS, timeout=60):
    env = dict(os.environ)
    env.pop('PPD', None)
    start = time.monotonic()
    p = subprocess.run([exe] + args, input=data, capture_output=True,
                       timeout=timeout, env=env, close_fds=True)
    return p.returncode, p.stdout, p.stderr.decode('utf-8', 'replace'), \
        time.monotonic() - start


def page(size='Letter', res=600, duplex=False, tumble=False, pattern='test',
         page_no=1, patch=None, rows=None):
    """One raster page: header (optionally patched) and its rows."""
    w_pt, h_pt = rastergen.PAPER[size]
    hdr, w, h, bpl = rastergen.build_header(
        width_pt=w_pt, height_pt=h_pt, res=res, bits=1, size_name=size,
        duplex=duplex, tumble=tumble, media_type=1, position=7, copies=1,
        ints={})
    hdr = bytearray(hdr)
    for off, val in (patch or {}).items():
        struct.pack_into('<I', hdr, off, val)
    body = b''.join(rastergen.page_rows(w, h, res, 1, bpl, pattern, page_no))
    if rows is not None:
        body = body[:rows * bpl]
    return bytes(hdr) + body


def raster(*pages):
    return b'3SaR' + b''.join(pages)


def clean_exit(name, rc, err):
    check(name + ' exits by itself', rc >= 0, 'rc=%d' % rc)
    check(name + ' has no sanitizer report',
          'Sanitizer' not in err and 'runtime error' not in err, err[-2000:])
    check(name + ' does not abort',
          'Assertion' not in err and 'terminate called' not in err, err[-500:])


def main():
    build = sys.argv[1]
    raster_filter = os.path.join(build, 'rastertohl2270dw')
    command_filter = os.path.join(build, 'commandtohl2270dw')

    # A normal two-page job.
    rc, out, err, _ = run(raster_filter, raster(page(), page(page_no=2)))
    clean_exit('normal job', rc, err)
    check('normal job succeeds', rc == 0, err)
    check('normal job reports both pages',
          'PAGE: 1 1' in err and 'PAGE: 2 1' in err, err)
    check('normal job ends with EOJ',
          out.endswith(UEL) and b'@PJL EOJ NAME="Test page"' in out)
    check('normal job has no ERROR', 'ERROR:' not in err, err)
    check('status report runs once, after the print data',
          err.count('Printer status is not available') == 1 and
          err.index('PAGE: 2 1') < err.index('Printer status'), err)

    # The second page is cut off halfway.
    full = raster(page(), page(page_no=2))
    cut = raster(page(), page(page_no=2, rows=1000))
    rc, out, err, _ = run(raster_filter, cut)
    clean_exit('truncated page', rc, err)
    check('truncated page fails the job', rc == 1, 'rc=%d' % rc)
    check('truncated page logs an ERROR',
          'ERROR: rastertohl2270dw: Page 2 is truncated (got 1000 of' in err,
          err)
    check('truncated page is not printed',
          'PAGE: 1 1' in err and 'PAGE: 2' not in err, err)
    check('pages before the cut still print and the job is closed',
          out.count(b'1030M\x0c') == 1 and out.endswith(UEL))

    # Cut inside the first page's header, and right after it.
    for name, data in (('cut in header', full[:4 + 900]),
                       ('header without pixels', full[:4 + 1796]),
                       ('one row short', full[:len(full) - 1])):
        rc, out, err, _ = run(raster_filter, data)
        clean_exit(name, rc, err)
        check(name + ' fails the job', rc == 1, 'rc=%d %s' % (rc, err[-300:]))
        check(name + ' logs an ERROR', 'ERROR:' in err, err[-300:])

    # Not a raster at all.
    for name, data in (('empty input', b''), ('bad sync word', b'XXXX' + full[4:]),
                       ('garbage', os.urandom(5000))):
        rc, out, err, _ = run(raster_filter, data)
        clean_exit(name, rc, err)
        check(name + ' fails the job', rc == 1, 'rc=%d' % rc)

    # Malformed headers: offsets in cups_page_header2_t.
    malformed = {
        'page width 0': {352: 0},
        'page width 2^31': {352: 0x80000000},
        'page width 2^32-1': {352: 0xFFFFFFFF},
        'page height 2^31': {356: 0x80000000},
        'resolution 0': {276: 0},
        'resolution 2^31': {276: 0x80000000, 280: 0x80000000},
        'vertical resolution 2^32-1': {280: 0xFFFFFFFF},
        'Duplex 7': {272: 7},
        'Tumble 2^32-1': {368: 0xFFFFFFFF},
        'color space 0xDEADBEEF': {400: 0xDEADBEEF},
        'color space RGB': {400: 1},
        '8 bits per pixel': {384: 8, 388: 8},
        'bytes per line 0': {392: 0},
        'bytes per line 10000': {392: 10000, 372: 80000},
        'height 100000': {376: 100000},
        'width wider than a line': {372: 600 * 8 + 1},
    }
    for name, patch in malformed.items():
        rc, out, err, _ = run(raster_filter, raster(page(patch=patch, rows=4)))
        clean_exit(name, rc, err)
        check(name + ' is rejected', rc == 1 and 'ERROR:' in err,
              'rc=%d %s' % (rc, err[-300:]))
        check(name + ' prints nothing', b'1030M' not in out)

    # Wrong usage.
    rc, out, err, _ = run(raster_filter, b'', args=['1'])
    check('raster filter usage error', rc == 1 and 'ERROR:' in err)

    # Command filter: self-test page.
    rc, out, err, _ = run(command_filter, b'#CUPS-COMMAND\nPrintSelfTestPage\n')
    clean_exit('self-test', rc, err)
    expected = (b'\0' * 4096 + UEL + b'@PJL\n@PJL EXECUTE TESTPRINT\r\n' + UEL)
    check('self-test succeeds', rc == 0, err)
    check('self-test output is exact', out == expected, repr(out[-80:]))
    check('self-test reports one page', 'PAGE: 1 1' in err, err)

    # Command filter: supply levels without SNMP (like USB) answer quickly.
    rc, out, err, secs = run(command_filter, b'#CUPS-COMMAND\nReportLevels\n')
    clean_exit('report levels', rc, err)
    check('report levels succeeds', rc == 0, err)
    check('report levels explains USB', 'only available when the printer '
          'is connected over the network' in err, err)
    check('report levels without SNMP is fast', secs < 1.5, '%.2fs' % secs)
    check('report levels prints nothing', out == b'')

    # Command filter: comments, blank lines and unknown commands.
    rc, out, err, _ = run(command_filter,
                          b'#CUPS-COMMAND\n\n   # comment\nClean\n')
    clean_exit('unknown command', rc, err)
    check('unknown command fails', rc == 1 and
          'Unsupported command "Clean"' in err, err)
    rc, out, err, _ = run(command_filter, b'', args=['1'])
    check('command filter usage error', rc == 1 and 'ERROR:' in err)

    # A raster job's status report must not delay the print data.
    rc, out, err, secs = run(raster_filter, raster(page()))
    check('job without SNMP is not delayed', rc == 0 and secs < 5,
          '%.2fs' % secs)

    print('%d failure(s)' % len(failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
