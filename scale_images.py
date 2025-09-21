#!/usr/bin/env python3
"""
Scale images by a given percentage and write the results to an output folder.

Defaults:
- Input folder: images
- Output folder: images-scaled

Features:
- Resizes with high-quality LANCZOS resampling
- Preserves original format by default (optional WebP conversion)
- Optional lossless size reductions: optimize and strip-metadata

Example usage:
  uv run scale_images.py --percent 50
  uv run scale_images.py --percent 60 --input-dir images --output-dir images-scaled --optimize --strip-metadata
  uv run scale_images.py --percent 60 --to-webp --quality 85

If Pillow is not installed:
  uv pip install pillow

"""
from __future__ import annotations

import argparse
import sys
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable, Tuple

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.stderr.write(
        "Pillow (PIL) is not installed. Install it with:\n\n  uv pip install pillow\n\n"
    )
    sys.exit(1)

# Make Pillow more robust for large images
Image.MAX_IMAGE_PIXELS = None

SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def find_images(input_dir: Path) -> Iterable[Path]:
    return (p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def derive_output_path(src: Path, input_dir: Path, output_dir: Path, to_webp: bool) -> Path:
    rel = src.relative_to(input_dir)
    if to_webp:
        return (output_dir / rel).with_suffix(".webp")
    return output_dir / rel


def resize_image(im: Image.Image, percent: int) -> Image.Image:
    # Honor EXIF orientation
    im = ImageOps.exif_transpose(im)
    w, h = im.size
    # Compute new size with a minimum of 1px per dimension
    nw = max(1, (w * percent) // 100)
    nh = max(1, (h * percent) // 100)
    if (nw, nh) == (w, h):
        return im
    return im.resize((nw, nh), resample=Image.Resampling.LANCZOS)


def build_save_params(fmt: str, quality: int, optimize: bool, strip_metadata: bool, webp_lossless: bool) -> Tuple[dict, dict]:
    """
    Returns (extra_info, save_kwargs)
    - extra_info is for format-specific metadata to pass (e.g., exif)
    - save_kwargs are generic save options
    """
    extra_info = {}
    save_kwargs = {}

    fmt_lower = fmt.lower()

    if fmt_lower in {"jpeg", "jpg"}:
        save_kwargs.update({
            "format": "JPEG",
            "quality": quality,
            "optimize": optimize,
            "progressive": True,
        })
        if not strip_metadata:
            # Keep EXIF if present
            # We'll attach it below when available
            pass
    elif fmt_lower == "png":
        save_kwargs.update({
            "format": "PNG",
            "optimize": optimize,
            # compress_level: 0 (no) .. 9 (max). Pillow default is 9.
            # We keep default; optimize often yields good results.
        })
    elif fmt_lower == "webp":
        save_kwargs.update({
            "format": "WEBP",
            # When lossless=True, quality is ignored
            "lossless": webp_lossless,
            "quality": quality,
            "method": 6,  # slower, better compression
        })
    else:
        # Fallback to original format
        save_kwargs.update({"format": fmt})

    # extra_info is intentionally empty unless we choose to pass EXIF/ICC explicitly
    return extra_info, save_kwargs


def save_image(im: Image.Image, dst: Path, original: Image.Image, fmt: str, quality: int, optimize: bool, strip_metadata: bool, webp_lossless: bool) -> None:
    ensure_dir(dst.parent)

    # Base save parameters
    extra_info, save_kwargs = build_save_params(fmt, quality, optimize, strip_metadata, webp_lossless)

    # Manage metadata
    exif_bytes = original.info.get("exif") if (not strip_metadata and "exif" in original.info) else None
    icc_profile = original.info.get("icc_profile") if (not strip_metadata and "icc_profile" in original.info) else None

    if exif_bytes:
        save_kwargs["exif"] = exif_bytes
    if icc_profile:
        save_kwargs["icc_profile"] = icc_profile

    # Convert modes as needed for target formats
    suffix = dst.suffix.lower()
    target_fmt = "webp" if suffix == ".webp" else (fmt.lower())

    if target_fmt in {"jpeg", "jpg", "webp"}:
        # JPEG/WEBP cannot save in palette or CMYK directly; convert to RGB
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")

    im.save(dst, **save_kwargs)


def process_one(src: Path, input_dir: Path, output_dir: Path, percent: int, quality: int, optimize: bool, strip_metadata: bool, to_webp: bool, webp_lossless: bool) -> Tuple[Path, str]:
    dst = derive_output_path(src, input_dir, output_dir, to_webp)
    try:
        with Image.open(src) as original:
            resized = resize_image(original, percent)
            # Determine format to save
            fmt = "WEBP" if to_webp else (original.format or src.suffix.lstrip(".").upper())
            save_image(resized, dst, original, fmt, quality, optimize, strip_metadata, webp_lossless)
        return dst, "ok"
    except Exception as e:
        return dst, f"error: {e}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Scale images by a percent and write to an output directory.")
    parser.add_argument("--percent", "-p", type=int, required=True, help="Scale percent (e.g., 50 for 50%).")
    parser.add_argument("--input-dir", type=Path, default=Path("images"), help="Input images directory (default: images)")
    parser.add_argument("--output-dir", type=Path, default=Path("images-scaled"), help="Output directory (default: images-scaled)")
    parser.add_argument("--quality", type=int, default=85, help="Quality for JPEG/WEBP (default: 85)")
    parser.add_argument("--optimize", action="store_true", help="Enable lossless optimizer where supported (JPEG/PNG)")
    parser.add_argument("--strip-metadata", action="store_true", help="Strip metadata (EXIF/ICC) for smaller files (lossless)")
    parser.add_argument("--to-webp", action="store_true", help="Convert output to WEBP format")
    parser.add_argument("--webp-lossless", action="store_true", help="Save WEBP losslessly (ignores quality)")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4, help="Number of parallel workers (default: CPU count)")

    args = parser.parse_args()

    if args.percent <= 0:
        print("--percent must be > 0", file=sys.stderr)
        return 2

    input_dir: Path = args.input_dir.resolve()
    output_dir: Path = args.output_dir.resolve()

    if not input_dir.exists() or not input_dir.is_dir():
        print(f"Input directory not found: {input_dir}", file=sys.stderr)
        return 2

    ensure_dir(output_dir)

    print(f"Scanning for images in: {input_dir}")
    images = list(find_images(input_dir))
    if not images:
        print("No supported images found.")
        return 0

    print(f"Found {len(images)} images. Processing with {args.workers} workers...")

    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futures = [
            ex.submit(
                process_one,
                src,
                input_dir,
                output_dir,
                args.percent,
                args.quality,
                args.optimize,
                args.strip_metadata,
                args.to_webp,
                args.webp_lossless,
            )
            for src in images
        ]
        for fut in as_completed(futures):
            results.append(fut.result())

    ok = sum(1 for _, status in results if status == "ok")
    errs = [(dst, status) for dst, status in results if status != "ok"]

    print(f"Done. Succeeded: {ok}, Failed: {len(errs)}")
    if errs:
        print("Failures:")
        for dst, status in errs[:20]:
            print(f"- {dst}: {status}")
        if len(errs) > 20:
            print(f"... and {len(errs) - 20} more")

    return 0 if not errs else 1


if __name__ == "__main__":
    raise SystemExit(main())

