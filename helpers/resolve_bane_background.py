#!/usr/bin/env python3

"""Resolve BANE background estimation parameters from FITS metadata."""

import argparse
import json
import math
import sys
from pathlib import Path


MAX_BEAM_FACTOR = 1000.0


def get_beam_width_pixels(filepath):
	"""Return the equivalent synthesized beam FWHM in pixels.

	The geometric mean of BMAJ and BMIN defines the equivalent
	circular beam width. The projected celestial pixel area accounts
	for the image pixel scale, including rotated WCS transformations.
	"""
	from astropy.io import fits
	from astropy.wcs import WCS
	from astropy.wcs.utils import proj_plane_pixel_area

	header = fits.getheader(filepath)

	# - Read and validate synthesized beam metadata.
	try:
		bmaj = float(header["BMAJ"])
		bmin = float(header["BMIN"])
	except (KeyError, TypeError, ValueError):
		raise ValueError("Missing or invalid BMAJ/BMIN in FITS header")

	if not all(math.isfinite(v) and v > 0 for v in (bmaj, bmin)):
		raise ValueError("Invalid synthesized beam dimensions")

	# - Determine the equivalent angular pixel size from the celestial WCS.
	wcs = WCS(header).celestial

	if wcs.pixel_n_dim != 2:
		raise ValueError("A valid two-dimensional celestial WCS is required")

	pixel_area = float(proj_plane_pixel_area(wcs))

	if not math.isfinite(pixel_area) or pixel_area <= 0:
		raise ValueError("Invalid celestial pixel area")

	# - FITS beam axes and celestial WCS are expressed in degrees.
	return math.sqrt(bmaj * bmin / pixel_area)


def resolve_background_parameters(
	filepath,
	box_px=None,
	grid_px=None,
	box_beam=0.0,
	grid_beam=0.0,
):
	"""Resolve pixel and beam-based BANE background parameters.

	A positive beam factor overrides its corresponding pixel value.
	Zero preserves the legacy pixel-based behaviour.

	None pixel values permit BANE to use its native automatic defaults.
	"""

	# - Validate beam scaling factors.
	for name, value in (
		("bkgboxbeam", box_beam),
		("bkggridbeam", grid_beam),
	):
		if not math.isfinite(value) or not 0 <= value <= MAX_BEAM_FACTOR:
			raise ValueError(
				"Invalid {}: expected a finite value between 0 and {}".format(
					name, MAX_BEAM_FACTOR,
				)
			)

	beam_width = None

	# - Inspect the FITS header only when beam scaling is requested.
	if box_beam > 0 or grid_beam > 0:
		beam_width = get_beam_width_pixels(filepath)

	# - Convert beam widths into the nearest integer pixel dimensions.
	#   Use explicit half-up rounding rather than Python's banker's rounding.
	if box_beam > 0:
		box_px = int(math.floor(box_beam * beam_width + 0.5))

		if not 5 <= box_px <= 10000:
			raise ValueError("Converted bkgbox is outside [5, 10000] pixels")

	if grid_beam > 0:
		grid_px = int(math.floor(grid_beam * beam_width + 0.5))

		if not 5 <= grid_px <= 1000:
			raise ValueError("Converted bkggrid is outside [5, 1000] pixels")

	# - Check the effective geometry when beam scaling is active.
	if beam_width is not None and box_px is not None and grid_px is not None:
		if grid_px >= box_px:
			raise ValueError("Background grid must be smaller than background box")

	return {
		"beam_fwhm_pixels": beam_width,
		"bkgboxbeam": box_beam,
		"bkggridbeam": grid_beam,
		"bkgbox": box_px,
		"bkggrid": grid_px,
	}


def main():
	"""Resolve parameters and emit command-line options for BANE."""

	parser = argparse.ArgumentParser(
		description="Resolve pixel and beam-scaled BANE background options",
	)

	parser.add_argument("--image", required=True)
	parser.add_argument("--box-px", default="")
	parser.add_argument("--grid-px", default="")
	parser.add_argument("--box-beam", type=float, default=0.0)
	parser.add_argument("--grid-beam", type=float, default=0.0)
	parser.add_argument("--report", default="")

	args = parser.parse_args()

	try:
		box_px = int(args.box_px) if args.box_px else None
		grid_px = int(args.grid_px) if args.grid_px else None

		result = resolve_background_parameters(
			filepath=args.image,
			box_px=box_px,
			grid_px=grid_px,
			box_beam=args.box_beam,
			grid_beam=args.grid_beam,
		)

		# - Log the resolved values for execution provenance.
		print(
			"INFO: Resolved BANE background parameters: {}".format(
				json.dumps(result, allow_nan=False)
			),
			file=sys.stderr,
		)

		# - Save a diagnostic product for beam-scaled executions.
		if args.report and result["beam_fwhm_pixels"] is not None:
			Path(args.report).write_text(
				json.dumps(result, indent=2, allow_nan=False),
				encoding="utf-8",
			)

	except Exception as exc:
		parser.error(str(exc))

	# - Standard output contains only BANE command-line arguments.
	options = []

	if result["bkggrid"] is not None:
		options.extend(["--grid", str(result["bkggrid"]), str(result["bkggrid"])])

	if result["bkgbox"] is not None:
		options.extend(["--box", str(result["bkgbox"]), str(result["bkgbox"])])

	print(" ".join(options))

	return 0


if __name__ == "__main__":
	sys.exit(main())
