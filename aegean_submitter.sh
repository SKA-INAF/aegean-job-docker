#!/bin/bash -e

# NB: -e makes script to fail if internal script fails (for example when --run is enabled)

#######################################
##         CHECK ARGS
#######################################
NARGS="$#"
echo "INFO: NARGS= $NARGS"

if [ "$NARGS" -lt 1 ]; then
	echo "ERROR: Invalid number of arguments...see script usage!"
  echo ""
	echo "**************************"
  echo "***     USAGE          ***"
	echo "**************************"
 	echo "$0 [ARGS]"
	echo ""
	echo "=========================="
	echo "==    ARGUMENT LIST     =="
	echo "=========================="
	echo "*** MANDATORY ARGS ***"
	echo "--inputfile=[FILENAME] - Input FITS file"
	echo ""

	echo "*** OPTIONAL ARGS ***"

	echo "=== AEGEAN OPTIONS ==="
	#echo "--bkggrid=[GRID_SIZE] - The [x,y] size of the grid to use [Default = ~4* beam size square]"
	#echo "--bkgbox=[BOX_SIZE] - The [x,y] size of the box over which the rms/bkg is calculated [Default = 5*grid]"
	echo "--bkggrid=[GRID_SIZE] - Background grid spacing in pixels"
	echo "--bkgbox=[BOX_SIZE] - Background box size in pixels"
	echo "--bkggridbeam=[FACTOR] - Grid spacing in beam FWHM units (0 disables override)"
	echo "--bkgboxbeam=[FACTOR] - Box size in beam FWHM units (0 disables override)"
	echo "Positive beam factors override the corresponding pixel parameters."
	echo "--seedthr=[SEED_THR] - The clipping value (in sigmas) for seeding islands [default: 5]"
	echo "--mergethr=[MERGE_THR] - The clipping value (in sigmas) for growing islands [default: 4]"
	echo "--fit-maxcomponents=[NCOMP] - If more than *maxsummits* summits are detected in an island, no fitting is done, only estimation"
	echo ""

	echo "=== RUN OPTIONS ==="
	echo "--ncores=[NCORES] - Number of cores to use [Default = all available]"
	echo "--run - Run the generated run script on the local shell. If disabled only run script will be generated for later run."	
	echo "--no-logredir - Do not redirect logs to output file in script "
	echo "--jobdir=[PATH] - Directory where to run job (default=/home/[RUNUSER]/aegean-job)"
	echo "--outdir=[OUTPUT_DIR] - Output directory where to put run output file (default=pwd)"
	echo "--waitcopy - Wait a bit after copying output files to output dir (default=no)"
	echo "--copywaittime=[COPY_WAIT_TIME] - Time to wait after copying output files (default=30)"
	echo "--save-summaryplot - Save summary plot with image+regions"
	echo "--save-catalog-to-json - Save catalogs to json format"
	echo "--save-bkgmap - Save bkg map"
	echo "--save-rmsmap - Save noise map"
	echo "--save-regions - Save DS9 regions (default=no)"
	echo ""

	echo "=========================="
  exit 1
fi


##########################
##    PARSE ARGS
##########################
JOB_DIR=""
JOB_OUTDIR=""
WAIT_COPY=false
COPY_WAIT_TIME=30

# - AEGEAN OPTIONS
NCORES="1"
INPUT_IMAGE=""
#BKG_BOX_SIZE="5"
#BKG_GRID_SIZE="4"
BKG_BOX_SIZE=""
BKG_GRID_SIZE=""
BKG_BOX_BEAM="0"
BKG_GRID_BEAM="0"
BEAM_OPTIONS_GIVEN=false

# - Resolve helper location before changing the working directory.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# - Support both the repository layout and the installed container layout.
if [ -d "$SCRIPT_DIR/helpers" ]; then
	HELPERS_DIR="$SCRIPT_DIR/helpers"
else
	HELPERS_DIR="$SCRIPT_DIR"
fi

BKG_RESOLVER="$HELPERS_DIR/resolve_bane_background.py"

FIT_MAX_COMPONENTS="5"
SEED_THR="5"
MERGE_THR="4"
SAVE_SUMMARY_PLOT=false
SAVE_BKG_MAP=false
SAVE_RMS_MAP=false
SAVE_DS9REGIONS=false
SAVE_CATALOG_TO_JSON=false
REDIRECT_LOGS=true
RUN_SCRIPT=false

echo "ARGS: $@"

for item in "$@"
do
	case $item in
		
		--inputfile=*)
    	INPUT_IMAGE=`echo $item | /bin/sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--bkgbox=*)
    	BKG_BOX_SIZE=`echo $item | sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--bkggrid=*)
    	BKG_GRID_SIZE=`echo $item | sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--bkgboxbeam=*)
			BKG_BOX_BEAM="${item#*=}"
			BEAM_OPTIONS_GIVEN=true
		;;
		--bkggridbeam=*)
			BKG_GRID_BEAM="${item#*=}"
			BEAM_OPTIONS_GIVEN=true
		;;    
		--seedthr=*)
    	SEED_THR=`echo $item | sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--mergethr=*)
    	MERGE_THR=`echo $item | sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--fit-maxcomponents=*)
    	FIT_MAX_COMPONENTS=`echo $item | sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--save-summaryplot*)
    	SAVE_SUMMARY_PLOT=true
    ;;
		--save-bkgmap*)
    	SAVE_BKG_MAP=true
    ;;
		--save-rmsmap*)
    	SAVE_RMS_MAP=true
    ;;
		--save-catalog-to-json*)
    	SAVE_CATALOG_TO_JSON=true
    ;;
		--save-regions*)
    	SAVE_DS9REGIONS=true
    ;;
		--jobdir=*)
    	JOB_DIR=`echo "$item" | /bin/sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--outdir=*)
    	JOB_OUTDIR=`echo $item | /bin/sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--waitcopy*)
    	WAIT_COPY=true
    ;;
		--copywaittime=*)
    	COPY_WAIT_TIME=`echo $item | /bin/sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--ncores=*)
      NCORES=`echo $item | sed 's/[-a-zA-Z0-9]*=//'`
    ;;
		--no-logredir*)
			REDIRECT_LOGS=false
		;;
		--run*)
    	RUN_SCRIPT=true
    ;;
	*)
    # Unknown option
    echo "ERROR: Unknown option ($item)...exit!"
    exit 1
    ;;
	esac
done

# - Check arguments parsed
if [ "$INPUT_IMAGE" = "" ]; then
 	echo "ERROR: Missing input image arg!"
	exit 1
fi

if [ "$JOB_DIR" = "" ]; then
  echo "WARN: Empty JOB_DIR given, setting it to pwd ($PWD) ..."
	JOB_DIR="$PWD"
fi

if [ "$JOB_OUTDIR" = "" ]; then
  echo "WARN: Empty JOB_OUTDIR given, setting it to pwd ($PWD) ..."
	JOB_OUTDIR="$PWD"
fi

# - Extract base filename
filename=$INPUT_IMAGE
filename_base=$(basename "$INPUT_IMAGE")
file_extension="${filename_base##*.}"
filename_base_noext="${filename_base%.*}"

# - Set RMS & background map filenames
rms_file="$filename_base_noext"'_rms.fits'
bkg_file="$filename_base_noext"'_bkg.fits'
	
# - Set catalog filename
catalog_file="catalog-$filename_base_noext"'.dat'
catalog_tab_file="catalog-$filename_base_noext"'.tab'
island_catalog_tab_file="catalog-$filename_base_noext"'_isle.tab'
component_catalog_tab_file="catalog-$filename_base_noext"'_comp.tab'

# - Set DS9 region filename
ds9_file="ds9-$filename_base_noext"'.reg'
ds9_isle_file="ds9-$filename_base_noext"'_isle.reg'
ds9_comp_file="ds9-$filename_base_noext"'_comp.reg'

# - Set logfile
logfile="output_$filename_base_noext"'.log'
aegean_logfile="aegean_$filename_base_noext"'.log'
catalog_json_file="catalog-$filename_base_noext"'.json'

# - Define summary output plot filename
summary_plot_file="plot_$filename_base_noext"'.png'

# - Set shfile
shfile="run_$filename_base_noext"'.sh'


#######################################
##   DEFINE GENERATE EXE SCRIPT FCN
#######################################
generate_exec_script(){

	local shfile=$1
	
	
	echo "INFO: Creating sh file $shfile ..."
	( 
			echo "#!/bin/bash -e"
			
      echo " "
      echo " "

      echo 'echo "*************************************************"'
      echo 'echo "****         PREPARE JOB                     ****"'
      echo 'echo "*************************************************"'

      echo " "
       
      echo "echo \"INFO: Entering job dir $JOB_DIR ...\""
      echo "cd $JOB_DIR"

			echo " "
				
			echo "REMOVE_IMAGE=false"
			if [ ! -e $JOB_DIR/$filename_base ] ; then
				echo "echo \"INFO: Copying input file to job dir $JOB_DIR ...\""
				echo "cp $filename $JOB_DIR"
				echo "REMOVE_IMAGE=true"
      	echo " "
			fi

			echo " "

			echo "touch $logfile"

			echo " "

      echo 'echo "*************************************************"'
      echo 'echo "****         RUN BANE                        ****"'
      echo 'echo "*************************************************"'
			
			EXE="BANE"

			if [ "$BEAM_OPTIONS_GIVEN" = true ]; then

				# - Resolve beam-scaled parameters at execution time,
				#   after the input FITS image has been staged.
				printf 'BKG_OPTS=$(python3 %q --image=%q --box-px=%q --grid-px=%q --box-beam=%q --grid-beam=%q --report=%q) || exit $?\n' \
					"$BKG_RESOLVER" \
					"$filename_base" \
					"$BKG_BOX_SIZE" \
					"$BKG_GRID_SIZE" \
					"$BKG_BOX_BEAM" \
					"$BKG_GRID_BEAM" \
					"background-parameters.json"

				echo 'echo "INFO: Computing background & noise maps (BANE background options=$BKG_OPTS)"'

				# - BKG_OPTS contains only validated integer BANE arguments.
				printf 'BANE --cores=%q $BKG_OPTS %q' "$NCORES" "$filename_base"

				if [ "$REDIRECT_LOGS" = true ]; then
					printf ' >> %q 2>&1\n' "$logfile"
				else
					printf '\n'
				fi

			else

				# - Preserve the legacy pixel-based execution path.
				BKG_GRID_OPTS=""
				if [ "$BKG_GRID_SIZE" != "" ]; then
					BKG_GRID_OPTS="--grid $BKG_GRID_SIZE $BKG_GRID_SIZE "
				fi

				BKG_BOX_OPTS=""
				if [ "$BKG_BOX_SIZE" != "" ]; then
					BKG_BOX_OPTS="--box $BKG_BOX_SIZE $BKG_BOX_SIZE "
				fi

				BKG_OPTS="--cores=$NCORES $BKG_GRID_OPTS $BKG_BOX_OPTS "
				ARGS="$BKG_OPTS $filename_base"
				CMD="$EXE $ARGS"

				echo "echo \"INFO: Computing background & noise maps (CMD=$CMD) ...\""

				if [ "$REDIRECT_LOGS" = true ]; then
					echo "$CMD >> $logfile 2>&1"
				else
					echo "$CMD"
				fi

			fi

			echo " "

			echo 'BANE_STATUS=$?'
			echo 'if [ "$BANE_STATUS" != "0" ]; then'
			echo '  echo "ERROR: BANE failed with code=$BANE_STATUS ..."'	
			echo '  exit $BANE_STATUS'
			echo 'fi'

      echo " "

      echo 'echo "*************************************************"'
      echo 'echo "****         RUN SOURCE FINDER               ****"'
      echo 'echo "*************************************************"'
      
			EXE="aegean"
			ARGS="--find --cores=$NCORES --noise=$rms_file --background=$bkg_file --maxsummits=$FIT_MAX_COMPONENTS --seedclip=$SEED_THR --floodclip=$MERGE_THR --island --out=$catalog_file --table=$ds9_file,$catalog_tab_file $filename_base"
			CMD="$EXE $ARGS"

			
			echo "echo \"INFO: Extracting sources  (CMD=$CMD) ...\""

			# - Capture the finder log in both execution modes.
			#   Scope pipefail to the Aegean/tee pipeline.
			echo 'JOB_STATUS=0'

			if [ $REDIRECT_LOGS = true ]; then
				echo "$CMD > \"$aegean_logfile\" 2>&1 || JOB_STATUS=\$?"
				echo "cat \"$aegean_logfile\" >> \"$logfile\""
			else
				echo "(set -o pipefail; $CMD 2>&1 | tee \"$aegean_logfile\") || JOB_STATUS=\$?"
			fi

			echo 'echo "Source finding terminated with status=$JOB_STATUS"'

			# - Retain execution evidence even if catalogue conversion fails.
			if [ "$JOB_DIR" != "$JOB_OUTDIR" ]; then
				echo "cp \"$aegean_logfile\" \"$JOB_OUTDIR/\""

				if [ $REDIRECT_LOGS = true ]; then
					echo "cp \"$logfile\" \"$JOB_OUTDIR/\""
				fi
			fi

			echo 'if [ "$JOB_STATUS" != "0" ]; then'
			echo '  echo "ERROR: Aegean failed with code=$JOB_STATUS"'
			echo '  exit "$JOB_STATUS"'
			echo 'fi'

			echo " "

			if [ $SAVE_CATALOG_TO_JSON = true ]; then
				echo 'echo "*************************************************"'
				echo 'echo "****         MAKE JSON CATALOG               ****"'
				echo 'echo "*************************************************"'

				# - Always invoke the converter. It distinguishes a confirmed
				#   empty result from missing or inconsistent output files.
				#echo "make_json_catalog.py --inputfile_island=\"$island_catalog_tab_file\" --inputfile_comp=\"$component_catalog_tab_file\" --aegean-logfile=\"$aegean_logfile\" --outfile=\"$catalog_json_file\" || exit \$?"
				printf 'python3 %q --inputfile_island=%q --inputfile_comp=%q --aegean-logfile=%q --outfile=%q || exit $?\n' \
					"$HELPERS_DIR/make_json_catalog.py" "$island_catalog_tab_file" "$component_catalog_tab_file" "$aegean_logfile" "$catalog_json_file"
				
			fi			
			
			
			echo " "
			
			if [ $SAVE_SUMMARY_PLOT = true ]; then
      	echo 'echo "*************************************************"'
      	echo 'echo "****         MAKE SUMMARY PLOT             ****"'
      	echo 'echo "*************************************************"'
      
				echo "if [ -e $JOB_DIR/$ds9_comp_file ] ; then"
				echo "  echo \"INFO: Making summary plot with input image + extracted source islands ...\""
				#echo "  draw_img.py --img=$filename_base --region=$ds9_comp_file --wcs --zmin=0 --zmax=0 --cmap=gray_r --contrast=0.3 --save --outfile=$summary_plot_file"
				printf '  python3 %q --img=%q --region=%q --wcs --zmin=0 --zmax=0 --cmap=gray_r --contrast=0.3 --save --outfile=%q\n' \
					"$HELPERS_DIR/draw_img.py" "$filename_base" "$ds9_comp_file" "$summary_plot_file"				
				
				echo "fi"	
			fi
			
			echo " "

			echo 'echo "*************************************************"'
      echo 'echo "****         CLEAR DATA                      ****"'
      echo 'echo "*************************************************"'
     
			echo 'echo "INFO: Clearing data ..."'

			echo 'if [ $REMOVE_IMAGE = true ]; then'			
			echo "  rm $JOB_DIR/$filename_base"
			echo "fi"

			echo " "

			if [ $SAVE_BKG_MAP = false ]; then
				echo "if [ -e $JOB_DIR/$bkg_file ] ; then"
				echo "  echo \"INFO: Removing bkg map file $bkg_file ...\""
		    echo "  rm $JOB_DIR/$bkg_file"
				echo "fi"
			fi

			echo " "
		
			if [ $SAVE_RMS_MAP = false ]; then
				echo "if [ -e $JOB_DIR/$rms_file ] ; then"	
				echo "  echo \"INFO: Removing rms map file $rms_file ...\""
				echo "  rm $JOB_DIR/$rms_file"
				echo "fi"
			fi

      echo " "

			
			if [ $SAVE_DS9REGIONS = false ]; then
				echo "if [ -e $JOB_DIR/$ds9_isle_file ] ; then"	
				echo "  echo \"INFO: Removing island DS9 region file $ds9_isle_file ...\""
				echo "  rm $JOB_DIR/$ds9_isle_file"
				echo "fi"

				echo " "

				echo "if [ -e $JOB_DIR/$ds9_comp_file ] ; then"	
				echo "  echo \"INFO: Removing island DS9 region file $ds9_comp_file ...\""
				echo "  rm $JOB_DIR/$ds9_comp_file"
				echo "fi"
			fi

			echo " "

      echo 'echo "*************************************************"'
      echo 'echo "****         COPY DATA TO OUTDIR             ****"'
      echo 'echo "*************************************************"'
      echo 'echo ""'
			
			if [ "$JOB_DIR" != "$JOB_OUTDIR" ]; then
				echo "echo \"INFO: Copying job outputs in $JOB_OUTDIR ...\""
				echo "ls -ltr $JOB_DIR"
				echo " "

				echo "# - Copy output plot(s)"
				echo 'png_count=`ls -1 *.png 2>/dev/null | wc -l`'
  			echo 'if [ $png_count != 0 ] ; then'
				echo "  echo \"INFO: Copying output plot file(s) to $JOB_OUTDIR ...\""
				echo "  cp *.png $JOB_OUTDIR"
				echo "fi"

				echo " "

				echo "# - Copy output jsons"
				echo 'json_count=`ls -1 *.json 2>/dev/null | wc -l`'
				echo 'if [ $json_count != 0 ] ; then'
				echo "  echo \"INFO: Copying output json file(s) to $JOB_OUTDIR ...\""
				echo "  cp *.json $JOB_OUTDIR"
				echo "fi"

				echo " "

				echo "# - Copy output tables"
				echo 'tab_count=`ls -1 *.tab 2>/dev/null | wc -l`'
				echo 'if [ $tab_count != 0 ] ; then'
				echo "  echo \"INFO: Copying output table file(s) to $JOB_OUTDIR ...\""
				echo "  cp *.tab $JOB_OUTDIR"
				echo "fi"

				echo " "

				echo "# - Copy output regions"
				echo 'reg_count=`ls -1 *.reg 2>/dev/null | wc -l`'
				echo 'if [ $reg_count != 0 ] ; then'
				echo "  echo \"INFO: Copying output region file(s) to $JOB_OUTDIR ...\""
				echo "  cp *.reg $JOB_OUTDIR"
				echo "fi"

				echo " "

				echo "# - Copy bkg & rms maps"
				echo "if [ -e $JOB_DIR/$bkg_file ] ; then"
				echo "  echo \"INFO: Copying bkg map file $bkg_file to $JOB_OUTDIR ...\""
				echo "  cp $JOB_DIR/$bkg_file $JOB_OUTDIR"
				echo "fi"

				echo " "
		
				echo "if [ -e $JOB_DIR/$rms_file ] ; then"
				echo "  echo \"INFO: Copying rms map file $rms_file to $JOB_OUTDIR ...\""
				echo "  cp $JOB_DIR/$rms_file $JOB_OUTDIR"
				echo "fi"  

				echo " "

				echo "# - Show output directory"
				echo "echo \"INFO: Show files in $JOB_OUTDIR ...\""
				echo "ls -ltr $JOB_OUTDIR"

				echo " "

				echo "# - Wait a bit after copying data"
				echo "#   NB: Needed if using rclone inside a container, otherwise nothing is copied"
				if [ $WAIT_COPY = true ]; then
           echo "sleep $COPY_WAIT_TIME"
        fi
	
			fi

      echo " "
      echo " "
      
      echo 'echo "*** END RUN ***"'

			echo 'exit $JOB_STATUS'

 	) > $shfile

	chmod +x $shfile
}
## close function generate_exec_script()

###############################
##    RUN AEGEAN
###############################
# - Check if job directory exists
if [ ! -d "$JOB_DIR" ] ; then 
  echo "INFO: Job dir $JOB_DIR not existing, creating it now ..."
	mkdir -p "$JOB_DIR" 
fi

# - Moving to job directory
echo "INFO: Moving to job directory $JOB_DIR ..."
cd $JOB_DIR

# - Generate run script
echo "INFO: Creating run script file $shfile ..."
generate_exec_script "$shfile"

# - Launch run script
if [ "$RUN_SCRIPT" = true ] ; then
	echo "INFO: Running script $shfile to local shell system ..."
	#$JOB_DIR/$shfile
	"$JOB_DIR/$shfile" || exit $?
fi


echo "*** END SUBMISSION ***"

