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

// Tests for the raster page header checks (raster_input.cc).

#include "lest.hpp"
#include <limits.h>
#include <string.h>
#include <string>
#include <vector>
#include "tempfile.h"
#include "hljob.h"
#include "options.h"
#include "raster_input.h"

namespace {

// A valid 600 dpi Letter header, as macOS sends it for this driver.
cups_page_header2_t letter() {
  cups_page_header2_t h;
  memset(&h, 0, sizeof(h));
  h.HWResolution[0] = h.HWResolution[1] = 600;
  h.PageSize[0] = 612;
  h.PageSize[1] = 792;
  h.cupsWidth = 4800;
  h.cupsHeight = 6300;
  h.cupsBitsPerColor = 1;
  h.cupsBitsPerPixel = 1;
  h.cupsBytesPerLine = 600;
  h.cupsColorSpace = CUPS_CSPACE_K;
  h.cupsNumColors = 1;
  h.cupsMediaType = 1;
  h.NumCopies = 1;
  return h;
}

template <typename Enum>
void set_raw(Enum *field, unsigned value) {
  memcpy(field, &value, sizeof(value));
}

bool accepted(const cups_page_header2_t &h) {
  page_header p;
  std::string error;
  return make_page_header(h, &p, &error) && error.empty();
}

std::string error_for(const cups_page_header2_t &h) {
  page_header p;
  std::string error;
  make_page_header(h, &p, &error);
  return error;
}

}  // namespace

const lest::test specification[] = {
  "A normal header is accepted and converted",
  [] {
    cups_page_header2_t h = letter();
    h.Duplex = CUPS_TRUE;
    h.Tumble = CUPS_TRUE;
    h.NumCopies = 3;
    h.cupsMediaType = 4;
    page_header p;
    std::string error;
    EXPECT(make_page_header(h, &p, &error));
    EXPECT(p.xres == 600);
    EXPECT(p.yres == 600);
    EXPECT(p.width_pt == 612);
    EXPECT(p.height_pt == 792);
    EXPECT(p.duplex);
    EXPECT(p.tumble);
    EXPECT(p.copies == 3);
    EXPECT(p.media_type == 4u);
    EXPECT(p.bytes_per_line == 600);
    EXPECT(p.lines == 6300);
  },

  "Every size and resolution the PPD offers is accepted",
  [] {
    const unsigned sizes[][2] = {
      {216, 360}, {279, 540}, {284, 419}, {297, 420}, {297, 684},
      {298, 666}, {312, 624}, {340, 666}, {354, 499}, {420, 595},
      {459, 649}, {499, 709}, {516, 729}, {522, 756}, {595, 420},
      {595, 842}, {612, 792}, {612, 936}, {612, 1008}, {624, 312},
      {612, 1355},  // largest custom size macOS allows for this PPD
    };
    for (unsigned res : {300u, 600u, 1200u}) {
      for (const auto &s : sizes) {
        cups_page_header2_t h = letter();
        h.HWResolution[0] = h.HWResolution[1] = res;
        h.PageSize[0] = s[0];
        h.PageSize[1] = s[1];
        h.cupsWidth = (s[0] - 36) * res / 72;
        h.cupsHeight = (s[1] - 24) * res / 72;
        h.cupsBytesPerLine = (h.cupsWidth + 7) / 8;
        EXPECT(accepted(h));
      }
    }
  },

  "Color, grayscale and odd color spaces are rejected",
  [] {
    cups_page_header2_t h = letter();
    h.cupsBitsPerPixel = 8;
    EXPECT(!accepted(h));
    h = letter();
    h.cupsBitsPerColor = 8;
    EXPECT(!accepted(h));
    h = letter();
    h.cupsNumColors = 3;
    EXPECT(!accepted(h));
    h = letter();
    h.cupsColorSpace = CUPS_CSPACE_W;
    EXPECT(!accepted(h));
    h = letter();
    set_raw(&h.cupsColorSpace, 0xDEADBEEF);
    EXPECT(error_for(h).find("color space 3735928559") != std::string::npos);
  },

  "Out-of-range Duplex and Tumble values are rejected",
  [] {
    cups_page_header2_t h = letter();
    set_raw(&h.Duplex, 2);
    EXPECT(!accepted(h));
    h = letter();
    set_raw(&h.Tumble, 0xFFFFFFFF);
    EXPECT(!accepted(h));
  },

  "Zero and extreme resolutions are rejected",
  [] {
    for (unsigned bad : {0u, 2401u, 0x7FFFFFFFu, 0x80000000u, 0xFFFFFFFFu}) {
      cups_page_header2_t h = letter();
      h.HWResolution[0] = bad;
      EXPECT(!accepted(h));
      h = letter();
      h.HWResolution[1] = bad;
      EXPECT(!accepted(h));
    }
  },

  "Zero and extreme page sizes are rejected",
  [] {
    for (unsigned bad : {0u, 1441u, 0x7FFFFFFFu, 0x80000000u, 0xFFFFFFFFu}) {
      cups_page_header2_t h = letter();
      h.PageSize[0] = bad;
      EXPECT(!accepted(h));
      h = letter();
      h.PageSize[1] = bad;
      EXPECT(!accepted(h));
    }
  },

  "Oversized rasters are rejected before anything is allocated",
  [] {
    cups_page_header2_t h = letter();
    h.cupsBytesPerLine = 0;
    EXPECT(!accepted(h));
    h = letter();
    h.cupsBytesPerLine = 8001;
    EXPECT(!accepted(h));
    h = letter();
    h.cupsHeight = 100001;
    EXPECT(!accepted(h));
    h = letter();
    h.cupsBytesPerLine = 8000;
    h.cupsWidth = 64000;
    h.cupsHeight = 20000;  // 160 MB
    EXPECT(!accepted(h));
    h = letter();
    h.cupsWidth = 600 * 8 + 1;
    EXPECT(!accepted(h));
  },

  "The largest accepted lines still fit a printer data block",
  [] {
    // A tiny page width at the highest resolution gives the largest margin
    // shift (1310 bytes); with the widest raster this is the longest line
    // the encoder can be handed. Incompressible data must not trip the
    // block size assertion.
    cups_page_header2_t h = letter();
    h.HWResolution[0] = h.HWResolution[1] = 2400;
    h.PageSize[0] = 1;
    h.cupsBytesPerLine = 8000;
    h.cupsWidth = 64000;
    h.cupsHeight = 130;
    page_header p;
    std::string error;
    EXPECT(make_page_header(h, &p, &error));
    std::vector<uint8_t> pixels((size_t)p.bytes_per_line * p.lines);
    uint32_t x = 12345;
    for (auto &b : pixels) {
      x = x * 1103515245u + 12345u;
      b = (uint8_t)(x >> 16);
    }
    tempfile out;
    {
      hl_job job(out.file(), job_options(), 0);
      EXPECT(job.add_page(p, pixels));
    }
    EXPECT(out.data().size() > pixels.size());
  },

  "Copy counts keep v1.1.0 behavior",
  [] {
    cups_page_header2_t h = letter();
    h.NumCopies = 999;
    page_header p;
    std::string error;
    EXPECT(make_page_header(h, &p, &error));
    EXPECT(p.copies == 999);
    h.NumCopies = 0x80000000u;
    EXPECT(make_page_header(h, &p, &error));
    EXPECT(p.copies == 1);
  },
};

int main() {
  return lest::run(specification);
}
