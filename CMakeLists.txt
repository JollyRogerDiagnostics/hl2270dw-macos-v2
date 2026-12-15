cmake_minimum_required(VERSION 3.16...3.31)

if(APPLE)
  # Universal binaries that run on Apple silicon and Intel Macs. These must
  # be set before project().
  set(CMAKE_OSX_ARCHITECTURES "arm64;x86_64" CACHE STRING "Target architectures")
  set(CMAKE_OSX_DEPLOYMENT_TARGET "11.0" CACHE STRING "Minimum macOS version")
endif()

# macos/build-pkg.sh reads the version from this exact line.
set(HL2270DW_VERSION "2.0.0")

project(hl2270dw-macos
  VERSION ${HL2270DW_VERSION}
  DESCRIPTION "Native macOS CUPS driver for the Brother HL-2270DW"
  LANGUAGES CXX)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  message(STATUS "No build type selected, default to RelWithDebInfo")
  set(CMAKE_BUILD_TYPE "RelWithDebInfo" CACHE STRING "Build type" FORCE)
endif()

option(HL2270DW_WERROR "Treat compiler warnings as errors" OFF)
set(HL2270DW_SANITIZE "" CACHE STRING
  "Comma separated -fsanitize= list for test builds, e.g. address,undefined")
option(HL2270DW_BUILD_TESTS "Build the unit and filter tests" ON)

include(CheckCXXCompilerFlag)

## Assertions stay on in every build type: the filters prefer to stop
## over writing a corrupt print stream. (CMake adds -DNDEBUG to release
## flags by default.)
foreach(var
    CMAKE_CXX_FLAGS_RELEASE
    CMAKE_CXX_FLAGS_RELWITHDEBINFO
    CMAKE_CXX_FLAGS_MINSIZEREL)
  string(REGEX REPLACE "(^| )[/-]D *NDEBUG($| )" " " "${var}" "${${var}}")
endforeach()


## Common compiler settings, as an interface target

add_library(hl2270dw_settings INTERFACE)
target_compile_features(hl2270dw_settings INTERFACE cxx_std_17)
set(CMAKE_CXX_EXTENSIONS OFF)

function(hl2270dw_add_flag_if_supported flag)
  string(MAKE_C_IDENTIFIER "HAVE_FLAG_${flag}" var)
  # -Werror=format-security is only accepted together with -Wformat.
  set(CMAKE_REQUIRED_FLAGS "-Wformat")
  check_cxx_compiler_flag("${flag}" ${var})
  if(${var})
    target_compile_options(hl2270dw_settings INTERFACE "${flag}")
  endif()
endfunction()

foreach(flag -Wall -Wextra -Wno-missing-braces -Wdate-time -Wformat
             -Werror=format-security -fstack-protector-strong)
  hl2270dw_add_flag_if_supported(${flag})
endforeach()
if(HL2270DW_WERROR)
  target_compile_options(hl2270dw_settings INTERFACE -Werror)
endif()
# _FORTIFY_SOURCE needs optimization; redefine it in case the toolchain
# already sets a different level.
target_compile_options(hl2270dw_settings INTERFACE
  "$<$<NOT:$<CONFIG:Debug>>:-U_FORTIFY_SOURCE;-D_FORTIFY_SOURCE=2>")

if(HL2270DW_SANITIZE)
  set(san_flags "-fsanitize=${HL2270DW_SANITIZE}" -fno-omit-frame-pointer
                -fno-sanitize-recover=all)
  target_compile_options(hl2270dw_settings INTERFACE ${san_flags})
  target_link_options(hl2270dw_settings INTERFACE ${san_flags})
endif()


## CUPS, as an imported target

if(APPLE)
  # Use the system CUPS, not a Homebrew copy that may be on the PATH.
  find_program(CUPS_CONFIG NAMES cups-config PATHS /usr/bin NO_DEFAULT_PATH)
endif()
find_program(CUPS_CONFIG NAMES cups-config)

if(CUPS_CONFIG)
  function(hl2270dw_cups_config out)
    execute_process(COMMAND "${CUPS_CONFIG}" ${ARGN}
      OUTPUT_VARIABLE value OUTPUT_STRIP_TRAILING_WHITESPACE
      RESULT_VARIABLE result)
    if(NOT result EQUAL 0)
      message(FATAL_ERROR "${CUPS_CONFIG} ${ARGN} failed")
    endif()
    set(${out} "${value}" PARENT_SCOPE)
  endfunction()
  if(NOT CUPS_DATA_DIR)
    hl2270dw_cups_config(CUPS_DATA_DIR --datadir)
  endif()
  if(NOT CUPS_SERVER_BIN)
    hl2270dw_cups_config(CUPS_SERVER_BIN --serverbin)
  endif()
  hl2270dw_cups_config(cups_cflags --cflags)
  hl2270dw_cups_config(cups_ldflags --ldflags)
  hl2270dw_cups_config(cups_libs --image --libs)
  separate_arguments(cups_cflags UNIX_COMMAND "${cups_cflags}")
  separate_arguments(cups_link UNIX_COMMAND "${cups_ldflags} ${cups_libs}")

  add_library(CUPS::CUPS INTERFACE IMPORTED)
  set_target_properties(CUPS::CUPS PROPERTIES
    INTERFACE_COMPILE_OPTIONS "${cups_cflags}"
    INTERFACE_LINK_LIBRARIES "${cups_link}")
else()
  # No cups-config (some minimal CUPS installs): use CMake's FindCups.
  find_package(Cups REQUIRED)
  if(NOT CUPS_DATA_DIR)
    set(CUPS_DATA_DIR "/usr/share/cups")
  endif()
  if(NOT CUPS_SERVER_BIN)
    set(CUPS_SERVER_BIN "/usr/lib/cups")
  endif()
endif()

include(CMakePushCheckState)
include(CheckIncludeFileCXX)
cmake_push_check_state(RESET)
set(CMAKE_REQUIRED_LIBRARIES CUPS::CUPS)
check_include_file_cxx(cups/raster.h HAVE_CUPS_RASTER_H)
cmake_pop_check_state()
if(NOT HAVE_CUPS_RASTER_H)
  message(FATAL_ERROR "<cups/raster.h> not found. Are the CUPS development packages installed?")
endif()


## Install locations

if(APPLE)
  set(default_filter_dir "/Library/Printers/hl2270dw/Filter")
  set(default_ppd_dir "/Library/Printers/PPDs/Contents/Resources")
else()
  set(default_filter_dir "${CUPS_SERVER_BIN}/filter")
  set(default_ppd_dir "${CUPS_DATA_DIR}/model")
endif()
set(HL2270DW_FILTER_DIR "${default_filter_dir}" CACHE PATH
  "Directory the PPD expects the HL-2270DW filters in")
set(HL2270DW_PPD_DIR "${default_ppd_dir}" CACHE PATH
  "Directory the PPD is installed to")
set(HL2270DW_PPD_NAME "Brother HL-2270DW series hl2270dw-macos" CACHE STRING
  "File name of the installed PPD")

configure_file(src/hl2270dw/hl_config.h.in
  "${PROJECT_BINARY_DIR}/generated/hl_config.h")
configure_file(hl2270dw.drv.in "${PROJECT_BINARY_DIR}/hl2270dw.drv" @ONLY)


## Driver

add_library(hl2270dw_core STATIC
  src/line.cc
  src/hl2270dw/hljob.cc
  src/hl2270dw/options.cc
  src/hl2270dw/paper.cc
  src/hl2270dw/raster_input.cc
  src/hl2270dw/supplies.cc)
target_include_directories(hl2270dw_core PUBLIC
  "${PROJECT_SOURCE_DIR}/src"
  "${PROJECT_SOURCE_DIR}/src/hl2270dw"
  "${PROJECT_BINARY_DIR}/generated")
target_link_libraries(hl2270dw_core PUBLIC hl2270dw_settings CUPS::CUPS)

add_executable(rastertohl2270dw src/hl2270dw/rastertohl2270dw.cc)
add_executable(commandtohl2270dw src/hl2270dw/commandtohl2270dw.cc)
target_link_libraries(rastertohl2270dw PRIVATE hl2270dw_core)
target_link_libraries(commandtohl2270dw PRIVATE hl2270dw_core)

# The PPD is generated from hl2270dw.drv with ppdc.
find_program(PPDC NAMES ppdc PATHS /usr/bin /usr/sbin)
set(HL2270DW_PPD "${PROJECT_BINARY_DIR}/ppd/hl2270dw.ppd")
if(PPDC)
  add_custom_command(
    OUTPUT "${HL2270DW_PPD}"
    COMMAND "${PPDC}" -d "${PROJECT_BINARY_DIR}/ppd" --lf
            "${PROJECT_BINARY_DIR}/hl2270dw.drv"
    DEPENDS "${PROJECT_BINARY_DIR}/hl2270dw.drv"
    COMMENT "Generating hl2270dw.ppd")
  add_custom_target(hl2270dw_ppd ALL DEPENDS "${HL2270DW_PPD}")
else()
  message(WARNING "ppdc not found; the HL-2270DW PPD will not be built")
endif()


## Tests

if(HL2270DW_BUILD_TESTS)
  enable_testing()
  set(unit_tests test_lest test_line test_block test_hl2270dw test_raster_input)
  add_executable(test_lest test/test_lest.cc)
  add_executable(test_line test/test_line.cc)
  add_executable(test_block test/test_block.cc)
  add_executable(test_hl2270dw test/test_hl2270dw.cc)
  add_executable(test_raster_input test/test_raster_input.cc)
  foreach(t IN LISTS unit_tests)
    target_link_libraries(${t} PRIVATE hl2270dw_core)
    add_test(NAME ${t} COMMAND ${t})
  endforeach()

  # Runs the built filters on good, malformed and truncated input.
  find_package(Python3 COMPONENTS Interpreter)
  if(Python3_Interpreter_FOUND)
    add_test(NAME filter_tests
      COMMAND Python3::Interpreter "${PROJECT_SOURCE_DIR}/test/filter_tests.py"
              "$<TARGET_FILE_DIR:rastertohl2270dw>")
    # A short mutation-fuzzing run; test/tools/fuzz_raster.py runs longer.
    add_test(NAME fuzz_smoke
      COMMAND Python3::Interpreter "${PROJECT_SOURCE_DIR}/test/tools/fuzz_raster.py"
              "$<TARGET_FILE:rastertohl2270dw>" --count 60 --seed 1
              --crashes "${PROJECT_BINARY_DIR}/fuzz-crashes")
  else()
    message(WARNING "python3 not found; the filter tests will not run")
  endif()

  # Autotools-style "make check".
  add_custom_target(check COMMAND ${CMAKE_CTEST_COMMAND} --output-on-failure)
  add_dependencies(check ${unit_tests} rastertohl2270dw commandtohl2270dw)
endif()


## Installation

install(TARGETS rastertohl2270dw commandtohl2270dw
  DESTINATION "${HL2270DW_FILTER_DIR}")
install(FILES "${PROJECT_BINARY_DIR}/hl2270dw.drv"
  DESTINATION "${CUPS_DATA_DIR}/drv")
if(PPDC)
  install(FILES "${HL2270DW_PPD}"
    DESTINATION "${HL2270DW_PPD_DIR}"
    RENAME "${HL2270DW_PPD_NAME}")
endif()
