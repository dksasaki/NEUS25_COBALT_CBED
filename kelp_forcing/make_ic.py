"""Prepare the kelp pools of the initial state, as set in config.toml [ic].

With do_external_source, COBALT and CBED keep kelp detritus in pools of their own and
read them from the initial state on a cold start; the model stops if they are missing:

  ndet_kelp      COBALT, kelp detritus at the bottom. COBALT hard-codes
                 requires_src_info = .false. for it, so it can only come from
                 GENERIC_TRACER_IC_FILE (configs/MOM_override.template). That file is
                 large and shared, so it is only checked here, not rewritten.
  cbed_om1_kelp  CBED, the kelp-sourced share of OM1/OM2/OM3 in the bed. Read from
  cbed_om2_kelp  INPUT/generic_CBED.res.nc, which the job script links to
  cbed_om3_kelp  INPUT/cbed_init.nc on the first job (used only with do_cbed=.true.).

With [ic] cbed_kelp = true, creates INPUT/cbed_init_kelp.nc: the CBED state in [ic] cbed
plus the three pools as zeros laid out like cbed_om1..3 (no kelp material at the start),
as cbed_init_new.nc in 20260824_kelp_stresstest. Then links INPUT/cbed_init.nc to it.
The source file is never modified.

Usage: python make_ic.py [config.toml]
"""
import os
import sys
import tomllib
from pathlib import Path

import xarray as xr

POOLS = {"cbed_om1_kelp": "cbed_om1", "cbed_om2_kelp": "cbed_om2", "cbed_om3_kelp": "cbed_om3"}
CBED_KELP = "cbed_init_kelp.nc"


def generic_tracer_ic_file(mom_override):
    """The GENERIC_TRACER_IC_FILE set in a MOM_override file."""
    for line in open(mom_override):
        if line.lstrip().startswith("#override GENERIC_TRACER_IC_FILE"):
            return line.split("=", 1)[1].split("!")[0].strip().strip('"')
    raise ValueError(f"no '#override GENERIC_TRACER_IC_FILE' in {mom_override}")


def check_ndet_kelp(path):
    """Stop unless the COBALT initial state holds ndet_kelp."""
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: link the inputs into INPUT/ first (README, Setup)")
    if "ndet_kelp" not in xr.open_dataset(path, decode_times=False).data_vars:
        raise ValueError(f"{path.name} has no ndet_kelp: set GENERIC_TRACER_IC_FILE to a file "
                         "that has it (bgc_woa_esper_ics_1993_2023-04_update2.nc does)")


def with_kelp_pools(state):
    """The CBED state with each missing kelp pool added as zeros shaped like its OM class."""
    state = state.copy()
    for pool, like in POOLS.items():
        if pool not in state:
            state[pool] = xr.zeros_like(state[like])
            state[pool].attrs["long_name"] = f"kelp-sourced {like}"
    return state


def save(state, path):
    """Write it like the source: same dtypes and fill values, NetCDF3."""
    encoding = {name: {"dtype": state[name].dtype, "_FillValue": state[name].attrs.pop("_FillValue", None)}
                for name in state.variables}
    state.to_netcdf(path, format="NETCDF3_64BIT", encoding=encoding)


def check_linkable(path):
    """Stop if path is a real file, which link() would have to replace."""
    if path.exists() and not path.is_symlink():
        raise FileExistsError(f"{path} is a file, not a link: move it aside first")


def link(target, path):
    """Point the link at path to target (a file name in the same folder)."""
    if path.is_symlink():
        path.unlink()
    path.symlink_to(target)


def main(config="config.toml"):
    config = Path(config)
    cfg = tomllib.loads(config.read_text())
    inputs = config.parent / cfg["output"]["dir"]
    ic = cfg["ic"]

    bgc = inputs / generic_tracer_ic_file(config.parent / ic["mom_override"])
    check_ndet_kelp(bgc)
    print(f"ndet_kelp: found in {bgc}")

    if not ic["cbed_kelp"]:
        print("CBED kelp pools: skipped ([ic] cbed_kelp = false)")
        return
    check_linkable(inputs / "cbed_init.nc")
    # mask_and_scale=False keeps the fill values as they are, so the copy holds the same numbers
    with xr.open_dataset(ic["cbed"], decode_times=False, mask_and_scale=False) as source:
        state = with_kelp_pools(source.load())
    state.attrs["history"] = f"{os.path.realpath(ic['cbed'])} + kelp pools (zeros), by make_ic.py"
    save(state, inputs / CBED_KELP)
    print(f"created {inputs / CBED_KELP}: {ic['cbed']} + {', '.join(POOLS)} (zeros)")
    link(CBED_KELP, inputs / "cbed_init.nc")
    print(f"linked {inputs / 'cbed_init.nc'} -> {CBED_KELP} (the job script starts CBED from it)")


if __name__ == "__main__":
    main(*sys.argv[1:])
