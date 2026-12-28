"""Regression tests for beam-scaled BANE background parameters."""

import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from astropy.io import fits

from helpers.resolve_bane_background import (
	get_beam_width_pixels,
	resolve_background_parameters,
)


SCRIPTS = Path(__file__).resolve().parents[1]


def make_test_image(
	path,
	bmaj_arcsec=15.0,
	bmin_arcsec=15.0,
	pixel_x_arcsec=4.0,
	pixel_y_arcsec=4.0,
):
	"""Create a synthetic FITS image with known beam and WCS metadata."""

	header = fits.Header()

	header["CTYPE1"] = "RA---TAN"
	header["CTYPE2"] = "DEC--TAN"
	header["CUNIT1"] = "deg"
	header["CUNIT2"] = "deg"
	header["CRVAL1"] = 180.0
	header["CRVAL2"] = -30.0
	header["CRPIX1"] = 16.0
	header["CRPIX2"] = 16.0
	header["CDELT1"] = -pixel_x_arcsec / 3600.0
	header["CDELT2"] = pixel_y_arcsec / 3600.0
	header["BMAJ"] = bmaj_arcsec / 3600.0
	header["BMIN"] = bmin_arcsec / 3600.0
	header["BPA"] = 0.0

	fits.writeto(
		path,
		np.zeros((32, 32), dtype=np.float32),
		header,
		overwrite=True,
	)


class TestBeamBackgroundParameters(unittest.TestCase):
	"""Verify background scaling and backward compatibility."""

	def setUp(self):
		self.tmpdir = tempfile.TemporaryDirectory()
		self.root = Path(self.tmpdir.name)
		self.image = self.root / "image.fits"
		make_test_image(self.image)

	def tearDown(self):
		self.tmpdir.cleanup()

	def test_beam_width(self):
		self.assertAlmostEqual(get_beam_width_pixels(self.image), 3.75)

	def test_beam_parameters_override_pixel_values(self):
		result = resolve_background_parameters(
			self.image,
			box_px=100,
			grid_px=20,
			box_beam=20.0,
			grid_beam=4.0,
		)

		self.assertEqual(result["bkgbox"], 75)
		self.assertEqual(result["bkggrid"], 15)

	def test_mixed_units(self):
		result = resolve_background_parameters(
			self.image,
			box_px=100,
			grid_px=20,
			box_beam=20.0,
			grid_beam=0.0,
		)

		self.assertEqual(result["bkgbox"], 75)
		self.assertEqual(result["bkggrid"], 20)

	def test_legacy_parameters_do_not_require_fits_metadata(self):
		result = resolve_background_parameters(
			self.root / "nonexistent.fits",
			box_px=100,
			grid_px=20,
		)

		self.assertEqual(result["bkgbox"], 100)
		self.assertEqual(result["bkggrid"], 20)
		self.assertIsNone(result["beam_fwhm_pixels"])

	def test_native_bane_defaults_preserved(self):
		result = resolve_background_parameters(
			self.root / "nonexistent.fits",
		)

		self.assertIsNone(result["bkgbox"])
		self.assertIsNone(result["bkggrid"])

	def test_elliptical_beam_and_rectangular_pixels(self):
		make_test_image(
			self.image,
			bmaj_arcsec=20.0,
			bmin_arcsec=5.0,
			pixel_x_arcsec=2.0,
			pixel_y_arcsec=8.0,
		)

		expected = math.sqrt(20.0 * 5.0 / (2.0 * 8.0))

		self.assertAlmostEqual(
			get_beam_width_pixels(self.image),
			expected,
		)

	def test_missing_beam_metadata(self):
		with fits.open(self.image, mode="update") as hdul:
			del hdul[0].header["BMAJ"]

		with self.assertRaisesRegex(ValueError, "BMAJ/BMIN"):
			resolve_background_parameters(
				self.image,
				box_beam=20.0,
			)

	def test_invalid_beam_factors(self):
		for value in (-1.0, float("nan"), float("inf"), 1001.0):
			with self.subTest(value=value):
				with self.assertRaises(ValueError):
					resolve_background_parameters(
						self.image,
						box_beam=value,
					)

	def test_invalid_converted_pixel_size(self):
		with self.assertRaisesRegex(ValueError, "Converted bkgbox"):
			resolve_background_parameters(
				self.image,
				box_beam=0.1,
			)

	def test_invalid_grid_box_geometry(self):
		with self.assertRaisesRegex(ValueError, "grid must be smaller"):
			resolve_background_parameters(
				self.image,
				box_beam=10.0,
				grid_beam=20.0,
			)

	def test_cli_output(self):
		report = self.root / "background-parameters.json"

		result = subprocess.run(
			[
				sys.executable,
				str(SCRIPTS / "helpers" / "resolve_bane_background.py"),
				"--image", str(self.image),
				"--box-px", "100",
				"--grid-px", "20",
				"--box-beam", "20",
				"--grid-beam", "4",
				"--report", str(report),
			],
			capture_output=True,
			text=True,
		)

		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertEqual(result.stdout.strip(), "--grid 15 15 --box 75 75")
		self.assertTrue(report.is_file())

	def test_submitter_background_arguments(self):
		"""Verify actual BANE arguments in generated execution scripts."""

		for beam_mode in (False, True):
			with self.subTest(beam_mode=beam_mode):
				bindir = self.root / "bin"
				bindir.mkdir(exist_ok=True)

				jobdir = self.root / (
					"job-beam" if beam_mode else "job-pixel"
				)
				jobdir.mkdir()

				capture = jobdir / "bane-arguments.txt"

				# - Mock BANE and record its actual command-line arguments.
				bane = bindir / "BANE"
				bane.write_text(
					'#!/bin/bash\n'
					'printf "%s\\n" "$@" > "$BANE_CAPTURE"\n'
					'image="${!#}"\n'
					'touch "${image%.*}_bkg.fits" "${image%.*}_rms.fits"\n'
				)

				finder = bindir / "aegean"
				finder.write_text(
					'#!/bin/bash\n'
					'echo "INFO aegean - main: found 0 sources total"\n'
				)

				for path in (bane, finder):
					path.chmod(0o755)

				env = dict(
					os.environ,
					PATH="{}:{}:{}".format(
						bindir,
						Path(sys.executable).parent,
						os.environ["PATH"],
					),
					BANE_CAPTURE=str(capture),
				)

				cmd = [
					"bash", "-e",
					str(SCRIPTS / "aegean_submitter.sh"),
					"--inputfile={}".format(self.image),
					"--jobdir={}".format(jobdir),
					"--outdir={}".format(jobdir),
					"--bkgbox=100",
					"--bkggrid=20",
					"--no-logredir",
					"--run",
				]

				if beam_mode:
					cmd.extend([
						"--bkgboxbeam=20",
						"--bkggridbeam=4",
					])

				result = subprocess.run(
					cmd,
					env=env,
					capture_output=True,
					text=True,
				)

				self.assertEqual(
					result.returncode, 0,
					result.stdout + result.stderr,
				)

				args = capture.read_text().splitlines()

				box = args.index("--box")
				grid = args.index("--grid")

				expected_box = "75" if beam_mode else "100"
				expected_grid = "15" if beam_mode else "20"

				self.assertEqual(args[box + 1:box + 3], [expected_box] * 2)
				self.assertEqual(args[grid + 1:grid + 3], [expected_grid] * 2)

				self.assertEqual(
					(jobdir / "background-parameters.json").exists(),
					beam_mode,
				)


if __name__ == "__main__":
	unittest.main()
