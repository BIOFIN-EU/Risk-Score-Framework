#!/usr/bin/env python
"""Reduce clutter in a country's species data before it is sent to the server.

Removes the EC-Earth3-Veg directories from every species directory, and deletes
all files in each species' Input_data directory except those in KEEP_FILES.
This way only the most necessary data from the trained models and their input
is kept.

Usage:
    python cleanup_species_dirs.py <country_code>    e.g. SE
"""

import shutil
import sys
from pathlib import Path

from risk_framework.conf import BASE_DATA_DIR, COUNTRIES_DATA_DIR_NAME

KEEP_FILES = {
    "ActualPredictorsSubset_1km_Interpolated.tif",
    "bioc_EC-Earth3-Veg_ssp245_2021-2040_Interpolated.tif",
    "bioc_EC-Earth3-Veg_ssp245_2041-2060_Interpolated.tif",
    "bioc_EC-Earth3-Veg_ssp585_2021-2040_Interpolated.tif",
    "bioc_EC-Earth3-Veg_ssp585_2041-2060_Interpolated.tif",
    "FuturePredictorsSubset_1km_Interpolated_ssp245_2021-2040.tif",
    "FuturePredictorsSubset_1km_Interpolated_ssp245_2041-2060.tif",
    "FuturePredictorsSubset_1km_Interpolated_ssp585_2021-2040.tif",
    "FuturePredictorsSubset_1km_Interpolated_ssp585_2041-2060.tif",
    "worldclim_bio_current_Interpolated.tif",
}


def cleanup_country(country_code):
    species_dir = Path(BASE_DATA_DIR, COUNTRIES_DATA_DIR_NAME) / f"country_{country_code}" / "species"

    # rm -r */EC-Earth3-Veg
    for ec_dir in species_dir.glob("*/EC-Earth3-Veg"):
        print(f'removing EC dir: {ec_dir}')
        shutil.rmtree(ec_dir)

    # keep only KEEP_FILES in each Input_data dir
    for input_dir in species_dir.glob("*/Input_data"):
        for f in input_dir.iterdir():
            if f.is_file() and f.name not in KEEP_FILES:
                print(f'removing unecessary input data: {f}')
                f.unlink()


if __name__ == "__main__":
    cleanup_country(sys.argv[1])
