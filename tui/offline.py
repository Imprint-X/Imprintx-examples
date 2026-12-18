"""Calibrate with five unloaded frames, then infer an ordered grayscale sequence."""

import argparse
from pathlib import Path

import numpy as np
from imprintx_ext import DenseInference
from PIL import Image


def read_grayscale(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("L"))


def read_baselines(channels):
    """Transpose per-channel paths into the SDK's [time, channel, height, width] order."""
    return [[read_grayscale(path) for path in frame] for frame in zip(*channels, strict=True)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline", nargs=5, help="Five unloaded images, defaults to first five inputs"
    )
    parser.add_argument("images", nargs="+", help="192x192 images in acquisition order")
    parser.add_argument("--device-id", type=int, default=0)
    parser.add_argument(
        "--out", type=Path, help="Save the four arrays for each input as an NPZ file"
    )
    args = parser.parse_args()
    refs = args.baseline or args.images[:5]
    if len(refs) != 5:
        parser.error("Provide at least five unloaded frames")
    engine = DenseInference(device_id=args.device_id)
    engine.calibrate_images(read_baselines([refs]))
    print(engine.info)
    if args.out:
        args.out.mkdir(exist_ok=True, parents=True)
    for i, path in enumerate(args.images):
        r = engine.predict_image(read_grayscale(path))
        print(path, "F (N)", r.contact_force_N, "XY (mm)", r.contact_xy_mm)
        if args.out:
            np.savez(
                args.out / f"{i:06d}.npz",
                disp_mm=r.disp,
                force_cal_N=r.force_cal_N,
                contact_force_N=r.contact_force_N,
                contact_xy_mm=np.nan_to_num(r.contact_xy_mm),
            )


if __name__ == "__main__":
    main()
