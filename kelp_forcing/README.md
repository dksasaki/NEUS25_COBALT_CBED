# kelp_forcing

Two scripts for the sink/source build of COBALT. Everything you set is in `config.toml`.

- `make_masks.py` writes the `data_override` files of the kelp forcing.
- `make_ic.py` prepares the kelp pools of the initial state (needed with `do_external_source`).

```bash
cd kelp_forcing
python make_masks.py   # [config.toml]
python make_ic.py      # [config.toml]
```

Requirements: Python ≥ 3.11 (for `tomllib`), with `numpy`, `pandas`, `xarray` and `netCDF4`.

Both write into `../INPUT/` (the `*.nc` files are gitignored). `make_masks.py` prints, for each case, the number of columns and levels and the number of active time records, so you can check them against the config.

## Cases

| case | COBALT_input switch | file | fields | used by COBALT as |
|---|---|---|---|---|
| source | `do_external_source` | `mask_addition.nc` | `mask_addition_t (z,y,x)`, `ndet_addition (time,y,x)` | N detritus flux into the **bottom layer**. Only `k=1` of the mask is read |
| sink | `do_external_sink` | `mask_e_juptake.nc` | `mask_e_juptake (z,y,x)`, `e_juptake_no3 (time,z,y,x)` | NO3 uptake in each masked layer, capped by the NO3 available |

- `templates/data_table.template` scales the rates: `ndet_addition` × 1e-2 gives mol N m-2 s-1, and `e_juptake_no3` × 1e-6 gives mol N kg-1 s-1. It also reads pdet/fedet from `ndet_addition` and po4/fed from `e_juptake_no3`, with their own factors. So `rate` in the config is the value *before* that scale.
- Keep `enabled` in the config and the `COBALT_input` switch consistent. The script does not edit configs.

## Initial state (make_ic.py)

With `do_external_source`, COBALT and CBED keep kelp detritus in pools of their own and read them from the initial state on a cold start. The model stops if they are missing.

| pool | read from | what make_ic.py does |
|---|---|---|
| `ndet_kelp` (COBALT) | `GENERIC_TRACER_IC_FILE` in `configs/MOM_override.template`. COBALT hard-codes `requires_src_info = .false.` for this tracer, so no `field_table` entry can replace it | checks that the file holds `ndet_kelp` (`..._update2.nc` does) and stops if not; the file is large and shared, so it is not rewritten |
| `cbed_om1/2/3_kelp` (CBED) | `INPUT/generic_CBED.res.nc`, which the job script links to `INPUT/cbed_init.nc` on the first job | optional (`[ic] cbed_kelp`): creates `INPUT/cbed_init_kelp.nc` = `[ic] cbed` + the three pools as zeros (as `cbed_init_new.nc` in `20260824_kelp_stresstest`), then points the `INPUT/cbed_init.nc` link at it. The source is not modified, and a real `cbed_init.nc` file stops the script instead of being replaced |

The CBED pools matter only with `do_cbed=.true.`; with CBED off the file is not read. Run `make_ic.py` after linking the inputs into `INPUT/` (README, Setup).

## Choices in config.toml

- **region**: a lon/lat box matched against `geolon`/`geolat`, wet cells only. The script stops if no wet cell falls inside.
- **depth** (sink only): a `[top, bottom]` range in metres. Every layer whose *nominal* centre (from `vgrid_75_2m.nc`) falls inside is switched on. The grid is z*, so on the shelf the real layers are thinner than nominal. Leave `depth` out to use every layer.
- **time / freq / active**: the time axis must cover the whole run, or data_override stops. data_override interpolates linearly between records, so with monthly records a switch ramps over the neighbouring months.
- **file size**: the sink rate is 3D, about 50 MB per record. That is about 0.7 GB with monthly records and about 18 GB with daily ones, so keep its `freq` coarse. The format is NETCDF3_CLASSIC, which limits files to about 2 GB.
