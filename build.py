"""Build Pokopia Pace for Linux or Windows using Zig or a native C compiler."""
from pathlib import Path
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tomllib
import zipfile

HERE = Path(__file__).resolve().parent
OUT = HERE / "build"
INCLUDE = HERE / "vendor/modtopia/sdk/include"


def find_compiler(game: Path, zig_arg: Path | None, cc_arg: Path | None):
    if zig_arg is not None:
        zig = zig_arg.resolve()
        if not zig.is_file():
            raise FileNotFoundError(f"Zig was not found at {zig}")
        return [str(zig), "cc"], True
    if cc_arg is not None:
        cc = shutil.which(str(cc_arg)) or (str(cc_arg.resolve()) if cc_arg.is_file() else None)
        if not cc:
            raise FileNotFoundError(f"Compiler was not found: {cc_arg}")
        return [cc], False

    for cand in (game / "tools/build/zig/zig.exe", game / "tools/build/zig/zig"):
        if cand.is_file():
            return [str(cand.resolve()), "cc"], True

    which_zig = shutil.which("zig")
    if which_zig:
        return [which_zig, "cc"], True

    for name in ("clang", "gcc", "cc"):
        found = shutil.which(name)
        if found:
            return [found], False

    raise FileNotFoundError("No compiler found. Install zig, clang, or gcc, or pass --zig / --cc.")


def run(*args, use_zig: bool = False):
    env = dict(os.environ)
    if use_zig:
        env["ZIG_GLOBAL_CACHE_DIR"] = str(OUT / "zig-global")
        env["ZIG_LOCAL_CACHE_DIR"] = str(OUT / "zig-local")
    subprocess.run([str(a) for a in args], cwd=HERE, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--game", type=Path, default=HERE.parent.parent, help="path to the Recompia game directory")
    parser.add_argument("--zig", type=Path, default=None, help="path to the Zig executable")
    parser.add_argument("--cc", type=Path, default=None, help="path to clang or gcc executable")
    args = parser.parse_args()

    game = args.game.resolve()
    try:
        compiler, use_zig = find_compiler(game, args.zig, args.cc)
    except FileNotFoundError as exc:
        parser.error(str(exc))

    OUT.mkdir(exist_ok=True)
    if sys.platform == "win32":
        lib_name = "mod.dll"
        zip_lib_path = "bin/windows-x64/mod.dll"
        test_name = "test_host.exe"
        target_flags = ["-target", "x86_64-windows-gnu"] if use_zig else []
        pic_flags = []
        test_link_flags = []
    else:
        lib_name = "mod.so"
        zip_lib_path = "bin/linux-x64/mod.so"
        test_name = "test_host"
        target_flags = ["-target", "x86_64-linux-gnu"] if use_zig else []
        pic_flags = ["-fPIC"]
        test_link_flags = ["-ldl", "-lm"]

    lib = OUT / lib_name
    test_bin = OUT / test_name
    flags = [*target_flags, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", INCLUDE]

    run(*compiler, *flags, *pic_flags, "-shared", HERE / "mod.c", "-o", lib, use_zig=use_zig)
    run(*compiler, *flags, HERE / "test_host.c", *test_link_flags, "-o", test_bin, use_zig=use_zig)

    meta = tomllib.loads((HERE / "mod.toml").read_text(encoding="utf8"))
    for version in meta["game"]:
        run(test_bin, lib, version)

    package = OUT / f"{meta['id']}-{meta['version']}.pkmod"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.write(HERE / "mod.toml", "mod.toml")
        z.write(lib, zip_lib_path)
        for filename in ("README.md", "README.zh-CN.md", "LICENSE"):
            path = HERE / filename
            if path.is_file():
                z.write(path, filename)
        mt_license = HERE / "vendor/modtopia/LICENSE"
        if mt_license.is_file():
            z.write(mt_license, "licenses/Modtopia-LICENSE")

    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    (OUT / "SHA256.txt").write_text(f"{digest}  {package.name}\n", encoding="utf8")
    print(f"Built {package} ({zip_lib_path})\nSHA256 {digest}")

    if args.install:
        dest = game / "mods" / package.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(package, dest)
        print(f"Installed {dest}")


if __name__ == "__main__":
    main()
