#!/usr/bin/env python3
"""Copy or symlink ``vector_forge/`` into a QGIS profile's plugin folder.

Examples
--------
    python scripts/install_plugin.py                 # symlink into every QGIS 3/4 'default' profile found
    python scripts/install_plugin.py --mode copy     # copy instead of symlink
    python scripts/install_plugin.py --qgis 4 --profile default
    python scripts/install_plugin.py --dest "C:/custom/plugins"   # explicit plugins dir
    python scripts/install_plugin.py --uninstall

Symlink mode means edits in the repo are picked up by Plugin Reloader
immediately. On Windows, symlinks need Developer Mode or an admin shell; if that
fails a directory junction is created instead (no special rights needed).
"""

import argparse
import os
import platform
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "vector_forge")
NAME = "vector_forge"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "data")


def qgis_roots():
    system = platform.system()
    home = os.path.expanduser("~")
    roots = []
    for ver in ("QGIS3", "QGIS4"):
        if system == "Windows":
            base = os.path.join(os.environ.get("APPDATA", ""), "QGIS", ver)
        elif system == "Darwin":
            base = os.path.join(home, "Library", "Application Support", "QGIS", ver)
        else:
            base = os.path.join(home, ".local", "share", "QGIS", ver)
        roots.append((ver[-1], base))
    return roots


def plugin_dirs(qgis_major, profile):
    out = []
    for major, root in qgis_roots():
        if qgis_major and major != qgis_major:
            continue
        prof = os.path.join(root, "profiles", profile)
        if os.path.isdir(prof):
            out.append(os.path.join(prof, "python", "plugins"))
    return out


def remove_target(target):
    # Never rmtree a link/junction: that would delete the repo sources.
    is_junction = getattr(os.path, "isjunction", lambda _p: False)(target)
    if os.path.islink(target) or is_junction or _is_junction(target):
        try:
            os.unlink(target)
        except OSError:
            os.rmdir(target)  # Windows junction
    elif os.path.isdir(target):
        shutil.rmtree(target)
    elif os.path.exists(target):
        os.remove(target)


def _is_junction(path):
    try:
        return bool(os.readlink(path))
    except (OSError, ValueError, AttributeError):
        return False


def link(target):
    try:
        os.symlink(SRC, target, target_is_directory=True)
        return "symlink"
    except OSError:
        if platform.system() != "Windows":
            raise
    subprocess.check_call(["cmd", "/c", "mklink", "/J", target, SRC],
                          stdout=subprocess.DEVNULL)
    return "junction"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=("link", "copy"), default="link")
    ap.add_argument("--qgis", choices=("3", "4"), help="only this QGIS major version")
    ap.add_argument("--profile", default="default")
    ap.add_argument("--dest", help="explicit python/plugins directory")
    ap.add_argument("--uninstall", action="store_true")
    args = ap.parse_args()

    dests = [args.dest] if args.dest else plugin_dirs(args.qgis, args.profile)
    if not dests:
        sys.exit("No QGIS profile found. Start QGIS once or pass --dest.")

    for d in dests:
        os.makedirs(d, exist_ok=True)
        target = os.path.join(d, NAME)
        if os.path.lexists(target):
            remove_target(target)
        if args.uninstall:
            print(f"Removed  {target}")
            continue
        if args.mode == "copy":
            shutil.copytree(SRC, target, ignore=IGNORE)
            how = "copied"
        else:
            how = link(target)
        print(f"{how:9}{target}  ->  {SRC}")
    if not args.uninstall:
        print("\nRestart QGIS (or use Plugin Reloader) and enable 'VectorForge' in "
              "Plugins > Manage and Install Plugins.")


if __name__ == "__main__":
    main()
