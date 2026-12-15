// This file is part of hl2270dw-macos, a native macOS driver for the
// Brother HL-2270DW based on the brlaser printer driver.
//
// Added in V2, December 2026 (see NOTICE).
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

#ifndef HL2270DW_RASTER_INPUT_H
#define HL2270DW_RASTER_INPUT_H

#include <stddef.h>
#include <string>
#include <cups/raster.h>
#include "hljob.h"

// Limits for raster page headers. They are far beyond anything the
// HL-2270DW can print (Legal paper at 1200 dpi is 1275 bytes by 16800
// lines) but keep a corrupt or hostile header from overflowing the
// arithmetic, exhausting memory, or producing raster lines too long for
// the printer's data blocks.
struct raster_limits {
  static const unsigned max_resolution = 2400;          // dpi
  static const unsigned max_page_size = 1440;           // points (20 in)
  static const unsigned max_bytes_per_line = 8000;
  static const unsigned max_lines = 100000;
  static const size_t max_page_bytes = 128u * 1024 * 1024;
};

// Checks a CUPS raster page header and converts it to the driver's
// page_header. On failure returns false and sets *error to a message
// suitable for an "ERROR:" line. Enum fields (Duplex, Tumble,
// cupsColorSpace) are read as raw integers, so out-of-range values in a
// corrupt header are rejected rather than loaded as invalid enums.
bool make_page_header(const cups_page_header2_t &h, page_header *page,
                      std::string *error);

#endif  // HL2270DW_RASTER_INPUT_H
