"""Write the data_override files of the kelp experiment, as set in config.toml.

COBALT reads these through FMS data_override (see templates/data_table.template):

  source  mask_addition_t (z, y, x)        static; COBALT reads only the top level
          ndet_addition   (time, y, x)     mol N m-2 s-1 before the data_table scale,
                                           added to the bottom layer
  sink    mask_e_juptake  (z, y, x)        static
          e_juptake_no3   (time, z, y, x)  mol N kg-1 s-1 before the data_table scale

pdet/fedet and po4/fed read these same variables with Redfield-type scale factors.
A field without a time axis is read once. One with a time axis is interpolated in
time as the model advances, so the axis must cover the whole run.

Usage: python make_masks.py [config.toml]
"""
import sys
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

FILL = 1.0e20
ATTRS = {
    "mask_addition_t": {"long_name": "kelp detritus source mask", "units": "1"},
    "ndet_addition": {"long_name": "kelp N detritus flux to the bottom layer",
                      "units": "mol N m-2 s-1 / data_table scale"},
    "mask_e_juptake": {"long_name": "kelp nutrient uptake mask", "units": "1"},
    "e_juptake_no3": {"long_name": "kelp NO3 uptake rate",
                      "units": "mol N kg-1 s-1 / data_table scale"},
}


def load_grid(cfg):
    """Model grid on (z, y, x): geolon, geolat, wet, and nominal layer centres z [m]."""
    static = xr.open_dataset(cfg["static"]).squeeze("time", drop=True)
    dz = xr.open_dataset(cfg["vgrid"])["dz"].values
    grid = static[["geolon", "geolat", "wet"]].rename(xh="x", yh="y")
    z = xr.DataArray(np.cumsum(dz) - dz / 2, dims="z",
                     attrs={"units": "m", "long_name": "nominal layer centre depth",
                            "axis": "Z", "positive": "down"})
    return grid.assign_coords(z=z)


def region_mask(grid, region):
    """1 on wet cells inside the lon/lat box, 0 elsewhere."""
    (lon0, lon1), (lat0, lat1) = region["lon"], region["lat"]
    inside = ((grid.geolon >= lon0) & (grid.geolon <= lon1)
              & (grid.geolat >= lat0) & (grid.geolat <= lat1) & (grid.wet > 0))
    if not inside.any():
        raise ValueError(f"no wet cell inside {region}")
    return inside.astype(float)


def level_mask(z, depth=None):
    """1 on layers whose nominal centre lies in [top, bottom]; all layers if depth is None."""
    if depth is None:
        return xr.ones_like(z)
    top, bottom = depth
    return ((z >= top) & (z <= bottom)).astype(float)


def time_signal(time, case):
    """0/1 switch on the file time axis: 1 inside any of the active windows."""
    times = pd.date_range(time["start"], time["end"], freq=case["freq"])
    on = np.zeros(times.size, dtype=bool)
    for start, end in case["active"]:
        if not times[0] <= pd.Timestamp(start) <= pd.Timestamp(end) <= times[-1]:
            raise ValueError(f"active window {start} .. {end} is outside the time axis "
                             f"{times[0]:%Y-%m-%d} .. {times[-1]:%Y-%m-%d}")
        on |= (times >= start) & (times <= end)
    return xr.DataArray(on.astype(float), coords={"time": times}, dims="time")


def source_dataset(grid, case, time):
    mask = region_mask(grid, case["region"])
    return xr.Dataset({
        "mask_addition_t": mask * xr.ones_like(grid.z),
        "ndet_addition": case["rate"] * mask * time_signal(time, case),
    })


def sink_dataset(grid, case, time):
    mask = region_mask(grid, case["region"]) * level_mask(grid.z, case.get("depth"))
    return xr.Dataset({
        "mask_e_juptake": mask,
        "e_juptake_no3": case["rate"] * mask * time_signal(time, case),
    })


def save(ds, grid, path, time):
    """NETCDF3_CLASSIC with an unlimited time axis, as data_override expects."""
    fields = list(ds.data_vars)
    ds = ds.transpose("time", "z", "y", "x", missing_dims="ignore")
    ds = ds.assign(lon=grid.x, lat=grid.y)
    for v in fields:
        ds[v].attrs = {**ATTRS[v], "coordinates": "lat lon"}
    encoding = {v: {"_FillValue": None} for v in [*ds.coords, "lon", "lat"]}
    encoding |= {v: {"dtype": "float32", "_FillValue": FILL} for v in fields}
    encoding["time"] = {"units": time["units"], "calendar": time["calendar"],
                        "dtype": "float64", "_FillValue": None}
    ds.to_netcdf(path, format="NETCDF3_CLASSIC", unlimited_dims=["time"], encoding=encoding)


def report(name, ds, path):
    """Print what was written, to check against config.toml."""
    mask, rate = ds.data_vars.values()
    levels = mask.z.where(mask.max(["y", "x"]) > 0, drop=True)
    active = rate.max([d for d in rate.dims if d != "time"]) > 0
    times = pd.DatetimeIndex(ds.time.values)
    print(f"{name}: {path}")
    print(f"  {int(mask.max('z').sum())} columns; {levels.size} levels, "
          f"centres {levels.values[0]:.1f} .. {levels.values[-1]:.1f} m")
    print(f"  time {times[0]:%Y-%m-%d} .. {times[-1]:%Y-%m-%d}: "
          f"{int(active.sum())} of {times.size} records active")


BUILDERS = {"source": source_dataset, "sink": sink_dataset}


def main(config="config.toml"):
    config = Path(config)
    cfg = tomllib.loads(config.read_text())
    grid = load_grid(cfg["grid"])
    outdir = config.parent / cfg["output"]["dir"]
    for name, build in BUILDERS.items():
        case = cfg[name]
        if not case["enabled"]:
            continue
        ds = build(grid, case, cfg["time"])
        path = outdir / case["file"]
        save(ds, grid, path, cfg["time"])
        report(name, ds, path)


if __name__ == "__main__":
    main(*sys.argv[1:])
