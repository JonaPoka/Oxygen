#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Windows Build Orchestrator

Layers Oxygen's flags, patches, pruning rules, and domain substitutions cleanly
on top of `upstream/ungoogled-chromium-windows` while adding:
  - Automatic C: drive protection (redirects TEMP, TMP, PIP_CACHE_DIR, CARGO_HOME
    into `E:\\OxygenBrowser\\build\\tmp`).
  - `--low-disk` mode (skips unused x86/arm64 Rust cross-target downloads when
    building x64 and purges `build/download_cache` right after extraction).
  - Staged & incremental developer builds (`--stage prepare|configure|compile|all`).
"""

from __future__ import annotations

import argparse
import configparser
import ctypes
import importlib.util
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from _paths import (
    LOCAL_BUILD_DIR,
    ROOT_DIR,
    UPSTREAM_CORE_DIR,
    UPSTREAM_WIN_DIR,
    get_active_build_dir,
    get_volume_filesystem,
)

def _load_local_script(module_name: str, filename: str):
    spec = importlib.util.spec_from_file_location(
        module_name, Path(__file__).resolve().with_name(filename)
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load scripts/{filename}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


apply_oxygen_patches = _load_local_script("oxygen_patches", "patches.py").apply_oxygen_patches
apply_branding_overlay = _load_local_script("oxygen_branding", "apply_branding.py").apply_branding_overlay
apply_filter_overlay = _load_local_script("oxygen_filters", "apply_filters.py").apply_filter_overlay

sys.path.insert(0, str(UPSTREAM_CORE_DIR / "utils"))
import _extraction  # type: ignore  # noqa: E402
import domain_substitution  # type: ignore  # noqa: E402
import downloads  # type: ignore  # noqa: E402
import patches as uc_patches  # type: ignore  # noqa: E402
import prune_binaries  # type: ignore  # noqa: E402
from _common import ENCODING, USE_REGISTRY, ExtractorEnum, get_logger  # type: ignore  # noqa: E402
sys.path.pop(0)


def _install_nonadmin_7z_tar_extractor() -> None:
    """
    Allows 7-Zip tar extraction to succeed without Administrator elevation on
    Windows when an archive contains Unix symlinks (which Chromium does not use
    on Windows; see _extraction._extract_tar_with_python).
    """
    symlink_err_prefix = (
        "ERROR: Cannot create symbolic link : A required privilege is not held by the client. : "
    )

    def _safe_extract_tar_with_7z(binary, archive_path, output_dir, relative_to):
        if relative_to is not None and (output_dir / relative_to).exists():
            raise FileExistsError(f"Temporary unpacking directory already exists: {output_dir / relative_to}")
        cmd1 = (str(binary), "x", str(archive_path), "-so")
        cmd2 = (str(binary), "x", "-si", "-snld", "-aoa", "-ttar", f"-o{output_dir}")
        proc1 = subprocess.Popen(cmd1, stdout=subprocess.PIPE)
        proc2 = subprocess.Popen(
            cmd2, stdin=proc1.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace"
        )
        assert proc1.stdout is not None
        proc1.stdout.close()
        stdout_data, stderr_data = proc2.communicate()
        proc1.wait()

        if proc1.returncode != 0:
            get_logger().error("7z outer decompression failed (%s)", proc1.returncode)
            raise ChildProcessError(proc1.returncode)

        if proc2.returncode != 0:
            err_lines = [ln.strip() for ln in (stderr_data or "").splitlines() if ln.strip().startswith("ERROR:")]
            if proc2.returncode == 2 and err_lines and all(ln.startswith(symlink_err_prefix) for ln in err_lines):
                for ln in err_lines:
                    stub = Path(ln[len(symlink_err_prefix):].strip())
                    if stub.exists() and not stub.is_dir() and stub.stat().st_size == 0:
                        stub.unlink(missing_ok=True)
                get_logger().info(
                    "Ignored %d Unix symlink(s) during non-admin 7-Zip extraction of %s",
                    len(err_lines),
                    Path(archive_path).name,
                )
            else:
                get_logger().error("7z inner tar extraction failed (%s): %s", proc2.returncode, stderr_data)
                get_logger().debug("stdout: %s", stdout_data)
                raise ChildProcessError(proc2.returncode)

        _extraction._process_relative_to(output_dir, relative_to)

    _extraction._extract_tar_with_7z = _safe_extract_tar_with_7z


_install_nonadmin_7z_tar_extractor()

PATCH_BIN_RELPATH = Path("third_party/git/usr/bin/patch.exe")


def configure_isolated_temp_dirs(build_dir: Path) -> Path:
    """Redirect all temp & cache directories onto the workspace drive (away from C:)."""
    tmp_dir = build_dir / "tmp"
    pip_cache = tmp_dir / "pip-cache"
    cargo_home = tmp_dir / "cargo-home"
    for d in (tmp_dir, pip_cache, cargo_home):
        d.mkdir(parents=True, exist_ok=True)

    os.environ["TEMP"] = str(tmp_dir)
    os.environ["TMP"] = str(tmp_dir)
    os.environ["PIP_CACHE_DIR"] = str(pip_cache)
    os.environ.setdefault("CARGO_HOME", str(cargo_home))
    return tmp_dir


def get_vcvars_path(name: str = "64") -> Path:
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere_exe = Path(pf86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    result = subprocess.run(
        [str(vswhere_exe), "-products", "*", "-prerelease", "-latest", "-property", "installationPath"],
        check=True,
        capture_output=True,
        text=True,
    )
    vcvars_path = Path(result.stdout.strip(), f"VC/Auxiliary/Build/vcvars{name}.bat")
    if not vcvars_path.exists():
        raise RuntimeError(f"Could not find vcvars batch script at: {vcvars_path}")
    return vcvars_path


def run_in_vcvars(*cmd_args: str, cwd: Path, env: dict[str, str] | None = None) -> None:
    cmd_lines = [
        f'call "{get_vcvars_path()}" >nul',
        "set DEPOT_TOOLS_WIN_TOOLCHAIN=0",
        " ".join(f'"{a}"' for a in cmd_args),
        "exit\n",
    ]
    subprocess.run(
        ("cmd.exe", "/k"),
        input="\n".join(cmd_lines),
        check=True,
        cwd=str(cwd),
        encoding=ENCODING,
        env=env,
    )


def build_filtered_downloads_ini(target_arch: str, low_disk: bool, out_ini: Path) -> Path:
    """Optionally strips unused cross-target Rust toolchains in --low-disk mode."""
    src_ini = UPSTREAM_WIN_DIR / "downloads.ini"
    if not low_disk:
        return src_ini

    cfg = configparser.RawConfigParser()
    cfg.read(src_ini, encoding=ENCODING)

    skip_sections: list[str] = []
    if target_arch == "x64":
        skip_sections = ["rust-x86", "rust-arm", "go-arm64"]
    elif target_arch == "x86":
        skip_sections = ["rust-arm", "go-arm64"]
    elif target_arch == "arm64":
        skip_sections = ["rust-x86"]

    for sec in skip_sections:
        if cfg.has_section(sec):
            cfg.remove_section(sec)

    out_ini.parent.mkdir(parents=True, exist_ok=True)
    with open(out_ini, "w", encoding=ENCODING) as fh:
        cfg.write(fh)
    get_logger().info("Low-disk mode: excluded cross-target downloads %s", skip_sections)
    return out_ini


def read_noncomment_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    lines = []
    for raw in path.read_text(encoding=ENCODING).splitlines():
        cleaned = raw.split("#", 1)[0].strip()
        if cleaned:
            lines.append(cleaned)
    return lines


# Exit code of a `--ci` build that ran out of time; the next CI job resumes it.
BUILD_TIMEOUT_EXIT_CODE = 124


class BuildTimeout(Exception):
    pass


def run_in_vcvars_with_timeout(*cmd_args: str, cwd: Path, timeout: float) -> None:
    """Like run_in_vcvars, but stops the build gracefully after `timeout` seconds."""
    cmd_lines = [
        f'call "{get_vcvars_path()}" >nul',
        "set DEPOT_TOOLS_WIN_TOOLCHAIN=0",
        " ".join(f'"{a}"' for a in cmd_args),
        "exit\n",
    ]
    with subprocess.Popen(
        ("cmd.exe", "/k"),
        stdin=subprocess.PIPE,
        cwd=str(cwd),
        encoding=ENCODING,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    ) as proc:
        proc.stdin.write("\n".join(cmd_lines))
        proc.stdin.close()
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            # Ctrl+Break lets Ninja finish writing its logs, so the next run
            # picks up where this one stopped.
            get_logger().info("Build time budget used up; stopping Ninja.")
            for _ in range(3):
                ctypes.windll.kernel32.GenerateConsoleCtrlEvent(1, proc.pid)
                time.sleep(1)
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise BuildTimeout()
        if proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, cmd_args)


def stage_prepare(args: argparse.Namespace, build_dir: Path, source_tree: Path, downloads_cache: Path) -> None:
    if (source_tree / "BUILD.gn").exists() and not args.force_prepare:
        get_logger().info("build/src/BUILD.gn already exists; skipping prepare stage (use --force-prepare to re-run).")
        return

    source_tree.mkdir(parents=True, exist_ok=True)
    downloads_cache.mkdir(parents=True, exist_ok=True)
    extractors = {
        ExtractorEnum.SEVENZIP: args.sevenz_path,
        ExtractorEnum.WINRAR: args.winrar_path,
    }

    target_arch = "x86" if args.x86 else "arm64" if args.arm else "x64"

    if args.tarball:
        get_logger().info("Downloading Chromium lite source tarball...")
        dl_core = downloads.DownloadInfo([UPSTREAM_CORE_DIR / "downloads.ini"])
        downloads.retrieve_downloads(dl_core, downloads_cache, None, True, args.disable_ssl_verification)
        downloads.check_downloads(dl_core, downloads_cache, None)
        get_logger().info("Unpacking Chromium source tarball into %s ...", source_tree)
        downloads.unpack_downloads(dl_core, downloads_cache, None, source_tree, extractors)
    else:
        pgo_target = "win32" if args.x86 else "win-arm64" if args.arm else "win64"
        get_logger().info("Cloning Chromium shallow source tree (PGO=%s)...", pgo_target)
        subprocess.run(
            [
                sys.executable,
                str(UPSTREAM_CORE_DIR / "utils" / "clone.py"),
                "-o",
                str(source_tree),
                "-p",
                pgo_target,
            ],
            cwd=str(UPSTREAM_WIN_DIR),
            check=True,
        )
        subprocess.run(
            [
                sys.executable,
                str(source_tree / "build" / "util" / "lastchange.py"),
                "--minibranch-out",
                str(source_tree / "build" / "util" / "MINIBRANCH"),
            ],
            check=True,
        )

    win_ini = build_filtered_downloads_ini(
        target_arch, args.low_disk, build_dir / "tmp" / "downloads.filtered.ini"
    )
    get_logger().info("Downloading Windows build toolchains...")
    dl_win = downloads.DownloadInfo([win_ini])
    downloads.retrieve_downloads(dl_win, downloads_cache, None, True, args.disable_ssl_verification)
    downloads.check_downloads(dl_win, downloads_cache, None)

    # Binary pruning (upstream + Oxygen extras)
    upstream_pruning = (
        UPSTREAM_CORE_DIR / "pruning.list" if args.tarball else UPSTREAM_WIN_DIR / "pruning.list"
    )
    prune_entries = upstream_pruning.read_text(encoding=ENCODING).splitlines()
    prune_entries.extend(read_noncomment_lines(ROOT_DIR / "pruning.oxygen.list"))
    unremovable = prune_binaries.prune_files(source_tree, prune_entries)
    if unremovable:
        raise RuntimeError(f"Some binaries could not be pruned: {unremovable}")

    # Clean target dirs before unpacking toolchains (matches upstream build.py)
    for clean_dir in (
        source_tree / "third_party" / "microsoft_dxheaders" / "src",
        source_tree / "third_party" / "devtools-frontend" / "src" / "third_party" / "esbuild",
    ):
        if clean_dir.exists():
            shutil.rmtree(clean_dir)
            clean_dir.mkdir(parents=True)

    get_logger().info("Unpacking Windows build toolchains...")
    downloads.unpack_downloads(dl_win, downloads_cache, None, source_tree, extractors)

    if args.low_disk or args.purge_cache:
        get_logger().info("Purging %s to reclaim disk space before compilation...", downloads_cache)
        shutil.rmtree(downloads_cache, ignore_errors=True)

    # Assemble Rust toolchain inside build/src/third_party/rust-toolchain
    populate_rust_toolchain(source_tree, cleanup_staging=args.low_disk)

    # Apply patches: 1) ungoogled-chromium -> 2) ungoogled-chromium-windows.
    # Oxygen's own patches come after domain substitution (below).
    patch_bin = source_tree / PATCH_BIN_RELPATH
    get_logger().info("Applying ungoogled-chromium core patches...")
    uc_patches.apply_patches(
        uc_patches.generate_patches_from_series(UPSTREAM_CORE_DIR / "patches", resolve=True),
        source_tree,
        patch_bin_path=patch_bin,
    )
    get_logger().info("Applying ungoogled-chromium-windows platform patches...")
    uc_patches.apply_patches(
        uc_patches.generate_patches_from_series(UPSTREAM_WIN_DIR / "patches", resolve=True),
        source_tree,
        patch_bin_path=patch_bin,
    )
    # Domain substitution (upstream + Oxygen extras)
    upstream_dom_sub = (
        UPSTREAM_CORE_DIR / "domain_substitution.list"
        if args.tarball
        else UPSTREAM_WIN_DIR / "domain_substitution.list"
    )
    merged_dom_sub = build_dir / "tmp" / "domain_substitution.merged.list"
    dom_text = upstream_dom_sub.read_text(encoding=ENCODING).rstrip("\n")
    oxy_dom_lines = read_noncomment_lines(ROOT_DIR / "domain_substitution.oxygen.list")
    if oxy_dom_lines:
        dom_text += "\n" + "\n".join(oxy_dom_lines)
    merged_dom_sub.write_text(dom_text + "\n", encoding=ENCODING)

    get_logger().info("Applying domain substitutions...")
    domain_substitution.apply_substitution(
        UPSTREAM_CORE_DIR / "domain_regex.list",
        merged_dom_sub,
        source_tree,
        None,
    )

    # Oxygen's patches are made against the domain-substituted tree (they are
    # exported from a built tree), so they go on last.
    get_logger().info("Applying Oxygen overlay patches...")
    apply_oxygen_patches(source_tree, dry_run=False)
    get_logger().info("Applying Oxygen branding assets...")
    apply_branding_overlay(source_tree)
    get_logger().info("Applying Oxygen filter lists...")
    apply_filter_overlay(source_tree)


def populate_rust_toolchain(source_tree: Path, cleanup_staging: bool = False) -> None:
    host_is_64bit = sys.maxsize > 2 ** 32
    rust_dst = source_tree / "third_party" / "rust-toolchain"
    rust_x64 = source_tree / "third_party" / "rust-toolchain-x64"
    rust_x86 = source_tree / "third_party" / "rust-toolchain-x86"
    rust_arm = source_tree / "third_party" / "rust-toolchain-arm"
    rust_x64_dev = source_tree / "third_party" / "rust-toolchain-x64-dev"
    flag_file = rust_dst / "INSTALLED_VERSION"

    if flag_file.exists():
        return

    for rust_src in (rust_x64, rust_x86, rust_arm):
        if not rust_src.exists():
            continue
        for dir_to_copy in ("bin", "lib"):
            if dir_to_copy == "bin" and (host_is_64bit != (rust_src == rust_x64)):
                continue
            target_dir = rust_dst / dir_to_copy
            target_dir.mkdir(parents=True, exist_ok=True)
            for cp_src in rust_src.glob(f"*/{dir_to_copy}/*"):
                cp_dst = target_dir / cp_src.name
                if cp_src.is_dir():
                    shutil.copytree(cp_src, cp_dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(cp_src, cp_dst)

    if rust_x64_dev.exists():
        for cp_src in rust_x64_dev.glob("*/lib/*"):
            shutil.copytree(cp_src, rust_dst / "lib" / cp_src.name, dirs_exist_ok=True)

    flag_file.parent.mkdir(parents=True, exist_ok=True)
    with open(flag_file, "w", encoding=ENCODING) as fh:
        subprocess.run([str(rust_dst / "bin" / "rustc.exe"), "--version"], stdout=fh, check=True)

    if cleanup_staging:
        for staging_dir in (rust_x64, rust_x86, rust_arm, rust_x64_dev):
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)


def compose_args_gn(args: argparse.Namespace, source_tree: Path) -> str:
    core_flags = (UPSTREAM_CORE_DIR / "flags.gn").read_text(encoding=ENCODING)
    win_flags = (UPSTREAM_WIN_DIR / "flags.windows.gn").read_text(encoding=ENCODING)
    if args.x86:
        win_flags = win_flags.replace("x64", "x86") + "\nv8_enable_drumbrake=false\n"
    elif args.arm:
        win_flags = win_flags.replace("x64", "arm64")
    if args.tarball:
        win_flags += "\nchrome_pgo_phase=0\n"

    clang_spec = importlib.util.find_spec("clang")
    if clang_spec is None or not clang_spec.submodule_search_locations:
        raise RuntimeError("Python `clang` module not found. Run within Oxygen's `.venv`.")

    libclang_so = source_tree / "third_party" / "llvm-build" / "Release+Asserts" / "bin" / "libclang.dll"
    libclang_bindings_dir = Path(list(clang_spec.submodule_search_locations)[0]).parent
    win_flags += f'\nv8_metagen_libclang_so="{libclang_so.resolve().as_posix()}"\n'
    win_flags += f'v8_metagen_libclang_bindings_dir="{libclang_bindings_dir.resolve().as_posix()}"\n'

    oxygen_flags_file = ROOT_DIR / "flags" / "oxygen.gn"
    oxygen_flags = oxygen_flags_file.read_text(encoding=ENCODING) if oxygen_flags_file.exists() else ""

    # Deduplicate keys keeping the LAST assignment (so Oxygen flags cleanly override upstream)
    ordered: dict[str, str] = {}
    passthrough: list[str] = []
    for block in (core_flags, win_flags, oxygen_flags):
        for raw_line in block.splitlines():
            stripped = raw_line.split("#", 1)[0].strip()
            if not stripped:
                continue
            if "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
                ordered[key] = stripped
            else:
                passthrough.append(stripped)

    lines = ["# Auto-generated by Oxygen scripts/build.py — edit flags/oxygen.gn instead"]
    lines.extend(passthrough)
    lines.extend(ordered.values())
    return "\n".join(lines) + "\n"


def stage_configure(args: argparse.Namespace, source_tree: Path) -> None:
    out_dir = source_tree / "out" / "Default"
    if args.ci and (out_dir / "build.ninja").exists():
        get_logger().info("out/Default is already configured; resuming the build.")
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    args_gn_text = compose_args_gn(args, source_tree)
    (out_dir / "args.gn").write_text(args_gn_text, encoding=ENCODING)
    get_logger().info("Wrote merged GN configuration to %s", out_dir / "args.gn")

    gn_exe = out_dir / "gn.exe"
    if not gn_exe.exists():
        get_logger().info("Bootstrapping gn.exe ...")
        run_in_vcvars(
            sys.executable,
            r"tools\gn\bootstrap\bootstrap.py",
            "-o",
            r"out\Default\gn.exe",
            "--skip-generate-buildfiles",
            cwd=source_tree,
        )

    get_logger().info("Running gn gen out\\Default ...")
    run_in_vcvars(r"out\Default\gn.exe", "gen", r"out\Default", "--fail-on-unused-args", cwd=source_tree)


def ensure_rust_host_tools(source_tree: Path) -> None:
    bindgen_exe = source_tree / "third_party" / "rust-toolchain" / "bin" / "bindgen.exe"
    if not bindgen_exe.exists():
        get_logger().info("Building bindgen.exe ...")
        run_in_vcvars(sys.executable, r"tools\rust\build_bindgen.py", "--skip-test", cwd=source_tree)

    crubit_root = source_tree / "third_party" / "rust-toolchain" / "crubit"
    crubit_exe = crubit_root / "bin" / "cc_bindings_from_rs.exe"
    if not crubit_exe.exists():
        get_logger().info("Building Crubit cc_bindings_from_rs.exe ...")
        rust_bin = (source_tree / "third_party" / "rust-toolchain" / "bin").resolve()
        crubit_target = (source_tree / "out" / "crubit").resolve()
        crubit_env = dict(os.environ)
        crubit_env["RUSTC"] = str(rust_bin / "rustc.exe")
        crubit_env["CARGO_HOME"] = str(crubit_target / "cargo_home")
        crubit_env["RUSTFLAGS"] = "-Ctarget-feature=+crt-static"
        run_in_vcvars(
            str(rust_bin / "cargo.exe"),
            "build",
            "--release",
            "--locked",
            "-p",
            "cc_bindings_from_rs",
            "--bin",
            "cc_bindings_from_rs",
            "--manifest-path",
            str((crubit_root / "lib" / "third_party" / "crubit" / "Cargo.toml").resolve()),
            "--target-dir",
            str(crubit_target),
            cwd=source_tree,
            env=crubit_env,
        )
        crubit_exe.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(crubit_target / "release" / "cc_bindings_from_rs.exe", crubit_exe)
        for dll in rust_bin.glob("*.dll"):
            shutil.copy2(dll, crubit_exe.parent / dll.name)
        subprocess.run([str(crubit_exe), "--help"], stdout=subprocess.DEVNULL, check=True)


def stage_compile(args: argparse.Namespace, source_tree: Path) -> None:
    populate_rust_toolchain(source_tree)
    ensure_rust_host_tools(source_tree)

    ninja_cmd = [r"third_party\ninja\ninja.exe"]
    if args.jobs is not None:
        ninja_cmd.extend(["-j", str(args.jobs)])
    ninja_cmd.extend(["-C", r"out\Default"])
    ninja_cmd.extend(args.targets)

    get_logger().info("Starting Ninja build: %s", " ".join(ninja_cmd))
    if args.ci:
        run_in_vcvars_with_timeout(
            *ninja_cmd, cwd=source_tree, timeout=args.timeout_hours * 3600
        )
    else:
        run_in_vcvars(*ninja_cmd, cwd=source_tree)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=("all", "prepare", "configure", "compile"),
        default="all",
        help="Run the full pipeline or a single development stage (default: all).",
    )
    parser.add_argument(
        "--tarball",
        action="store_true",
        help="Fetch the ~0.91 GB Chromium lite tarball instead of shallow git clones (~10-15 GB less disk usage; sets chrome_pgo_phase=0).",
    )
    parser.add_argument(
        "--low-disk",
        action="store_true",
        help="Skip unused cross-architecture Rust toolchains and purge build/download_cache after extraction (~3-4 GB saved).",
    )
    parser.add_argument(
        "--purge-cache",
        action="store_true",
        help="Delete build/download_cache once archives are unpacked.",
    )
    parser.add_argument(
        "--force-prepare",
        action="store_true",
        help="Re-run prepare stage even if build/src/BUILD.gn already exists.",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=None,
        help="Number of parallel Ninja jobs (default: Ninja auto-detect).",
    )
    parser.add_argument(
        "--targets",
        nargs="+",
        default=["chrome", "chromedriver", "mini_installer"],
        help="Ninja targets to compile (e.g. `--targets chrome` for fast dev iteration).",
    )
    parser.add_argument(
        "--ci",
        action="store_true",
        help="Continuous-integration mode: resume an existing build tree, stop "
        "the compile after --timeout-hours with exit code 124 so another job "
        "can continue it, and package the installer and zip when it finishes.",
    )
    parser.add_argument(
        "--timeout-hours",
        type=float,
        default=4.5,
        help="Compile time budget in --ci mode (default: %(default)s).",
    )
    parser.add_argument("--x86", action="store_true", help="Target 32-bit x86 instead of x64.")
    parser.add_argument("--arm", action="store_true", help="Target Windows ARM64 instead of x64.")
    parser.add_argument("--disable-ssl-verification", action="store_true")
    parser.add_argument("--7z-path", dest="sevenz_path", default=USE_REGISTRY)
    parser.add_argument("--winrar-path", dest="winrar_path", default=USE_REGISTRY)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    build_dir = get_active_build_dir()
    fs_type = get_volume_filesystem(build_dir)
    if fs_type.upper() != "NTFS":
        raise RuntimeError(
            f"Active build directory {build_dir} is on {fs_type}, not NTFS! "
            r"Run `powershell -ExecutionPolicy Bypass -File scripts\mount_build_disk.ps1` first."
        )
    source_tree = build_dir / "src"
    downloads_cache = build_dir / "download_cache"
    get_logger().info("Active NTFS build root: %s", build_dir)

    tmp_dir = configure_isolated_temp_dirs(build_dir)
    get_logger().info("Redirected TEMP/TMP/PIP/CARGO caches to %s (protecting C: drive)", tmp_dir)

    if args.stage in ("all", "prepare"):
        stage_prepare(args, build_dir, source_tree, downloads_cache)
    if args.stage in ("all", "configure"):
        stage_configure(args, source_tree)
    if args.stage in ("all", "compile"):
        try:
            stage_compile(args, source_tree)
        except BuildTimeout:
            return BUILD_TIMEOUT_EXIT_CODE
        if args.ci:
            subprocess.run(
                [sys.executable, str(Path(__file__).with_name("package.py"))],
                check=True,
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
