#!/usr/bin/env python3
"""Typability model-bundle manager: mount / unmount / export / import.

A "bundle" is a personalized model plug. It is a directory:

    bundles/<name>/
        onnx_enc.onnx        <- canonical store, fixed names, prefix-independent
        onnx_dec_init.onnx
        onnx_dec_step.onnx
        feedback.jsonl       <- the user's own typing history
        manifest.json

Mounting a bundle deploys its graphs into training/ under a prefix derived
from the bundle name (_<name>_int8) and points engine/model_active.txt at
it; the sidecar picks that up on its next start. Unmounting points the
pointer back at the frozen base model, so the personalization disappears
completely and the base model keeps working.

Sharing = export a bundle to a zip; the recipient imports it under any name
they like. The zip layout is fixed, so bundles are portable between machines
regardless of the original prefix.

Usage:
    python tools/bundle.py status
    python tools/bundle.py list
    python tools/bundle.py capture <name>          # snapshot the live personal model
    python tools/bundle.py mount   <name>          # plug it in
    python tools/bundle.py unmount                 # back to the base model
    python tools/bundle.py export  <name> [-o out.zip]
    python tools/bundle.py import  <bundle.zip> [--name NAME]
    python tools/bundle.py restart                 # apply a mount/unmount
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TRAINING = REPO / "training"
BUNDLES = REPO / "bundles"
POINTER = REPO / "engine" / "model_active.txt"
FEEDBACK_SRC = Path(os.environ.get("APPDATA", "")) / "Rime" / "typability" / "feedback.jsonl"

BASE_PREFIX = "_max320_int8"          # frozen base model, the unmount target
ONNX_GRAPHS = ["onnx_enc", "onnx_dec_init", "onnx_dec_step"]
# fixed file names inside a bundle (prefix-independent, portable)
BUNDLE_GRAPH_FILE = {g: f"{g}.onnx" for g in ONNX_GRAPHS}
# when this flag exists, the nightly pipeline keeps its hands off: it neither
# trains nor re-mounts, so an unmounted base model stays unmounted.
PAUSE_FLAG = REPO / "engine" / "personalization_paused"

_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def safe_name(name):
    """Validate a bundle name from the CLI; the name is the only root of all
    derived paths, so it must be a bare identifier."""
    if not name or not _NAME_RE.match(name):
        raise ValueError(f"invalid bundle name {name!r}: only [A-Za-z0-9_-] allowed")
    return name


def prefix_from_name(name):
    return f"_{safe_name(name)}_int8"


def read_pointer():
    try:
        return POINTER.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_pointer(prefix):
    if not re.match(r"^[A-Za-z0-9_\-]+$", prefix):
        raise ValueError(f"invalid prefix {prefix!r}")
    POINTER.write_text(prefix + "\n", encoding="utf-8")


def onnx_exists(prefix):
    return all((TRAINING / f"{g}{prefix}.onnx").exists() for g in ONNX_GRAPHS)


def bundle_dir(name):
    return BUNDLES / safe_name(name)


def deploy_bundle(dest, name):
    """Copy a bundle's graphs into training/ under the name-derived prefix so
    the sidecar can load them by prefix."""
    prefix = prefix_from_name(name)
    for g in ONNX_GRAPHS:
        src = dest / BUNDLE_GRAPH_FILE[g]
        if src.exists():
            shutil.copy2(src, TRAINING / f"{g}{prefix}.onnx")
    return prefix


# --------------------------------------------------------------------------- #
# archive reading: bytes only, keyed by program constants
# --------------------------------------------------------------------------- #

def read_members(zip_path):
    """Read the fixed bundle layout into {key: bytes}.

    Keys are program constants (graph stems, 'manifest', 'feedback'); no
    archive-provided string is used as a key or as a filesystem path.
    """
    out = {}
    with zipfile.ZipFile(zip_path, "r") as z:
        names = set(z.namelist())
        for g in ONNX_GRAPHS:
            entry = f"onnx/{g}.onnx"
            if entry in names:
                out[g] = z.read(entry)
        if "feedback.jsonl" in names:
            out["feedback"] = z.read("feedback.jsonl")
        if "manifest.json" in names:
            out["manifest"] = z.read("manifest.json")
    return out


def write_members(dest, data):
    """Put the bytes read by read_members() into a bundle directory.
    Every target is a fixed name inside the bundle directory."""
    for g in ONNX_GRAPHS:
        if g in data:
            (dest / BUNDLE_GRAPH_FILE[g]).write_bytes(data[g])
    if "feedback" in data:
        (dest / "feedback.jsonl").write_bytes(data["feedback"])
    if "manifest" in data:
        (dest / "manifest.json").write_bytes(data["manifest"])


def parse_manifest(blob):
    try:
        return json.loads(blob.decode("utf-8"))
    except Exception:
        return {}


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def cmd_status(args):
    pfx = read_pointer()
    kind = "base (frozen)" if pfx == BASE_PREFIX else f"personalized ({pfx})"
    print(f"mounted: {pfx}  [{kind}]")
    print(f"nightly: {'PAUSED' if PAUSE_FLAG.exists() else 'active'}")
    name = None
    if pfx != BASE_PREFIX:
        if BUNDLES.exists():
            for d in BUNDLES.iterdir():
                m = d / "manifest.json"
                if d.name == pfx.strip("_").removesuffix("_int8"):
                    name = d.name
                    break
                if m.exists():
                    try:
                        j = json.loads(m.read_text(encoding="utf-8"))
                        if pfx in (j.get("prefix"), j.get("source_prefix")):
                            name = d.name
                            break
                    except Exception:
                        pass
        print(f"bundle: {name or '(unknown)'}")
    print(f"onnx present: {'yes' if onnx_exists(pfx) else 'NO -- files missing!'}")

def cmd_list(args):
    if not BUNDLES.exists() or not any(BUNDLES.iterdir()):
        print("(no bundles)")
        return
    for d in sorted(BUNDLES.iterdir()):
        if not d.is_dir():
            continue
        info = ""
        m = d / "manifest.json"
        if m.exists():
            try:
                j = json.loads(m.read_text(encoding="utf-8"))
                info = f"  created={j.get('created','?')}  samples={j.get('samples','?')}"
            except Exception:
                info = "  (manifest unreadable)"
        graphs = sum(1 for g in ONNX_GRAPHS if (d / BUNDLE_GRAPH_FILE[g]).exists())
        print(f"{d.name}{info}  graphs={graphs}/3")

def cmd_capture(args):
    """Snapshot the currently-mounted personalized model into a bundle."""
    name = safe_name(args.name)
    pfx = read_pointer()
    if pfx == BASE_PREFIX:
        print("error: base model is active, nothing personalized to capture", file=sys.stderr)
        sys.exit(1)
    dest = bundle_dir(name)
    dest.mkdir(parents=True, exist_ok=True)
    missing = []
    for g in ONNX_GRAPHS:
        src = TRAINING / f"{g}{pfx}.onnx"
        if src.exists():
            shutil.copy2(src, dest / BUNDLE_GRAPH_FILE[g])
        else:
            missing.append(g)
    if missing:
        print(f"warn: missing graphs: {', '.join(missing)}", file=sys.stderr)
    if FEEDBACK_SRC.exists():
        shutil.copy2(FEEDBACK_SRC, dest / "feedback.jsonl")
    samples = 0
    if (dest / "feedback.jsonl").exists():
        # the logger occasionally writes a torn line (concurrent writers);
        # count tolerantly, same as aggregate_real.py does
        with open(dest / "feedback.jsonl", encoding="utf-8", errors="replace") as fh:
            samples = sum(1 for _ in fh)
    manifest = {
        "name": name,
        "source_prefix": pfx,
        "created": datetime.now().isoformat(timespec="seconds"),
        "base": BASE_PREFIX,
        "samples": samples,
        "gate": "see nightly.log",
    }
    (dest / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    deploy_bundle(dest, name)
    print(f"captured: {dest}  (from {pfx}, {samples} feedback lines)")

def cmd_mount(args):
    name = safe_name(args.name)
    dest = bundle_dir(name)
    if not dest.exists():
        print(f"error: no bundle '{name}' (run capture or import first)", file=sys.stderr)
        sys.exit(1)
    prefix = deploy_bundle(dest, name)
    if not onnx_exists(prefix):
        print(f"error: bundle '{name}' has no complete graph set", file=sys.stderr)
        sys.exit(1)
    old = read_pointer()
    write_pointer(prefix)
    # mounting means the user wants personalization again -> let nightly run
    if PAUSE_FLAG.exists():
        PAUSE_FLAG.unlink()
        print("nightly: resumed")
    print(f"mounted: {old} -> {prefix}  (bundle {name})")
    print("restart the engine to apply:  python tools/bundle.py restart")

def cmd_unmount(args):
    old = read_pointer()
    write_pointer(BASE_PREFIX)
    # keep it unmounted: the nightly must not silently put it back at 03:30
    if not PAUSE_FLAG.exists():
        PAUSE_FLAG.write_text("unmounted by user\n", encoding="utf-8")
    print(f"unmounted: {old} -> {BASE_PREFIX} (base model)")
    print("nightly: paused (no retraining, no re-mounting)")
    print("restart the engine to apply:  python tools/bundle.py restart")

def cmd_pause(args):
    if not PAUSE_FLAG.exists():
        PAUSE_FLAG.write_text("paused by user\n", encoding="utf-8")
    print("nightly: paused")

def cmd_resume(args):
    if PAUSE_FLAG.exists():
        PAUSE_FLAG.unlink()
    print("nightly: resumed")

def cmd_export(args):
    name = safe_name(args.name)
    dest = bundle_dir(name)
    if not dest.exists():
        print(f"error: bundle '{name}' not found in {BUNDLES}", file=sys.stderr)
        sys.exit(1)
    out = Path(args.output) if args.output else (REPO / f"bundle_{name}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        m = dest / "manifest.json"
        if m.exists():
            z.write(m, "manifest.json")
        for g in ONNX_GRAPHS:
            f = dest / BUNDLE_GRAPH_FILE[g]
            if f.exists():
                z.write(f, f"onnx/{g}.onnx")
            else:
                print(f"warn: {f.name} missing, skipping", file=sys.stderr)
        fb = dest / "feedback.jsonl"
        if fb.exists():
            z.write(fb, "feedback.jsonl")
    size_mb = out.stat().st_size / 1e6
    print(f"exported: {out}  ({size_mb:.1f} MB)")
    print("share this zip; recipient runs:  python tools/bundle.py import <zip>")

def cmd_import(args):
    zip_path = Path(args.path)
    if not zip_path.exists():
        print(f"error: {args.path} not found", file=sys.stderr)
        sys.exit(1)
    # The bundle name NEVER comes from the zip: only --name (default: the
    # literal "imported"). The prefix is derived from that validated name.
    name = safe_name(args.name) if args.name else "imported"
    dest = bundle_dir(name)
    data = read_members(zip_path)
    if "manifest" not in data:
        print("error: zip has no manifest.json (not a Typability bundle?)", file=sys.stderr)
        sys.exit(1)
    if dest.exists() and not args.force:
        print(f"error: bundle '{name}' already exists; use --force to overwrite", file=sys.stderr)
        sys.exit(1)
    dest.mkdir(parents=True, exist_ok=True)
    write_members(dest, data)
    # rewrite the manifest with OUR name so the copy on disk is self-consistent
    j = parse_manifest(data["manifest"])
    j["name"] = name
    j["imported_at"] = datetime.now().isoformat(timespec="seconds")
    (dest / "manifest.json").write_text(
        json.dumps(j, indent=2, ensure_ascii=False), encoding="utf-8")
    deploy_bundle(dest, name)
    print(f"imported bundle: {name}")
    print(f"  files: {dest}")
    print("mount it:  python tools/bundle.py mount " + name)

def cmd_restart(args):
    script = REPO / "tools" / "restart-engine.cmd"
    if script.exists():
        subprocess.run(["cmd", "/c", str(script)], check=False)
    else:
        print("restart-engine.cmd not found; restart the engine manually")

def main():
    ap = argparse.ArgumentParser(description="Typability model-bundle manager")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="show what is mounted")
    sub.add_parser("list", help="list available bundles")
    p = sub.add_parser("capture", help="snapshot the live personal model into a bundle")
    p.add_argument("name")
    p = sub.add_parser("mount", help="plug a bundle in")
    p.add_argument("name")
    sub.add_parser("unmount", help="back to the base model")
    sub.add_parser("pause", help="stop the nightly pipeline from touching the model")
    sub.add_parser("resume", help="let the nightly pipeline run again")
    p = sub.add_parser("export", help="package a bundle for sharing")
    p.add_argument("name")
    p.add_argument("-o", "--output")
    p = sub.add_parser("import", help="unpack a shared bundle")
    p.add_argument("path")
    p.add_argument("--name", help="bundle name (default: imported)")
    p.add_argument("--force", action="store_true")
    sub.add_parser("restart", help="restart the sidecar to apply a mount/unmount")
    args = ap.parse_args()
    {
        "status": cmd_status, "list": cmd_list, "capture": cmd_capture,
        "mount": cmd_mount, "unmount": cmd_unmount, "export": cmd_export,
        "import": cmd_import, "restart": cmd_restart,
        "pause": cmd_pause, "resume": cmd_resume,
    }[args.cmd](args)

if __name__ == "__main__":
    main()
