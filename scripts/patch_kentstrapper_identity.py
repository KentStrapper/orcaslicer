"""
Kentstrapper identity marks for the OrcaSlicer Windows build.

Adds recognition marks without changing OrcaSlicer's own version number
and without touching the graphics:

  1. resources/kentstrapper.json      -> installed as <install dir>\\resources\\kentstrapper.json
                                          (read by the FarmBoard to recognise our build)
  2. CompanyName / FileDescription    -> orca-slicer.exe and OrcaSlicer.dll
                                          (OrcaSlicer.dll gets a version resource it lacked)
  3. CPACK_PACKAGE_VENDOR             -> "Publisher" shown in Windows "Installed apps"

Usage (from the CI workspace):
    python scripts/patch_kentstrapper_identity.py orcaslicer-source --ks-build 1 --commit abc1234

Fails (exit 1) if any expected upstream text is missing, so a future OrcaSlicer
version that moves things around stops the build instead of shipping without marks.
"""
import argparse
import datetime
import json
import os
import re
import sys

COMPANY = "Kentstrapper srl"
DESCRIPTION = "OrcaSlicer Kentstrapper"
PRODUCT = "OrcaSlicer Kentstrapper"

DLL_RC = """1 VERSIONINFO
FILEVERSION @SLIC3R_VERSION@
PRODUCTVERSION @SLIC3R_VERSION@
{
 BLOCK "StringFileInfo"
 {
  BLOCK "040904E4"
  {
   VALUE "CompanyName", "%(company)s"
   VALUE "FileDescription", "%(description)s"
   VALUE "FileVersion", "@SLIC3R_BUILD_ID@"
   VALUE "ProductName", "@SLIC3R_APP_NAME@"
   VALUE "ProductVersion", "@SLIC3R_BUILD_ID@"
   VALUE "InternalName", "OrcaSlicer"
   VALUE "LegalCopyright", ""
   VALUE "OriginalFilename", "OrcaSlicer.dll"
  }
 }
 BLOCK "VarFileInfo"
 {
   VALUE "Translation", 0x409, 1252
 }
}
""" % {"company": COMPANY, "description": DESCRIPTION}

errors = []


def read(path):
    # newline="" keeps CRLF/LF exactly as checked out
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def replace_once(path, old, new, label):
    text = read(path)
    n = text.count(old)
    if n != 1:
        errors.append(f"{label}: expected 1 occurrence of {old!r} in {path}, found {n}")
        return
    write(path, text.replace(old, new))
    print(f"  OK  {label}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="OrcaSlicer source tree (orcaslicer-source)")
    ap.add_argument("--ks-build", type=int, required=True, help="Kentstrapper build number (ks1, ks2, ...)")
    ap.add_argument("--commit", default="", help="Short commit of the Kentstrapper patches repo")
    ap.add_argument("--date", default="", help="Build date YYYY-MM-DD (default: today, UTC)")
    args = ap.parse_args()

    src = os.path.abspath(args.source)
    print(f"Kentstrapper identity marks in: {src}")

    # OrcaSlicer version (unchanged; only read)
    m = re.search(r'set\(SoftFever_VERSION "([^"]+)"\)', read(os.path.join(src, "version.inc")))
    if not m:
        print("ERROR: SoftFever_VERSION not found in version.inc")
        return 1
    orca_version = m.group(1)
    ks_version = f"{orca_version}-ks{args.ks_build}"
    date = args.date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    msw = os.path.join(src, "src", "dev-utils", "platform", "msw")

    # 2a. orca-slicer.exe version resource
    exe_rc = os.path.join(msw, "OrcaSlicer.rc.in")
    replace_once(exe_rc, 'VALUE "CompanyName", "SoftFever"',
                 f'VALUE "CompanyName", "{COMPANY}"', "exe CompanyName")
    replace_once(exe_rc, 'VALUE "FileDescription", "@SLIC3R_APP_NAME@"',
                 f'VALUE "FileDescription", "{DESCRIPTION}"', "exe FileDescription")

    # 2b. OrcaSlicer.dll version resource (upstream has none)
    write(os.path.join(msw, "OrcaSlicerDll.rc.in"), DLL_RC)
    src_cmake = os.path.join(src, "src", "CMakeLists.txt")
    nl = "\r\n" if "\r\n" in read(src_cmake) else "\n"  # Windows checkouts may use CRLF
    replace_once(
        src_cmake,
        "    add_library(OrcaSlicer SHARED OrcaSlicer.cpp OrcaSlicer.hpp)",
        "    # Kentstrapper: version resource (CompanyName/FileDescription) for OrcaSlicer.dll" + nl +
        "    configure_file(${CMAKE_CURRENT_SOURCE_DIR}/dev-utils/platform/msw/OrcaSlicerDll.rc.in"
        " ${CMAKE_CURRENT_BINARY_DIR}/OrcaSlicerDll.rc @ONLY)" + nl +
        "    add_library(OrcaSlicer SHARED OrcaSlicer.cpp OrcaSlicer.hpp ${CMAKE_CURRENT_BINARY_DIR}/OrcaSlicerDll.rc)",
        "dll version resource",
    )

    # 3. Installer publisher ("Installed apps" -> Publisher)
    replace_once(os.path.join(src, "CMakeLists.txt"),
                 'set (CPACK_PACKAGE_VENDOR "SoftFever")',
                 f'set (CPACK_PACKAGE_VENDOR "{COMPANY}")', "installer publisher")

    if errors:
        print("\nERROR: upstream layout changed, identity marks not applied:")
        for e in errors:
            print("  - " + e)
        return 1

    # 1. Build info read by the FarmBoard
    info = {
        "name": PRODUCT,
        "vendor": COMPANY,
        "version": ks_version,
        "orca_version": orca_version,
        "ks_build": args.ks_build,
        "date": date,
        "commit": args.commit,
    }
    info_path = os.path.join(src, "resources", "kentstrapper.json")
    write(info_path, json.dumps(info, indent=2, ensure_ascii=False) + "\n")
    print(f"  OK  resources/kentstrapper.json -> {ks_version} ({date})")

    print(f"KS_VERSION={ks_version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
