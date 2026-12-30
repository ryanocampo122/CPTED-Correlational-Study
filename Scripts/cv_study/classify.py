#!/usr/bin/env python3
"""
classify.py
===========
CPTED Vision | Everything the model found in every side view

models.py saves two tables per side view: the share of the picture that each class covers (segmentation_shares.csv,
63 classes) and the number of objects in 15 street-furniture classes (object_counts.csv). This script joins them into
one list per view that names everything the model found there, from the building down to a fire hydrant, not only the
15 classes that are counted. It needs no model and no network, and takes about a second.

A class is present in a view if it covers any of the picture or if at least one object of it was counted. (A tiny
object can be counted while its share still rounds to 0.0000.)

Reads  segmentation_shares.csv and object_counts.csv
Writes classification.csv           one row per side view and class present: group, share of the view, objects counted
       classification_summary.csv   one row per class (all 63): how many views it is in, its shares, objects counted

"objects" is empty for the classes models.py does not count (for example a traffic sign): they are known to be there,
and how much of the picture they cover is known, but not how many of them there are.

Only street lights and seating have passed the label check so far (Docs/validation_plan.md). Everything else in these
tables is what the model says, not a checked measurement.

USAGE (repository root)
  .venv/bin/python Scripts/cv_study/classify.py                       # reads and writes Data/cv_study_2026-11/
  .venv/bin/python Scripts/cv_study/classify.py --out <other folder>  # writes somewhere else
"""
# Command-line options, file paths and tables
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Default input and output folder
REPO = Path(__file__).resolve().parents[2]
STUDY = REPO / "Data" / "cv_study_2026-11"

# The 63 street-scene classes of Mapillary Vistas in the model's own order, each with the group it belongs to.
# The two classes of the camera's own car (Car Mount, Ego Vehicle) are left out, as they are from the shares
CLASSES = [
    ("Bird", "people and animals"), ("Ground Animal", "people and animals"),
    ("Curb", "ground"), ("Fence", "built"), ("Guard Rail", "built"), ("Barrier", "built"), ("Wall", "built"),
    ("Bike Lane", "ground"), ("Crosswalk - Plain", "ground"), ("Curb Cut", "ground"), ("Parking", "ground"),
    ("Pedestrian Area", "ground"), ("Rail Track", "ground"), ("Road", "ground"), ("Service Lane", "ground"),
    ("Sidewalk", "ground"), ("Bridge", "built"), ("Building", "built"), ("Tunnel", "built"),
    ("Person", "people and animals"), ("Bicyclist", "people and animals"), ("Motorcyclist", "people and animals"),
    ("Other Rider", "people and animals"), ("Lane Marking - Crosswalk", "ground"),
    ("Lane Marking - General", "ground"), ("Mountain", "nature"), ("Sand", "nature"), ("Sky", "nature"),
    ("Snow", "nature"), ("Terrain", "nature"), ("Vegetation", "nature"), ("Water", "nature"),
    ("Banner", "street furniture"), ("Bench", "street furniture"), ("Bike Rack", "street furniture"),
    ("Billboard", "street furniture"), ("Catch Basin", "ground"), ("CCTV Camera", "street furniture"),
    ("Fire Hydrant", "street furniture"), ("Junction Box", "street furniture"), ("Mailbox", "street furniture"),
    ("Manhole", "ground"), ("Phone Booth", "street furniture"), ("Pothole", "ground"),
    ("Street Light", "street furniture"), ("Pole", "street furniture"), ("Traffic Sign Frame", "street furniture"),
    ("Utility Pole", "street furniture"), ("Traffic Light", "street furniture"),
    ("Traffic Sign (Back)", "street furniture"), ("Traffic Sign (Front)", "street furniture"),
    ("Trash Can", "street furniture"), ("Bicycle", "vehicles"), ("Boat", "vehicles"), ("Bus", "vehicles"),
    ("Car", "vehicles"), ("Caravan", "vehicles"), ("Motorcycle", "vehicles"), ("On Rails", "vehicles"),
    ("Other Vehicle", "vehicles"), ("Trailer", "vehicles"), ("Truck", "vehicles"), ("Wheeled Slow", "vehicles")]

# The columns that say which side view a row is about
KEYS = ["point_id", "segment_id", "image_id", "side", "capture_year"]

# Plain words for the class names that would confuse a reader. Vistas calls any shop or advertising sign a billboard
PLAIN_WORDS = {"Vegetation": "trees and plants", "Terrain": "grass and soil", "Billboard": "sign",
               "Traffic Sign (Front)": "traffic sign", "Traffic Sign (Back)": "back of a traffic sign",
               "Traffic Sign Frame": "traffic sign frame", "Lane Marking - General": "painted line",
               "Lane Marking - Crosswalk": "crosswalk lines", "Crosswalk - Plain": "crosswalk",
               "Curb Cut": "curb ramp", "CCTV Camera": "CCTV camera", "Catch Basin": "storm drain",
               "Junction Box": "utility box", "On Rails": "train or tram", "Wheeled Slow": "cart or stroller"}


def slug(label: str) -> str:
    """Column-name form of a class name, the same as in models.py: "Street Light" -> "street_light".

    :param label: a Vistas class name
    :return: lower case, words joined by underscores, brackets and dashes dropped
    """
    return "_".join(label.lower().replace("(", "").replace(")", "").replace("-", " ").split())


def plain(label: str) -> str:
    """A class name in words a reader knows: "Billboard" -> "sign".

    :param label: a Vistas class name
    :return: the words
    """
    return PLAIN_WORDS.get(label, label.lower())


def classify(shares: pd.DataFrame, counts: pd.DataFrame) -> pd.DataFrame:
    """Everything found in every side view.

    :param shares: segmentation_shares.csv
    :param counts: object_counts.csv
    :return: one row per side view and class present, the biggest share first within each view
    """
    # Put both tables in the same view order, so that row i is the same side view in each
    shares = shares.sort_values(["point_id", "side"]).reset_index(drop=True)
    counts = counts.sort_values(["point_id", "side"]).reset_index(drop=True)
    # Stop if the two tables do not describe the same side views
    if not shares[KEYS].equals(counts[KEYS]):
        sys.exit("segmentation_shares.csv and object_counts.csv do not list the same side views; re-run models.py")
    tables = []
    # Go through the classes one at a time
    for name, group in CLASSES:
        # Share of each view that is this class
        share = shares[f"share_{slug(name)}"]
        # Objects of this class in each view, or empty if models.py does not count it
        count_column = f"count_{slug(name)}"
        objects = counts[count_column] if count_column in counts else pd.Series(np.nan, index=counts.index)
        # Present = share > 0 or objects > 0
        present = (share > 0) | (objects > 0)
        # One row for every view that has this class
        found = shares.loc[present, KEYS].copy()
        found["class"] = name
        found["group"] = group
        found["share"] = share[present]
        found["objects"] = objects[present].astype("Int64")
        tables.append(found)
    # All classes together, view by view, the biggest first (equal shares: by name, so a repeat run is identical)
    out = pd.concat(tables)
    return out.sort_values(["point_id", "side", "share", "class"], ascending=[True, True, False, True],
                           ignore_index=True)


def summarise(found: pd.DataFrame, views: int) -> pd.DataFrame:
    """How common each of the 63 classes is, including the ones never found.

    :param found: classify's table
    :param views: how many side views there are
    :return: one row per class, the most common first
    """
    rows = []
    # Go through the classes one at a time
    for name, group in CLASSES:
        # The views that have this class
        these = found[found["class"] == name]
        # Mean share = sum of shares / all views (a view without the class counts as 0)
        rows.append({"class": name, "plain_words": plain(name), "group": group, "views": len(these),
                     "share_of_views": round(len(these) / views, 4),
                     "mean_share": round(these.share.sum() / views, 5),
                     "largest_share": these.share.max() if len(these) else 0.0,
                     "objects_counted": these.objects.sum() if these.objects.notna().any() else pd.NA})
    # The most common first (equal: the bigger mean share, then by name)
    out = pd.DataFrame(rows).astype({"objects_counted": "Int64"})
    return out.sort_values(["views", "mean_share", "class"], ascending=[False, False, True], ignore_index=True)


def main() -> int:
    """Join the two tables and save the list and its summary.

    :return: exit code
    """
    # Input folder and output folder
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--study", default=str(STUDY), help="folder with the two tables (default Data/cv_study_2026-11)")
    parser.add_argument("--out", help="where to write (default: the --study folder)")
    options = parser.parse_args()
    study, out = Path(options.study), Path(options.out or options.study)
    # What models.py saved
    shares = pd.read_csv(study / "segmentation_shares.csv")
    counts = pd.read_csv(study / "object_counts.csv")
    # Everything found in every view, then how common each class is
    found = classify(shares, counts)
    summary = summarise(found, len(shares))
    # Save both tables
    out.mkdir(parents=True, exist_ok=True)
    found.to_csv(out / "classification.csv", index=False)
    summary.to_csv(out / "classification_summary.csv", index=False)
    # Say what came out
    per_view = found.groupby(["point_id", "side"]).size()
    print(f"[classify] {len(shares)} side views: {int((summary.views > 0).sum())} of {len(CLASSES)} classes found, "
          f"{int(per_view.min())} to {int(per_view.max())} per view (median {per_view.median():g})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
