
## Experiment 202611_kelp

### Objective
Run MOM6-COBALT-NEUS25 with external kelp sources and sinks imposed through FMS `data_override`:
- **source**: N, P and Fe detritus added to the bottom layer inside a region (`do_external_source`);
- **sink**: NO3, PO4 and Fe uptake in chosen layers inside a region (`do_external_sink`).

CBED is off (`do_cbed=.false.` in `input.nml`).

### Provenance
- Compiled code: `/home/d.sasaki/schultz/d.sasaki/compilation/explorer/202607_CBED1.0_betav4_sinksource`
  - CEFI-regional-MOM6 commit `1542729`
  - `src/ocean_BGC` at `20ca6f3` (branch `dev_age2`)
- Executable: `builds/build/explorer-intel/ocean_ice/repro/MOM6SIS2`, linked as `mom6` (not tracked)
- Working directory: https://github.com/dksasaki/NEUS25_COBALT_CBED, from the `exp/202611_cbed` template

### Setup
```bash
cd /home/d.sasaki/scratch/mom_experiments2/202611_cbed/202611_kelp
ln -s /home/d.sasaki/schultz/d.sasaki/experiments/inputs_ref/20260622_consolidating_inputs/* INPUT
ln -s /home/d.sasaki/schultz/d.sasaki/compilation/explorer/202607_CBED1.0_betav4_sinksource/builds/build/explorer-intel/ocean_ice/repro/MOM6SIS2 mom6
```

### Kelp forcing
The scripts in `kelp_forcing/` need Python ≥ 3.11 (for `tomllib`) with `numpy`, `pandas`, `xarray` and `netCDF4`.

1. Set the region, rates and active windows in `kelp_forcing/config.toml`.
2. Write `INPUT/mask_addition.nc` and/or `INPUT/mask_e_juptake.nc`; see [kelp_forcing/README.md](kelp_forcing/README.md):
   ```bash
   cd kelp_forcing && python make_masks.py
   ```
3. With the source on, prepare the kelp pools of the initial state: `make_ic.py` checks that `GENERIC_TRACER_IC_FILE` holds `ndet_kelp` and, if `[ic] cbed_kelp = true`, creates `INPUT/cbed_init_kelp.nc` (the CBED state + zero kelp pools) and links `INPUT/cbed_init.nc` to it:
   ```bash
   cd kelp_forcing && python make_ic.py
   ```
4. Match `do_external_source` / `do_external_sink` in `configs/COBALT_input` to the cases enabled in the config. Currently: source on, sink off.

The field names and scale factors are in `templates/data_table.template`. The time axis of the forcing files must cover the whole run.
