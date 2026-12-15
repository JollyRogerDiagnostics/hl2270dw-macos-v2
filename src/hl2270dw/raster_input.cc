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

#include "raster_input.h"
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include "paper.h"

namespace {

// Reads an enum field of the raster header as the integer libcups stored
// there, without ever loading it as the enum type (a value outside the
// enumerators would be undefined behavior).
template <typename Enum>
unsigned raw_enum(const Enum &field) {
  static_assert(sizeof(Enum) == sizeof(unsigned),
                "CUPS raster enums are 32 bits");
  unsigned value;
  memcpy(&value, &field, sizeof(value));
  return value;
}

// Largest encoded size of one raster line of n bytes: brlaser's encoder
// falls back to a single uncompressed "substitute" record (edit count,
// command byte, count overflow bytes, data) when a line does not fit.
size_t worst_case_encoded_line(size_t n) {
  return n + n / 255 + 3;
}

// block.h limit for one data block.
const size_t max_block_size = 16350;

bool fail(std::string *error, const char *fmt, unsigned a, unsigned b) {
  char buf[200];
  snprintf(buf, sizeof(buf), fmt, a, b);
  *error = buf;
  return false;
}

}  // namespace

bool make_page_header(const cups_page_header2_t &h, page_header *page,
                      std::string *error) {
  const unsigned color_space = raw_enum(h.cupsColorSpace);
  const unsigned duplex = raw_enum(h.Duplex);
  const unsigned tumble = raw_enum(h.Tumble);

  if (h.cupsBitsPerPixel != 1 || h.cupsBitsPerColor != 1
      || h.cupsNumColors != 1 || color_space != CUPS_CSPACE_K)
    return fail(error, "Unsupported raster data (%u bits per pixel, color "
                       "space %u)", h.cupsBitsPerPixel, color_space);
  if (h.HWResolution[0] == 0 || h.HWResolution[0] > raster_limits::max_resolution
      || h.HWResolution[1] == 0 || h.HWResolution[1] > raster_limits::max_resolution)
    return fail(error, "Unsupported resolution %ux%u dpi",
                h.HWResolution[0], h.HWResolution[1]);
  if (h.PageSize[0] == 0 || h.PageSize[0] > raster_limits::max_page_size
      || h.PageSize[1] == 0 || h.PageSize[1] > raster_limits::max_page_size)
    return fail(error, "Unsupported page size %ux%u points",
                h.PageSize[0], h.PageSize[1]);
  if (h.cupsBytesPerLine == 0
      || h.cupsBytesPerLine > raster_limits::max_bytes_per_line
      || h.cupsHeight > raster_limits::max_lines
      || (size_t)h.cupsBytesPerLine * h.cupsHeight > raster_limits::max_page_bytes)
    return fail(error, "Unsupported raster size (%u bytes per line, %u lines)",
                h.cupsBytesPerLine, h.cupsHeight);
  if (h.cupsWidth > (size_t)h.cupsBytesPerLine * 8)
    return fail(error, "Inconsistent raster width (%u pixels, %u bytes per "
                       "line)", h.cupsWidth, h.cupsBytesPerLine);
  if (duplex > 1 || tumble > 1)
    return fail(error, "Invalid duplex setting (Duplex %u, Tumble %u)",
                duplex, tumble);

  page_header p;
  p.xres = (int)h.HWResolution[0];
  p.yres = (int)h.HWResolution[1];
  p.width_pt = (int)h.PageSize[0];
  p.height_pt = (int)h.PageSize[1];
  p.duplex = duplex != 0;
  p.tumble = tumble != 0;
  p.media_type = h.cupsMediaType;
  // Like v1.1.0: counts that do not fit an int print one copy.
  p.copies = h.NumCopies > (unsigned)INT_MAX ? 1 : (int)h.NumCopies;
  p.bytes_per_line = (int)h.cupsBytesPerLine;
  p.lines = (int)h.cupsHeight;

  // Every line must fit into one printer data block even uncompressed,
  // including the margin shift the paper selection adds.
  paper_selection paper = select_paper(p.width_pt, p.height_pt, p.yres);
  size_t line = (size_t)paper.shift_bytes + p.bytes_per_line;
  if (worst_case_encoded_line(line) >= max_block_size)
    return fail(error, "Raster lines too long (%u bytes plus %u bytes margin)",
                h.cupsBytesPerLine, (unsigned)paper.shift_bytes);

  *page = p;
  return true;
}
