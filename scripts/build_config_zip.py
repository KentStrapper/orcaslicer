"""
Builds the FarmBoard configuration zip that ships next to the installer:

    KentstrapperOrca_configurazione_v<DDMMYYYY>.zip
      profili/machine/   *.json *.info
      profili/filament/  *.json *.info
      profili/process/   *.json *.info
      profili/LEGGIMI.txt  notes of the profiles collection (if present)
      piatti/            bed STL + images
      manuali/           PDF only
      manifest.json      profiles date, Orca version, build version, file list

Source: the configurazione/ folder of this repo (a verified copy of Dropbox
"configurazione orcaslicer", see configurazione/sorgente.json).

In every machine profile bed_custom_model / bed_custom_texture are reduced to
the bare file name: the FarmBoard writes the full path on the customer's PC.

Usage:
    python scripts/build_config_zip.py configurazione --orca-version 2.5.3 \
        --build-version 2.5.3-ks1 --out orcaslicer-source/build
    python scripts/build_config_zip.py configurazione --normalize-only   # fix repo copy in place
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import zipfile

BED_FIELD = re.compile(r'("bed_custom_(model|texture)"\s*:\s*")((?:[^"\\]|\\.)*)(")')
PROFILE_KINDS = ("machine", "filament", "process")
PROFILE_EXT = (".json", ".info")
BED_EXT = (".stl", ".png", ".jpg", ".jpeg", ".svg")
MANUAL_EXT = (".pdf",)


def bare_name(raw_json_value):
    """Last path component of a raw (still JSON-escaped) string value."""
    parts = [p for p in re.split(r'(?:\\\\|/)+', raw_json_value) if p]
    return parts[-1] if parts else ""


def normalize_bed_paths(text):
    """Return (new_text, [(field, file_name)]) with bed paths reduced to file names."""
    found = []

    def repl(m):
        name = bare_name(m.group(3))
        found.append((m.group(2), name))
        return m.group(1) + name + m.group(4)

    new = BED_FIELD.sub(repl, text)
    return new, found


def read_text(path):
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def list_files(folder, exts):
    if not os.path.isdir(folder):
        return []
    return sorted(f for f in os.listdir(folder)
                  if os.path.isfile(os.path.join(folder, f)) and f.lower().endswith(exts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", help="configurazione/ folder")
    ap.add_argument("--orca-version", default="")
    ap.add_argument("--build-version", default="")
    ap.add_argument("--out", default=".")
    ap.add_argument("--normalize-only", action="store_true",
                    help="only rewrite bed paths in the repo copy, no zip")
    args = ap.parse_args()

    cfg = os.path.abspath(args.config)
    source = json.load(open(os.path.join(cfg, "sorgente.json"), encoding="utf-8"))
    profiles_date = source["profiles_date"]  # DDMMYYYY, e.g. 28112026
    if not re.fullmatch(r"\d{8}", profiles_date):
        print(f"ERROR: profiles_date must be DDMMYYYY, got {profiles_date!r}")
        return 1
    iso_date = f"{profiles_date[4:]}-{profiles_date[2:4]}-{profiles_date[:2]}"

    errors, entries, bed_refs = [], [], []
    beds = set(list_files(os.path.join(cfg, "piatti"), BED_EXT))

    # profiles
    for kind in PROFILE_KINDS:
        folder = os.path.join(cfg, "profili", kind)
        files = list_files(folder, PROFILE_EXT)
        if not files:
            errors.append(f"no profiles in profili/{kind}")
        for f in files:
            path = os.path.join(folder, f)
            if kind == "machine" and f.lower().endswith(".json"):
                text = read_text(path)
                new, found = normalize_bed_paths(text)
                for field, name in found:
                    bed_refs.append({"profile": f, "field": f"bed_custom_{field}", "file": name,
                                     "present": (name == "" or name in beds)})
                decoded = json.loads(new)
                for k in ("bed_custom_model", "bed_custom_texture"):
                    v = decoded.get(k, "")
                    if "/" in v or "\\" in v:
                        errors.append(f"{f}: {k} still has a path: {v!r}")
                if args.normalize_only and new != text:
                    with open(path, "w", encoding="utf-8", newline="") as fh:
                        fh.write(new)
                data = new.encode("utf-8")
            else:
                data = open(path, "rb").read()
            entries.append((f"profili/{kind}/{f}", data))

    if args.normalize_only:
        print(f"Normalized bed paths in {cfg}/profili/machine")
    else:
        # notes of the profiles collection (LEGGIMI.txt from Dropbox), optional
        readme = os.path.join(cfg, "profili", "LEGGIMI.txt")
        if os.path.isfile(readme):
            entries.append(("profili/LEGGIMI.txt", open(readme, "rb").read()))
        for sub, exts in (("piatti", BED_EXT), ("manuali", MANUAL_EXT)):
            files = list_files(os.path.join(cfg, sub), exts)
            if not files:
                errors.append(f"no files in {sub}/")
            for f in files:
                entries.append((f"{sub}/{f}", open(os.path.join(cfg, sub, f), "rb").read()))

    missing = [r for r in bed_refs if not r["present"]]
    for r in missing:
        print(f"WARNING: {r['profile']}: {r['field']} -> '{r['file']}' is not in piatti/")
    if errors:
        print("ERROR:\n  " + "\n  ".join(errors))
        return 1
    if args.normalize_only:
        return 0

    manifest = {
        "name": "KentstrapperOrca configurazione",
        "profiles_date": profiles_date,
        "profiles_date_iso": iso_date,
        "orca_version": args.orca_version,
        "build_version": args.build_version,
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bed_paths": "bed_custom_model / bed_custom_texture contain only the file name of a file in piatti/",
        "missing_bed_files": [{"profile": r["profile"], "field": r["field"], "file": r["file"]} for r in missing],
        "files": [{"path": p, "size": len(d), "sha256": sha256(d)} for p, d in entries],
    }

    os.makedirs(args.out, exist_ok=True)
    zip_name = f"KentstrapperOrca_configurazione_v{profiles_date}.zip"
    zip_path = os.path.join(args.out, zip_name)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p, d in entries:
            z.writestr(p, d)
        z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")

    counts = {k: sum(1 for p, _ in entries if p.startswith(k)) for k in
              ("profili/machine", "profili/filament", "profili/process", "piatti", "manuali")}
    print(f"Built {zip_name} ({os.path.getsize(zip_path) / 1e6:.1f} MB): {counts}")
    print(f"CONFIG_ZIP={zip_name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
