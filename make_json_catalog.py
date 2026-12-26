#!/usr/bin/env python3

##################################################
###          MODULE IMPORT
##################################################
## STANDARD MODULES
import os
import sys
import subprocess
import string
import time
import signal
from threading import Thread
import datetime
import numpy as np
import random
import math
import json
import re

## COMMAND-LINE ARG MODULES
import getopt
import argparse
import collections

## ASTRO
from astropy.table import Table
from astropy.coordinates import SkyCoord
from astropy import units as u

## LOGGER
import logging
import logging.config
logger = logging.getLogger(__name__)
logging.basicConfig(format="%(asctime)-15s %(levelname)s - %(message)s",datefmt='%Y-%m-%d %H:%M:%S')
logger= logging.getLogger(__name__)
logger.setLevel(logging.INFO)

###########################
##     ARGS
###########################
def get_args():
	"""This function parses and return arguments passed in"""
	parser = argparse.ArgumentParser(description="Parse args.")

	parser.add_argument('-inputfile_island','--inputfile_island', dest='inputfile_island', required=True, type=str, default='', help='Input ascii island catalog (.tab)') 
	parser.add_argument('-inputfile_comp','--inputfile_comp', dest='inputfile_comp', required=True, type=str, default='', help='Input ascii component catalog (.tab)') 
	parser.add_argument('-outfile','--outfile', dest='outfile', required=False, type=str, default='', help='Output json filename with island+components catalog') 

	parser.add_argument(
		'--aegean-logfile',
		type=str,
		default='',
		help='Aegean execution log used to verify a successful empty source catalogue',
	)
	
	args = parser.parse_args()	

	return args

#################
##   HELPERS   ##
#################
def has_confirmed_empty_result(logfile):
	"""Verify the explicit zero-source completion message from Aegean."""

	if not logfile or not os.path.isfile(logfile):
		return False

	with open(logfile, encoding="utf-8", errors="replace") as handle:
		log = handle.read()

	# - Require one unambiguous final source-count report.
	counts = re.findall(
		r"\baegean\s*-\s*main:[ \t]*found[ \t]+(\d+)[ \t]+sources[ \t]+total[ \t]*$",
		log,
		flags=re.IGNORECASE | re.MULTILINE,
	)

	return counts == ["0"]
	
def get_iau_name(x_wcs, y_wcs, cs):
	"""Convert numerical sky coordinates in degrees to an IAU identifier."""

	if cs=="fk5":
		coord= SkyCoord(
			ra=float(x_wcs)*u.deg,
			dec=float(y_wcs)*u.deg,
			frame=cs
		)
		ra= coord.ra.to_string(
			unit=u.hour,
			sep="",
			pad=True,
			precision=2
		)
		dec= coord.dec.to_string(
			unit=u.deg,
			sep="",
			pad=True,
			alwayssign=True,
			precision=1
		)
		iau_name= f"J{ra}{dec}"

	elif cs=="galactic":
		coord= SkyCoord(
			l=float(x_wcs)*u.deg,
			b=float(y_wcs)*u.deg,
			frame=cs
		)
		l= coord.l.to_string(
			unit=u.deg,
			sep="",
			pad=True,
			precision=2
		)
		b= coord.b.to_string(
			unit=u.deg,
			sep="",
			pad=True,
			alwayssign=True,
			precision=1
		)
		iau_name= f"G{l}{b}"

	else:
		err= f"Unsupported cs={cs}!"
		logger.error(err)
		raise RuntimeError(err)

	return iau_name
	
def get_iau_name_old(x_wcs_str, y_wcs_str, cs):
	""" Convert ra/dec string to IAU identifier"""
	
	# BUGGED IN GALACTIC PLANE CONV & ISLAND/COMPONENT CONSISTENCY
	iau_name= ""
	if cs=="fk5":
		coord = SkyCoord(ra=x_wcs_str, dec=y_wcs_str, unit=(u.hourangle, u.deg), frame=cs)
		ra = coord.ra.to_string(unit=u.hour, sep='', pad=True, precision=2)
		dec = coord.dec.to_string(sep='', pad=True, alwayssign=True, precision=1)
		iau_name= f"J{ra}{dec}"
		
	elif cs=="galactic":
		coord = SkyCoord(l=x_wcs_str, b=y_wcs_str, unit=(u.hourangle, u.deg), frame=cs)
		l= coord.l.to_string(unit=u.hour, sep='', pad=True, precision=2)
		b = coord.b.to_string(sep='', pad=True, alwayssign=True, precision=1)
		iau_name= f"G{l}{b}"
				
	else:
		err= f"Unsupported cs={cs}!"
		logger.error(err)
		raise RuntimeError(err)
	
	return iau_name
    

def make_island_json_catalog(t_island, t_comp):
	""" Convert input Aegean island ascii catalog to json format (similar to Caesar format) """

	# - Init out dict
	d= {
		"metadata": {},
		"sources": []
	}
	
	# - Create island/comp maps
	logger.info("Creating island map ...")
	island_dict= {}
	for item in t_island:
		island_index= item["island"]
		island_dict[island_index]= {
			"island": item,
			"components": []
		}

	logger.info("Adding components to island map ...")
	for item in t_comp:
		island_index= item["island"]
		island_dict[island_index]["components"].append(item)


	# - Fill output dict
	logger.info("Filling output dict ...")
	for key, value in island_dict.items():
		island_index= key
		item= value["island"]
		comp_list= value["components"]
		
		uuid= item["uuid"]
		sname= "S" + str(island_index)
		colnames= item.colnames
		
		# - Check coord system
		cs= None
		if 'ra' in colnames and 'dec' in colnames:
			cs= 'fk5'
			x_wcs= item["ra"]
			y_wcs= item["dec"]
			x_wcs_str= item["ra_str"]
			y_wcs_str= item["dec_str"]
		
		elif 'lon' in colnames and 'lat' in colnames:
			cs= 'galactic'
			x_wcs= item["lon"]
			y_wcs= item["lat"]
			x_wcs_str= item["lon_str"]
			y_wcs_str= item["lat_str"]
		
		else:
			err= "Cannot determine the coordinate system of source coordinates (not fk5, not gal)!"
			print(item)
			logger.error(err)
			raise RuntimeError(err)
		
		#ra_str= item["ra_str"]
		#dec_str= item["dec_str"] 
		
		#logger.debug(f"get_iau_name for island {island_index} (ra_str={ra_str}, dec_str={dec_str}) ...")
		#iau_name= get_iau_name(x_wcs_str, y_wcs_str, cs)
		iau_name= get_iau_name(x_wcs, y_wcs, cs)
		
		# - Fill source dict
		sdict= {}
		sdict["name"]= sname
		#sdict["x0"]= -999 # NOT AVAILABLE
		#sdict["y0"]= -999 # NOT AVAILABLE
		sdict["x_wcs"]= float(x_wcs)
		sdict["y_wcs"]= float(y_wcs)
		sdict["x_wcs_str"]= str(x_wcs_str)
		sdict["y_wcs_str"]= str(y_wcs_str)
		sdict["cs"]= str(cs)
		#sdict["class_label"]= "UNKNOWN"       # NOT AVAILABLE
		#sdict["class_score"]= -1              # NOT AVAILABLE      
		#sdict["morph_label"]= "UNKNOWN"       # NOT AVAILABLE
		#sdict["sourceness_label"]= "UNKNOWN"  # NOT AVAILABLE
		#sdict["sourceness_score"]= -1         # NOT AVAILABLE
		sdict["nest_level"]= 0               
		#sdict["tags"]= []                     # NOT AVAILABLE  
		sdict["nislands"]= 1
		sdict["islands"]= []
	
		# - Fill island dict
		idict= {}
		idict["name"]= str(sname)
		idict["iau_name"]= str(iau_name)
		idict["uuid"]= str(item["uuid"])
		idict["npix"]= int(item["pixels"])
		#idict["x"]= -999 # NOT AVAILABLE
		#idict["y"]= -999 # NOT AVAILABLE
		idict["x_wcs"]= float(x_wcs)
		idict["y_wcs"]= float(y_wcs)
		idict["cs"]= str(cs)
		idict["x_width"]= float(item["x_width"])
		idict["y_width"]= float(item["y_width"])
		idict["max_angular_size"]= float(item["max_angular_size"])
		idict["pa"]= float(item["pa"])
		idict["beam_area"]= float(item["beam_area"])
		#idict["xmin"]= -999 # NOT AVAILABLE
		#idict["xmax"]= -999 # NOT AVAILABLE
		#idict["ymin"]= -999 # NOT AVAILABLE
		#idict["ymax"]= -999 # NOT AVAILABLE
		#idict["ra_min"]= -999 # NOT AVAILABLE
		#idict["ra_max"]= -999# NOT AVAILABLE
		#idict["dec_min"]= -999 # NOT AVAILABLE
		#idict["dec_max"]= -999 # NOT AVAILABLE	
		#idict["vertices"]= -999 # NOT AVAILABLE
		#idict["pixels"]= [] # NOT AVAILABLE
		idict["Smax"]= float(item["peak_flux"])
		idict["Stot"]= float(item["int_flux"])
		idict["eta"]= float(item["eta"])
		idict["bkg"]= float(item["background"])
		idict["rms"]= float(item["local_rms"])
		idict["fit_flags"]= str(item["flags"])
		#idict["morph_label"]= "UNKNOWN"      # NOT AVAILABLE	
		#idict["sourceness_label"]= "UNKNOWN" # NOT AVAILABLE	
		#idict["sourceness_score"]= -1        # NOT AVAILABLE	
		#idict["border"]= -1                  # NOT AVAILABLE	
		#idict["class_label"]= "UNKNOWN"      # NOT AVAILABLE	 
		#idict["class_score"]= -1             # NOT AVAILABLE	
		#idict["tags"]= []                    # NOT AVAILABLE	
		#idict["resolved"]= -1                # NOT AVAILABLE	
		#idict["beam_area_ratio_par"]= -1     # NOT AVAILABLE	
		#idict["circ_ratio_par"]= -1          # NOT AVAILABLE	
		#idict["elongation_par"]= -1          # NOT AVAILABLE	
		#idict["min_bbox_par"]= -1            # NOT AVAILABLE	
		#idict["min_size"]= -1                # NOT AVAILABLE	
		#idict["max_size"]= -1                # NOT AVAILABLE	
		#idict["crossmatch_info"]= []         # NOT AVAILABLE	
		#idict["spectral_info"]= []           # NOT AVAILABLE	
		idict["fit_info"]= {
			"ncomponents": int(item["components"]),
			"model": "gaus",
			"ndata": int(item["pixels"]),
			#"npars": -999, # NOT AVAILABLE
			#"npars_free": -999, # NOT AVAILABLE
			#"chi2": -999, # NOT AVAILABLE
			#"ndf": -999, # NOT AVAILABLE
			#"cov_matrix": [], # NOT AVAILABLE
			#"fit_quality": -999, # NOT AVAILABLE
			#"flux": -999, , # NOT AVAILABLE
			#"flux_err": -999, , # NOT AVAILABLE
			"components": []
		}
			
		# - Fill component dict
		for item_comp in comp_list:
			colnames_comp= item_comp.colnames
			
			# - Check coord system
			cs_comp= None
			if 'ra' in colnames_comp and 'dec' in colnames_comp:
				cs_comp= 'fk5'
				x_wcs_comp= item_comp["ra"]
				y_wcs_comp= item_comp["dec"]
				x_wcs_err_comp= item_comp["err_ra"]
				y_wcs_err_comp= item_comp["err_dec"]
		
			elif 'lon' in colnames_comp and 'lat' in colnames_comp:
				cs_comp= 'galactic'
				x_wcs_comp= item_comp["lon"]
				y_wcs_comp= item_comp["lat"]
				x_wcs_err_comp= item_comp["err_lon"]
				y_wcs_err_comp= item_comp["err_lat"]
		
			else:
				err= "Cannot determine the coordinate system of source component coordinates (not fk5, not gal)!"
				logger.error(err)
				raise RuntimeError(err)
		
			iau_name= get_iau_name(x_wcs_comp, y_wcs_comp, cs_comp)

			d_comp= {}
			d_comp["iau_name"]= str(iau_name)
			d_comp["uuid"]= str(item_comp["uuid"])
			#d_comp["x"]= -999 # NOT AVAILABLE
			#d_comp["y"]= -999 # NOT AVAILABLE
			#d_comp["x_err"]= -999 # NOT AVAILABLE
			#d_comp["y_err"]= -999 # NOT AVAILABLE
			d_comp["x_wcs"]= float(x_wcs_comp)
			d_comp["y_wcs"]= float(y_wcs_comp)
			d_comp["cs"]= str(cs_comp)
			d_comp["x_wcs_err"]= float(x_wcs_err_comp)
			d_comp["y_wcs_err"]= float(y_wcs_err_comp)
			d_comp["Speak"]= float(item_comp["peak_flux"])
			d_comp["Speak_err"]= float(item_comp["err_peak_flux"])
			d_comp["S"]= float(item_comp["int_flux"])
			d_comp["S_err"]= float(item_comp["err_int_flux"])
			#d_comp["sx"]= -999 # NOT AVAILABLE 
			#d_comp["sx_err"]= -999 # NOT AVAILABLE 
			#d_comp["sy"]= -999 # NOT AVAILABLE 
			#d_comp["sy_err"]= -999 # NOT AVAILABLE 
			#d_comp["theta"]= -999 # NOT AVAILABLE 
			#d_comp["theta_err"]= -999 # NOT AVAILABLE 
			d_comp["bkg"]= float(item_comp["background"])
			d_comp["rms"]= float(item_comp["local_rms"])
			d_comp["bmaj"]= float(2.0*item_comp["a"])  # a is the semi-major axis
			d_comp["bmaj_err"]= float(2.0*item_comp["err_a"])  # a is the semi-major axis
			d_comp["bmin"]= float(2.0*item_comp["b"])  # b is the semi-minor axis
			d_comp["bmin_err"]= float(2.0*item_comp["err_b"])  # b is the semi-minor axis
			d_comp["pa"]= float(item_comp["pa"])
			d_comp["pa_err"]= float(item_comp["err_pa"])
			#d_comp["bmaj_deconv"]= -999  # NOT AVAILABLE 
			#d_comp["bmin_deconv"]= -999  # NOT AVAILABLE 
			#d_comp["pa_deconv"]= -999  # NOT AVAILABLE 
			#d_comp["morph_label"]= "UNKNOWN"      # NOT AVAILABLE	
			#d_comp["sourceness_label"]= "UNKNOWN" # NOT AVAILABLE	
			#d_comp["sourceness_score"]= -1        # NOT AVAILABLE	
			#d_comp["resolved"]= -1                  # NOT AVAILABLE	
			#d_comp["eccentricity_ratio"]= -1     # NOT AVAILABLE	
			#d_comp["area_ratio"]= -1          # NOT AVAILABLE	
			#d_comp["rot_angle_vs_beam"]= -1          # NOT AVAILABLE	
			d_comp["fit_flags"]= str(item_comp["flags"])
			d_comp["residual_mean"]= float(item_comp["residual_mean"])
			d_comp["residual_std"]= float(item_comp["residual_std"])
			d_comp["psf_a"]= float(item_comp["psf_a"])
			d_comp["psf_b"]= float(item_comp["psf_b"])
			d_comp["psf_pa"]= float(item_comp["psf_pa"])
			
			# - Append component to island fit info components
			idict["fit_info"]["components"].append(d_comp)
		
		# - Append island dict to source
		sdict["islands"].append(idict)
			
		# - Append source dict to main dict
		d["sources"].append(sdict)	
			
	return d			
			

##############
##   MAIN   ##
##############
def main():
	"""Main function"""
	
	#===========================
	#==   PARSE ARGS
	#===========================
	logger.info("Parse script args ...")
	try:
		args= get_args()
	except Exception as ex:
		logger.error("Failed to get and parse options (err=%s)",str(ex))
		return 1

	# - Input catalog ascii files
	inputfile_island= args.inputfile_island
	inputfile_comp= args.inputfile_comp
	
	# - Check input filenames
	if inputfile_island=="" or inputfile_comp=="":
		err= "One/both input catalog filenames are empty!"
		logger.error(err)
		raise RuntimeError(err)
	
	# - Set output filename.
	inputfile_basenoext_island = os.path.splitext(os.path.basename(inputfile_island))[0]

	if inputfile_basenoext_island.endswith("_isle"):
		inputfile_basenoext_island = inputfile_basenoext_island[:-len("_isle")]

	outfile = args.outfile or inputfile_basenoext_island + ".json"

	#===========================
	#==   MAKE JSON CATALOG
	#===========================

	# - Missing tables are valid only when Aegean explicitly reports zero sources.
	island_exists = os.path.lexists(inputfile_island)
	comp_exists = os.path.lexists(inputfile_comp)
	empty_confirmed = has_confirmed_empty_result(args.aegean_logfile)

	if island_exists and comp_exists:
		# - Normal conversion of the island and component catalogues.
		logger.info(f"Reading input island catalog file {inputfile_island} ...")
		t_island = Table.read(inputfile_island, format="ascii")

		logger.info(f"Reading input component catalog file {inputfile_comp} ...")
		t_comp = Table.read(inputfile_comp, format="ascii")

		# - Make json catalog
		logger.info(f"Creating json catalog from input island ({inputfile_island}) and component ({inputfile_comp}) catalog files ...")
		d = make_island_json_catalog(t_island, t_comp)

		# - Reject inconsistent outputs rather than returning stale data.
		if empty_confirmed and d["sources"]:
			raise RuntimeError(
				"Aegean reported zero sources but the output catalog is non-empty."
			)

	elif not island_exists and not comp_exists and empty_confirmed:
		# - Successful scientific execution with no extracted sources.
		logger.info("Aegean reported zero sources; writing a valid empty catalog.")

		# - Make empty json catalog
		d = {
			"metadata": {
				"app": "aegean",
				"empty_catalog": True,
				"n_sources": 0,
				"n_components": 0,
				"execution_log": os.path.basename(args.aegean_logfile),
			},
			"sources": [],
		}

	else:
		# - Missing or incomplete scientific output is not an empty catalogue.
		raise RuntimeError(
			f"Missing Aegean catalog tables: island={island_exists}, "
			f"component={comp_exists}, confirmed_empty={empty_confirmed}. "
			"Cannot generate a reliable JSON catalog."
		)

	#===========================
	#==   SAVE JSON CATALOGS
	#===========================
	logger.info(f"Saving json catalog to file {outfile} ...")
	with open(outfile, 'w') as fp:
		json.dump(d, fp, indent=2)

	
###################
##   MAIN EXEC   ##
###################
if __name__ == "__main__":
	sys.exit(main())
