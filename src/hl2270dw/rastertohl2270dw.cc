// This file is part of hl2270dw-macos, a native macOS driver for the
// Brother HL-2270DW based on the brlaser printer driver.
//
// Copyright 2026 Jon Marler
// Modified December 2026 for V2 (see NOTICE).
//
// hl2270dw-macos is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 2 of the License, or
// (at your option) any later version.
//
// hl2270dw-macos is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with hl2270dw-macos.  If not, see <http://www.gnu.org/licenses/>.

// CUPS filter: converts 1-bit CUPS raster to the HL-2270DW's print data.

#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include <string>
#include <vector>
#include <cups/raster.h>
#include "hl_config.h"
#include "hljob.h"
#include "options.h"
#include "raster_input.h"
#include "supplies.h"

namespace {

volatile sig_atomic_t interrupted = 0;

void sigterm_handler(int) {
  interrupted = 1;
}

// Seconds to wait for each SNMP answer from the printer. The status report
// runs after all print data has been handed to the backend, so it never
// delays printing; a short timeout keeps a slow or sleeping printer from
// holding up the end of the job (v1.1.0 waited 2 s per query, twice).
const double snmp_timeout = 1.0;

}  // namespace

int main(int argc, char *argv[]) {
  fprintf(stderr, "DEBUG: rastertohl2270dw version %s\n", HL2270DW_VERSION);

  if (argc != 6 && argc != 7) {
    fprintf(stderr, "ERROR: rastertohl2270dw job-id user title copies "
                    "options [file]\n");
    fprintf(stderr, "INFO: This program is a CUPS filter. It is not "
                    "intended to be run manually.\n");
    return 1;
  }

  signal(SIGTERM, sigterm_handler);
  signal(SIGPIPE, SIG_IGN);

  int fd = STDIN_FILENO;
  if (argc == 7) {
    fd = open(argv[6], O_RDONLY);
    if (fd < 0) {
      fprintf(stderr, "ERROR: rastertohl2270dw: Unable to open raster file\n");
      return 1;
    }
  }

  cups_raster_t *ras = cupsRasterOpen(fd, CUPS_RASTER_READ);
  if (!ras) {
    fprintf(stderr, "DEBUG: rastertohl2270dw: Cannot read raster data. Most "
                    "likely an earlier filter in the pipeline failed.\n");
    return 1;
  }

  job_options options = parse_job_options(argv[2], argv[3], argv[5],
                                          getenv("PPD"));

  int status = 0;
  int pages_read = 0;
  {
    hl_job job(stdout, options, time(nullptr));
    cups_page_header2_t header;
    std::vector<uint8_t> pixels;
    while (!interrupted && cupsRasterReadHeader2(ras, &header)) {
      ++pages_read;
      page_header page;
      std::string error;
      if (!make_page_header(header, &page, &error)) {
        fprintf(stderr, "ERROR: rastertohl2270dw: Page %d: %s.\n",
                pages_read, error.c_str());
        status = 1;
        break;
      }

      pixels.assign((size_t)page.bytes_per_line * page.lines, 0);
      bool truncated = false;
      for (int y = 0; y < page.lines && !interrupted; ++y) {
        unsigned char *row = pixels.data() + (size_t)y * page.bytes_per_line;
        if (cupsRasterReadPixels(ras, row, header.cupsBytesPerLine)
            != header.cupsBytesPerLine) {
          fprintf(stderr, "ERROR: rastertohl2270dw: Page %d is truncated "
                          "(got %d of %d lines); it was not printed.\n",
                  pages_read, y, page.lines);
          truncated = true;
          break;
        }
      }
      if (interrupted)
        break;
      if (truncated) {
        // Printing the partial page would put out a page that is blank
        // below the cut and report success. Earlier complete pages are
        // still printed, and the job ends with an error.
        status = 1;
        break;
      }

      if (job.add_page(page, pixels)) {
        fprintf(stderr, "PAGE: %d %d\n", job.pages_printed(), page.copies);
      } else {
        fprintf(stderr, "INFO: Skipped blank page %d\n", pages_read);
      }
    }
    job.finish();
  }
  cupsRasterClose(ras);
  if (fd != STDIN_FILENO)
    close(fd);

  if (pages_read == 0) {
    fprintf(stderr, "ERROR: rastertohl2270dw: No pages were found.\n");
    status = 1;
  }

  fflush(stdout);
  if (ferror(stdout)) {
    fprintf(stderr, "DEBUG: rastertohl2270dw: Could not write print data. "
                    "Most likely the CUPS backend failed.\n");
    return 1;
  }

  // Report supply levels and printer state once, after the print data is
  // on its way, so the printer starts warming up without waiting for SNMP.
  // (v1.1.0 also queried before the first page, which delayed printing by
  // one SNMP round trip per query, or 2 s per query when the printer did
  // not answer.)
  report_printer_status(stderr, snmp_timeout);
  return status;
}
