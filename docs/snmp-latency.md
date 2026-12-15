# Status reporting and print-start latency (V2)

The filter reports toner, drum and printer state (paper out, jam, cover
open, low or empty toner) to macOS by asking the printer over SNMP, through
the CUPS backend's side channel. On USB there is no SNMP and every query
fails immediately.

## v1.1.0

`rastertohl2270dw` called `report_printer_status()` twice per job, each
query waiting up to **2.0 s**:

1. **Before the first page was written**: error state, then Brother's
   maintenance data, then (only if that was missing) up to four standard
   Printer-MIB queries.
2. Again after the last page.

Nothing reached the printer until the first report finished.

## V2

* No SNMP before printing. The print data goes to the backend first, so
  the printer can start waking up and warming its fuser immediately.
* One report per job, after all print data has been flushed.
* Timeout **1.0 s** per query in the raster filter (the Printers & Scanners
  "Supply levels" command keeps 2.0 s, since nobody is waiting on a print).
* Stops at the first timeout. A slow answer no longer overwrites known
  levels with "unknown"; the last good levels stay on screen.

The same values are reported, in the same `ATTR:` and `STATE:` lines,
so macOS Printers & Scanners shows supply levels and alerts as before.
The CUPS network backends also poll the standard Printer-MIB themselves
during a job, so a paper-out or jam during a long job still shows up.

## Expected time saved

"Round trip" means filter to backend to printer and back. On a healthy
local network that's usually a few to a few tens of milliseconds.

| Situation | v1.1.0 before first page | V2 before first page | v1.1.0 end of job | V2 end of job |
|---|---|---|---|---|
| USB (no SNMP) | ~0 | 0 | ~0 | ~0 |
| Network, printer answers | 2 round trips (~10–100 ms) | 0 | 2 round trips | 2 round trips |
| Network, printer doesn't answer SNMP | 2.0 s | 0 | 2.0 s | 1.0 s |
| Network, answers the first query then stalls (worst case) | up to 6 s | 0 | up to 6 s | 1.0 s |

So on a healthy network, V2 saves tens of milliseconds before printing
starts. When the printer is slow to answer SNMP, for example while
waking up or on a weak Wi-Fi link, V2 saves 2–6 s before printing starts
and lets the job finish up to 11 s sooner overall (v1.1.0 max 12 s of SNMP
waits per job, V2 max about 1 s).

Most of the time between pressing Print and paper coming out has other
causes this driver can't change: macOS rendering the page, and the
HL-2270DW warming its fuser from sleep (typically 10–20 s; the printer's
Sleep Time option controls how soon it sleeps).

The unit tests in `test/test_hl2270dw.cc` ("Status report: ...") check
the query counts and simulated waits for each of these cases.

## Measured (offline simulation)

`test/tools/latency_sim.py` connects the filter to a side channel that
never answers, like a printer that doesn't respond to SNMP. Results on
a one-page job:

| Build | First print byte | Filter finished |
|---|---|---|
| v1.1.0 | 2.01 s | 2.01 s |
| V2 | 0.00 s | 1.01 s |
