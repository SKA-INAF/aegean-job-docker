"""Integration regression tests with mocked scientific executables."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(os.environ["AEGEAN_SCRIPTS_DIR"]).resolve()


class TestAegeanJob(unittest.TestCase):

	def run_job(self, mode, redirect=False, preexisting=False):
		"""Run the script generator with controlled Aegean outputs."""

		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)

			bindir = root / "bin"
			jobdir = root / "job"
			outdir = root / "out"

			for directory in (bindir, jobdir, outdir):
				directory.mkdir()

			# - Create a dummy input image.
			image = (jobdir if preexisting else root) / "input.fits"
			image.write_bytes(b"dummy FITS")

			# - Mock successful BANE execution.
			bane = bindir / "BANE"
			bane.write_text(
				'#!/bin/bash\n'
				'image="${!#}"\n'
				'touch "${image%.*}_bkg.fits" "${image%.*}_rms.fits"\n'
			)

			# - Mock different scientific execution outcomes.
			finder = bindir / "aegean"
			finder.write_text('''#!/bin/bash
case "$AEGEAN_TEST_MODE" in
	empty)
		echo "INFO aegean - main: found 0 sources total"
		;;
	failure)
		echo "INFO aegean - main: found 0 sources total"
		exit 7
		;;
	missing)
		echo "INFO aegean - main: found 2 sources total"
		;;
	unknown)
		echo "No catalogue files generated"
		;;
	partial)
		echo "INFO aegean - main: found 0 sources total"
		touch catalog-input_isle.tab
		;;
esac
exit 0
''')

			for path in (bane, finder):
				path.chmod(0o755)

			# - Use the actual JSON converter.
			converter = bindir / "make_json_catalog.py"
			converter_cmd = shlex.join([
				sys.executable,
				str(SCRIPTS / "make_json_catalog.py"),
			])

			converter.write_text(
				f'#!/bin/bash\nexec {converter_cmd} "$@"\n'
			)

			converter.chmod(0o755)

			env = dict(
				os.environ,
				PATH=f"{bindir}:{os.environ['PATH']}",
				AEGEAN_TEST_MODE=mode,
			)

			cmd = [
				"bash", "-e",
				str(SCRIPTS / "aegean_submitter.sh"),
				f"--inputfile={image}",
				f"--jobdir={jobdir}",
				f"--outdir={outdir}",
				"--run",
				"--save-catalog-to-json",
			]

			if not redirect:
				cmd.append("--no-logredir")

			result = subprocess.run(
				cmd,
				env=env,
				text=True,
				capture_output=True,
			)

			catalog = outdir / "catalog-input.json"
			log = outdir / "aegean_input.log"

			# - Verify execution provenance and input preservation.
			self.assertTrue(log.is_file(), result.stdout + result.stderr)
			self.assertEqual(image.read_bytes(), b"dummy FITS")

			data = json.loads(catalog.read_text()) if catalog.exists() else None

			return result, data

	def test_confirmed_empty(self):
		"""Successful empty catalogues work with either log configuration."""

		for redirect in (False, True):
			with self.subTest(redirect=redirect):
				result, catalog = self.run_job("empty", redirect=redirect)

				self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
				self.assertEqual(catalog["sources"], [])
				self.assertEqual(catalog["metadata"]["n_components"], 0)

	def test_finder_failure(self):
		"""A nonzero Aegean exit code must not produce an empty catalogue."""

		result, catalog = self.run_job("failure")

		self.assertEqual(result.returncode, 7)
		self.assertIsNone(catalog)

	def test_missing_catalogue(self):
		"""Missing, partial or unverified catalogues must produce errors."""

		for mode in ("missing", "unknown", "partial"):
			with self.subTest(mode=mode):
				result, catalog = self.run_job(mode)

				self.assertNotEqual(result.returncode, 0)
				self.assertIsNone(catalog)

	def test_preexisting_input_is_preserved(self):
		"""An input already present in the job directory must not be deleted."""

		result, catalog = self.run_job("empty", preexisting=True)

		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertEqual(catalog["sources"], [])


if __name__ == "__main__":
	unittest.main()
