#!/bin/bash
#SBATCH -J NWA25_NEUS_rep
#SBATCH --error=NWA25_NEUS.err
#SBATCH --output=NWA25_NEUS.out
#SBATCH --time=1-00:00:00
#SBATCH --partition=long
#SBATCH --mem=32G
#SBATCH --constrain=ib,cascadelake
#SBATCH --exclusive
#SBATCH --exclude=d0086,d0057,d0054

# Repeat-year version of mom.sub.clk.x (start it the same way: sbatch --ntasks=N mom.sub.clk.repeat.x)
#
# Every cycle simulates year y0 with the forcing of y0 (ERA5, runoff, OBC, sponge).
# The ocean, ice, BGC and sediment state carries on from one cycle to the next;
# only the clock goes back to y0-01-01 (current_date in input.nml, which
# force_date_from_namelist = .true. imposes on the restart).
#
# Differences from mom.sub.clk.x:
#   - jobscompleted gets an 8th column, the cycle of the next segment
#   - a segment that ends on Jan 1 of y0+1 continues at y0-01-01 of the next cycle
#   - outputs are renamed cycNN.<name>.nc in outputs_raw (same names every cycle otherwise)
#   - the year-end restart is stored as restarts.cycNN.tar.gz, the state that starts cycle NN
#   - the chain stops after ncycles cycles (no njobs)

# ─── Configuration ────────────────────────────────────────────────────────────
ncycles=10          # number of repeated years
dt=2
dt_unit="months"   # "days" or "months"
ctrldir=${PWD}
subscript="mom.sub.clk.repeat.x"
subscript_args="--ntasks=$SLURM_NTASKS"
logname="NWA25_NEUS"

# ─── Storage ──────────────────────────────────────────────────────────────────
# handled by aux/store.sh, submitted as a separate job after each segment
do_store=1          # 1 = compress outputs and copy them to storage_dir, 0 = off
storage_dir="/home/d.sasaki/schultz/d.sasaki/experiments/v1.0_simulation/202611_cbed_repeat2018"
ncompress=12        # parallel gzip processes

source $ctrldir/aux/inject.sh


y0=2018             # the repeated year
m0=1
d0=1
# ─── Functions ────────────────────────────────────────────────────────────────

setup_dirs() {
    for d in RESTART outputs_raw restarts_raw logs; do
        [ ! -d "$d" ] && mkdir "$d"
    done
}

get_job_number() {
    [ ! -f jobscompleted ] && touch jobscompleted
    local last=$(grep -v '^[[:space:]]*$' jobscompleted | tail -1 | awk '{print $1}')
    echo $(( last + 1 ))
}

get_cycle() {
    # the cycle of the segment to run: 8th column of the last line of jobscompleted
    local c=$(grep -v '^[[:space:]]*$' $ctrldir/jobscompleted | tail -1 | awk '{print $8}')
    echo ${c:-1}
}

run_model() {
    mpiexec -np $SLURM_NTASKS --bind-to none --mca pml_base_verbose 10 ./mom6
}

check_run_status() {
    local runok=$(tail -200 ${logname}.out | grep -i "Total runtime")
    local fail1=$(tail -200 ${logname}.out | grep -i "Resource temporarily unavailable")
    local fail2=$(tail -200 ${logname}.err | grep -i "An ORTE daemon has unexpectedly failed after launch and before")
    echo "$fail2" >&2
    if   [[ -n $runok  ]]; then echo "success"
    elif [[ -n $fail1  ]] || [[ -n $fail2 ]]; then echo "mpi_failure"
    else echo "blown_up"
    fi
}

archive_outputs() {
    local job=$1 cyc=$2
    for f in *.nc; do
        mv "$f" ./outputs_raw/$cyc.$f
    done
    tar -cvf restarts.$job RESTART/* && mv restarts.$job ./restarts_raw
    mv RESTART/* RESTART_INPUT/.
    tar -cvf logs.tar.$job \
        MOM_parameter_doc.* SIS_parameter_doc.* \
        ${logname}.err ${logname}.out \
        ocean.stats* logfile.000000.out available_diags.000000 \
        seaice.stats SIS.available_diags SIS_fast.available_diags ocean_stats*
    mv logs.tar.$job ./logs/.
}

submit_store() {
    # hand the compression and the transfer to its own short job, so that
    # neither eats into this allocation's wall time.
    # label replaces the year: the restart is stored as restarts.<label>.tar.gz
    local job=$1 label=$2 yearend=$3
    cd $ctrldir && sbatch \
        --export=ALL,ctrldir="$ctrldir",storage_dir="$storage_dir",ncompress="$ncompress" \
        ./aux/store.sh $job $label $yearend
}

resubmit() {
    cd $ctrldir && sbatch $subscript_args ./$subscript
}

# ─── Main ─────────────────────────────────────────────────────────────────────

source intel_long.env
sleep 10

setup_dirs

thisjob=$(get_job_number)
echo "Starting job #$thisjob"

cd INPUT
ln -sf ../RESTART_INPUT/generic_CBED.res.nc
cd ..

if [[ $thisjob == 1 ]]; then
    cd INPUT
    ln -sf cbed_init.nc generic_CBED.res.nc
    cd ..
    sy=$y0
    sm=$m0
    sd=$d0
    echo "$sy $sm $sd" > $ctrldir/run_start_date
fi

thiscycle=$(get_cycle)
cyc=$(printf "cyc%02d" $thiscycle)

read thisyear thismonth thisday <<< $(get_sim_date)
compute_segment $thisyear $thismonth $thisday
echo "Cycle $thiscycle/$ncycles | Sim date: $thisyear-$thismonth-$thisday | Segment: $seg_units $dt_unit"

prepare_nml
set_run_mode $thisjob
update_current_date $thisyear $thismonth $thisday
inject_run_length $run_length
prepare_input_files $y0

run_model

status=$(check_run_status)

case $status in
    success)
        archive_outputs $thisjob $cyc

        read nextyear nextmonth nextday <<< $(advance_sim_date $thisyear $thismonth $thisday)

        # end of the repeated year: back to y0, next cycle
        nextcycle=$thiscycle
        yearend=0
        if (( nextyear > y0 )); then
            nextyear=$y0
            nextcycle=$(( thiscycle + 1 ))
            yearend=1
        fi
        echo "$thisjob $thisyear $thismonth $thisday $nextyear $nextmonth $nextday $nextcycle" >> $ctrldir/jobscompleted

        if (( nextcycle <= ncycles )); then
            resubmit
        else
            echo "This is the last job ($ncycles cycles done)."
        fi

        if (( do_store == 1 )); then
            # yearend=1: RESTART holds the state that starts cycle $nextcycle
            submit_store $thisjob $(printf "cyc%02d" $nextcycle) $yearend
        fi
        ;;
    mpi_failure)
        echo "MPI start failed, resubmitting..."
        resubmit
        ;;
    blown_up)
        echo "Run blew up."
        exit 1
        ;;
esac
