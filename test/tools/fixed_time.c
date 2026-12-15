/* This file is part of hl2270dw-macos.
 *
 * Added in V2, December 2026 (see NOTICE).
 *
 * hl2270dw-macos is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 2 of the License, or
 * (at your option) any later version.
 *
 * LD_PRELOAD shim for comparing print streams byte for byte: time()
 * returns FIXED_TIME (seconds since the epoch), so the job log timestamp
 * in the PJL header is the same in every run. Linux only.
 *   cc -shared -fPIC -o fixed_time.so fixed_time.c
 */
#include <stdlib.h>
#include <time.h>

time_t time(time_t *t) {
  const char *s = getenv("FIXED_TIME");
  time_t v = s ? (time_t)strtoll(s, NULL, 10) : (time_t)1792556435;
  if (t)
    *t = v;
  return v;
}
