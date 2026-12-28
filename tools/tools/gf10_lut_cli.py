#!/usr/bin/env python3
"""Command-line tool for GF10 M0: High-bit .cube conversion, GF10LUTS.BIN pack/unpack/verify,
and sample image preview rendering.

100% pure PC offline. Zero camera / USB / Flash operations.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gf10_lut_core as core  # noqa: E402


def _collect_inputs(inputs: list[Path], *, recursive: bool = False) -> list[Path]:
    files: list[Path] = []
    supported = {".cube", ".gx3", ".bin"}
    for p in inputs:
        if p.is_dir():
            it = p.rglob("*") if recursive else p.glob("*")
            for child in sorted(it):
                if child.is_file() and (
                    child.suffix.lower() in {".cube", ".gx3"}
                    or child.name.lower().endswith(".packed.bin")
                ):
                    files.append(child)
        elif p.is_file():
            if p.suffix.lower() not in supported and not p.name.lower().endswith(".packed.bin"):
                raise ValueError(f"Unsupported input file type: {p}")
            files.append(p)
        else:
            raise FileNotFoundError(f"Input path not found: {p}")
    return files


def _load_entry_from_path(
    path: Path,
    *,
    name: str | None = None,
    clip: bool = False,
    vlog_lift: bool = False,
    strength_pct: int = 100,
    strict: bool = False,
) -> list[core.LutEntry]:
    low = path.name.lower()
    if low.endswith(".cube"):
        return [
            core.LutEntry.from_cube_file(
                path,
                name=name,
                clip=clip,
                vlog_lift=vlog_lift,
                strength_pct=strength_pct,
                strict=strict,
            )
        ]
    if low.endswith(".gx3"):
        return [core.LutEntry.from_gx3_file(path, name=name)]
    if low.endswith(".packed.bin") or (low.endswith(".bin") and path.stat().st_size == core.GF10LUTS_TABLE_BYTES):
        return [core.LutEntry.from_packed_file(path, name=name)]
    if low.endswith(".bin"):
        _, entries = core.unpack_gf10luts(path.read_bytes())
        return entries
    raise ValueError(f"Cannot recognize LUT input format: {path}")


def cmd_pack(args: argparse.Namespace) -> int:
    entries: list[core.LutEntry] = []

    if args.from_manifest:
        mpath = Path(args.from_manifest)
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        base_dir = Path(args.cube_root) if args.cube_root else mpath.parent
        for row in manifest.get("tables", []):
            cpath = base_dir / row["snapshot_file"]
            disp = row.get("candidate_name") or row.get("menu_label") or cpath.stem
            entries.append(
                core.LutEntry.from_cube_file(
                    cpath,
                    name=disp,
                    clip=args.clip,
                    vlog_lift=args.vlog_lift,
                    strength_pct=args.strength,
                    strict=args.strict,
                )
            )
    else:
        files = _collect_inputs([Path(x) for x in args.inputs], recursive=args.recursive)
        if not files:
            print("ERROR: No valid .cube / .gx3 / .packed.bin inputs found.", file=sys.stderr)
            return 2
        names = args.names or []
        for idx, fpath in enumerate(files):
            custom_name = names[idx] if idx < len(names) else None
            entries.extend(
                _load_entry_from_path(
                    fpath,
                    name=custom_name,
                    clip=args.clip,
                    vlog_lift=args.vlog_lift,
                    strength_pct=args.strength,
                    strict=args.strict,
                )
            )

    if len(entries) > core.GF10LUTS_MAX_ENTRIES:
        print(
            f"ERROR: Got {len(entries)} entries, exceeding max {core.GF10LUTS_MAX_ENTRIES}.",
            file=sys.stderr,
        )
        return 2

    blob = core.pack_gf10luts(entries)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)

    hdr, verified = core.unpack_gf10luts(blob)
    print(f"OK: Wrote {out_path} ({len(blob)} bytes, {len(verified)} LUTs)")
    print(f"    header_crc32={hdr['header_crc32']}  payload_crc32={hdr['payload_crc32']}  sha256={hdr['sha256']}")
    for i, e in enumerate(verified, 1):
        mode = "clip" if e.clip else "delta"
        if e.vlog_lift:
            mode += "+vlog"
        sz = f"{e.src_cube_size}^3" if e.src_cube_size else "raw"
        print(
            f"    [{i:02d}] {e.name:<23s}  {sz:>4s}  {e.strength_pct:3d}%  {mode:<10s}  "
            f"sig=(0x{e.sig0:08x}, 0x{e.sig1:08x})  sha256={e.table_sha256[:12]}..."
        )

    if args.manifest_out:
        m_out = Path(args.manifest_out)
        m_out.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "schema": "gf10-m0-lutpack-manifest-v1",
            "pack_file": out_path.name,
            "header": hdr,
            "entries": [
                {
                    "index": idx + 1,
                    "name": e.name,
                    "strength_pct": e.strength_pct,
                    "clip": e.clip,
                    "vlog_lift": e.vlog_lift,
                    "src_cube_size": e.src_cube_size,
                    "source_path": entries[idx].source_path,
                    "signature_words": [f"0x{e.sig0:08x}", f"0x{e.sig1:08x}"],
                    "table_sha256": e.table_sha256,
                }
                for idx, e in enumerate(verified)
            ],
        }
        m_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"    manifest={m_out}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    path = Path(args.pack_file)
    hdr, entries = core.unpack_gf10luts(path.read_bytes())
    if args.json:
        obj = {
            "file": str(path),
            "header": hdr,
            "entries": [
                {
                    "index": idx + 1,
                    "name": e.name,
                    "strength_pct": e.strength_pct,
                    "clip": e.clip,
                    "vlog_lift": e.vlog_lift,
                    "src_cube_size": e.src_cube_size,
                    "signature_words": [f"0x{e.sig0:08x}", f"0x{e.sig1:08x}"],
                    "table_sha256": e.table_sha256,
                }
                for idx, e in enumerate(entries)
            ],
        }
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return 0

    print(f"File:          {path}")
    print(f"Format:        {hdr['magic']} v{hdr['version']}  (header={hdr['header_size']}B, entry={hdr['entry_size']}B)")
    print(f"Entries:       {hdr['count']} / {core.GF10LUTS_MAX_ENTRIES}  (total={hdr['total_size']} bytes)")
    print(f"Header CRC32:  {hdr['header_crc32']}  [PASS]")
    print(f"Payload CRC32: {hdr['payload_crc32']}  [PASS]")
    print(f"File SHA-256:  {hdr['sha256']}")
    print("-" * 100)
    print(f"{'#':>2s}  {'OSD Name (ASCII)':<23s}  {'Src':>4s}  {'Str':>4s}  {'Mode':<10s}  {'Sig0':<10s}  {'Sig1':<10s}  {'Table SHA-256 (16)'}")
    print("-" * 100)
    for i, e in enumerate(entries, 1):
        mode = "clip" if e.clip else "delta"
        if e.vlog_lift:
            mode += "+vlog"
        sz = f"{e.src_cube_size}^3" if e.src_cube_size else "raw"
        print(
            f"{i:2d}  {e.name:<23s}  {sz:>4s}  {e.strength_pct:3d}%  {mode:<10s}  "
            f"0x{e.sig0:08x}  0x{e.sig1:08x}  {e.table_sha256[:16]}"
        )
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    path = Path(args.pack_file)
    try:
        hdr, entries = core.unpack_gf10luts(path.read_bytes())
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    print(f"PASS format & CRC32: {path} ({hdr['count']} entries, {hdr['total_size']} bytes, sha256={hdr['sha256'][:16]}...)")

    if args.ref_manifest:
        mpath = Path(args.ref_manifest)
        ref = json.loads(mpath.read_text(encoding="utf-8"))
        ref_dir = mpath.parent
        ref_tables = ref["tables"]
        if len(entries) < len(ref_tables):
            print(f"FAIL: pack has {len(entries)} entries, fewer than reference {len(ref_tables)}", file=sys.stderr)
            return 1
        for idx, row in enumerate(ref_tables):
            ref_bytes = (ref_dir / row["table_file"]).read_bytes()
            e = entries[idx]
            if e.packed_table != ref_bytes:
                print(f"FAIL: entry #{idx+1} ({e.name}) does NOT match {row['table_file']} byte-for-byte!", file=sys.stderr)
                return 1
            got_sig = [f"0x{e.sig0:08x}", f"0x{e.sig1:08x}"]
            if got_sig != row["signature_words"]:
                print(f"FAIL: entry #{idx+1} signature {got_sig} != {row['signature_words']}", file=sys.stderr)
                return 1
        print(f"PASS byte-for-byte regression against {len(ref_tables)} v0x013A reference tables!")
    return 0


def cmd_unpack(args: argparse.Namespace) -> int:
    path = Path(args.pack_file)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    hdr, entries = core.unpack_gf10luts(path.read_bytes())

    index = {"source_pack": str(path), "header": hdr, "entries": []}
    for i, e in enumerate(entries, 1):
        safe = e.name.replace(" ", "_").replace("/", "_").replace("\\", "_")
        stem = f"{i:02d}_{safe}"
        packed_file = out_dir / f"{stem}.packed.bin"
        packed_file.write_bytes(e.packed_table)
        rec = {
            "index": i,
            "name": e.name,
            "packed_file": packed_file.name,
            "strength_pct": e.strength_pct,
            "clip": e.clip,
            "vlog_lift": e.vlog_lift,
            "src_cube_size": e.src_cube_size,
            "signature_words": [f"0x{e.sig0:08x}", f"0x{e.sig1:08x}"],
            "table_sha256": e.table_sha256,
        }
        if args.gx3:
            ycc = core.unpack_lut(e.packed_table)
            gx3_file = out_dir / f"{stem}.GX3"
            gx3_file.write_bytes(core.wrap_gx3(ycc, title=e.name))
            rec["gx3_file"] = gx3_file.name
        index["entries"].append(rec)

    (out_dir / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"OK: Unpacked {len(entries)} entries to {out_dir}")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    import numpy as np

    if args.image:
        src_img = core.load_image_rgb(Path(args.image), max_dim=args.max_dim)
    else:
        src_img = core.make_builtin_sample_image(720, 480)

    lut_path = Path(args.lut)
    cube_data = None
    if lut_path.suffix.lower() == ".cube":
        entry = core.LutEntry.from_cube_file(
            lut_path,
            clip=args.clip,
            vlog_lift=args.vlog_lift,
            strength_pct=args.strength,
        )
        cube_data = entry.cube_data
    else:
        _, entries = core.unpack_gf10luts(lut_path.read_bytes())
        slot = args.slot
        if not 1 <= slot <= len(entries):
            print(f"ERROR: slot {slot} out of range 1..{len(entries)}", file=sys.stderr)
            return 2
        entry = entries[slot - 1]

    hw_img = core.apply_hw_lut_to_rgb(src_img, entry.packed_table)
    if args.mode == "hw":
        out_img = hw_img
    elif args.mode == "side-by-side":
        out_img = np.concatenate([src_img, hw_img], axis=1)
    elif args.mode == "split":
        mid = src_img.shape[1] // 2
        out_img = hw_img.copy()
        out_img[:, :mid] = src_img[:, :mid]
        out_img[:, max(0, mid - 1): min(src_img.shape[1], mid + 1)] = 255
    else:
        out_img = hw_img

    out_path = Path(args.out)
    core.save_image_rgb(out_img, out_path)
    msg = f"OK: Saved preview ({out_img.shape[1]}x{out_img.shape[0]}) -> {out_path}"
    if cube_data is not None:
        cube_img = core.apply_cube_to_rgb(src_img, cube_data, strength_pct=args.strength)
        diff = core.compute_preview_diff(hw_img, cube_img)
        msg += (
            f" | HW 9x9x9 vs .cube RMSE: mean={diff['mean_rgb_rmse']}, "
            f"p95={diff['p95_rgb_rmse']}, max={diff['max_rgb_rmse']}"
        )
    print(msg)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="gf10_lut_cli",
        description="GF10 M0 Offline High-Bit .cube Converter, Previewer & GF10LUTS.BIN Packager",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pack = sub.add_parser("pack", help="Convert .cube/.gx3/.packed.bin files and pack into GF10LUTS.BIN")
    p_pack.add_argument("inputs", nargs="*", help="Input .cube / .gx3 / .packed.bin / GF10LUTS.BIN files or folders")
    p_pack.add_argument("-o", "--out", required=True, help="Output GF10LUTS.BIN path")
    p_pack.add_argument("--manifest-out", help="Optional companion JSON manifest path")
    p_pack.add_argument("--from-manifest", help="Build from existing v0x013A/P2 manifest.json")
    p_pack.add_argument("--cube-root", help="Root directory for snapshot_file paths when using --from-manifest")
    p_pack.add_argument("--names", nargs="*", help="Optional custom ASCII names corresponding to inputs")
    p_pack.add_argument("--strength", type=int, default=100, help="LUT strength 0..100 (default 100)")
    p_pack.add_argument("--clip", action="store_true", help="Use clip mode instead of default delta mode")
    p_pack.add_argument("--vlog-lift", action="store_true", help="Apply NOVA V-Log lift lattice sampling")
    p_pack.add_argument("--strict", action="store_true", help="Strict .cube parser validation")
    p_pack.add_argument("-r", "--recursive", action="store_true", help="Recursively scan input directories")
    p_pack.set_defaults(func=cmd_pack)

    p_insp = sub.add_parser("inspect", help="Inspect and verify a GF10LUTS.BIN pack")
    p_insp.add_argument("pack_file", help="Path to GF10LUTS.BIN")
    p_insp.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    p_insp.set_defaults(func=cmd_inspect)

    p_ver = sub.add_parser("verify", help="Verify GF10LUTS.BIN integrity (and optional v0x013A byte regression)")
    p_ver.add_argument("pack_file", help="Path to GF10LUTS.BIN")
    p_ver.add_argument("--ref-manifest", help="Optional a1_offline_candidate/tables/manifest.json for byte regression")
    p_ver.set_defaults(func=cmd_verify)

    p_unp = sub.add_parser("unpack", help="Unpack GF10LUTS.BIN entries to .packed.bin (and optional .GX3)")
    p_unp.add_argument("pack_file", help="Path to GF10LUTS.BIN")
    p_unp.add_argument("-o", "--out-dir", required=True, help="Output directory")
    p_unp.add_argument("--gx3", action="store_true", help="Also emit 2203-byte NOVA .GX3 tables")
    p_unp.set_defaults(func=cmd_unpack)

    p_prev = sub.add_parser("preview", help="Render hardware-simulated preview image")
    p_prev.add_argument("lut", help="Input .cube or GF10LUTS.BIN")
    p_prev.add_argument("-i", "--image", help="Sample JPG/PNG/BMP image (default: built-in color chart)")
    p_prev.add_argument("-o", "--out", required=True, help="Output PNG/JPG/BMP path")
    p_prev.add_argument("--slot", type=int, default=1, help="1-based slot index when input is GF10LUTS.BIN")
    p_prev.add_argument("--strength", type=int, default=100, help="LUT strength 0..100 (for .cube)")
    p_prev.add_argument("--clip", action="store_true", help="Use clip mode (for .cube)")
    p_prev.add_argument("--vlog-lift", action="store_true", help="Use V-Log lift (for .cube)")
    p_prev.add_argument("--mode", choices=["split", "side-by-side", "hw"], default="split")
    p_prev.add_argument("--max-dim", type=int, default=1200, help="Max image dimension for preview")
    p_prev.set_defaults(func=cmd_preview)

    p_gui = sub.add_parser("gui", help="Launch Windows GUI LUT Studio")
    p_gui.set_defaults(func=lambda _a: __import__("gf10_lut_studio").main())

    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
