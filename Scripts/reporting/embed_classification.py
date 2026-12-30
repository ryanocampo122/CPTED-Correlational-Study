#!/usr/bin/env python3
"""
embed_classification.py
=======================
CPTED Vision | The "everything in each photo" part of Docs/cv_pipeline.md

Writes the table of every class the model found, from classification_summary.csv, and the four named example views
(classification_examples.png, made by draw_classification.py) into Docs/cv_pipeline.md. Only the text between the two
markers below is replaced. The full list for each of the 492 side views is under its picture in the segmentation
gallery (embed_segmentation_gallery.py --text-only). No model is run.

USAGE (repository root):  .venv/bin/python Scripts/reporting/embed_classification.py
"""
# File paths and tables
import sys
from pathlib import Path

import pandas as pd

# The study folder, the doc it edits and the example figure
REPO = Path(__file__).resolve().parents[2]
STUDY = REPO / "Data" / "cv_study_2026-11"
DOC = REPO / "Docs" / "cv_pipeline.md"
FIGURE = REPO / "Docs" / "figures" / "model_details" / "classification_examples.png"

# The doc text between these two markers is rewritten on every run
START = "<!-- classification: start (written by Scripts/reporting/embed_classification.py) -->"
END = "<!-- classification: end -->"

# The order of the groups in the table
GROUPS = ["ground", "built", "nature", "street furniture", "vehicles", "people and animals"]

# Classes that are an area of the picture rather than separate objects, so a number of them means nothing
AREAS = ["Curb", "Fence", "Guard Rail", "Barrier", "Wall", "Bike Lane", "Curb Cut", "Parking", "Pedestrian Area",
         "Rail Track", "Road", "Service Lane", "Sidewalk", "Bridge", "Building", "Tunnel", "Lane Marking - General",
         "Mountain", "Sand", "Sky", "Snow", "Terrain", "Vegetation", "Water", "Pothole"]


def percent(share: float) -> str:
    """A share as a percentage, with more digits when it is small.

    :param share: 0 to 1
    :return: "25%", "1.3%", "0.05%" or "<0.01%"
    """
    value = 100 * share
    # Below 0.01%
    if value < 0.01:
        return "<0.01%"
    # Two digits after the point below 1%, one below 10%, none above
    if value < 1:
        return f"{value:.2f}%"
    return f"{value:.1f}%" if value < 10 else f"{value:.0f}%"


def table(summary: pd.DataFrame, views: int) -> str:
    """Every class that was found, group by group, the most common first.

    :param summary: classification_summary.csv
    :param views: how many side views there are
    :return: the table's Markdown
    """
    lines = [f"| Group | Class | Views it is in (of {views}) | Average share of a view | Largest share | "
             f"Objects counted |", "|---|---|---|---|---|---|"]
    # Go through the groups
    for group in GROUPS:
        found = summary[(summary.group == group) & (summary.views > 0)]
        # Go through the group's classes
        for i in range(len(found)):
            row = found.iloc[i]
            # The model's own class name in brackets when the plain words differ from it
            same = row.plain_words.lower() == row["class"].lower()
            name = row.plain_words if same else f"{row.plain_words} ({row['class']})"
            # The number of objects, or why there is none
            if row["class"] in AREAS:
                objects = "an area"
            else:
                objects = "not counted" if pd.isna(row.objects_counted) else str(int(row.objects_counted))
            # Percent of the views, or "<1%" when it would round to 0
            common = f"{round(100 * row.share_of_views)}%" if row.share_of_views >= 0.005 else "<1%"
            lines.append(f"| {group if i == 0 else ''} | {name} | {row.views} ({common}) | "
                         f"{percent(row.mean_share)} | {percent(row.largest_share)} | {objects} |")
    return "\n".join(lines)


def section(found: pd.DataFrame, summary: pd.DataFrame, shares: pd.DataFrame) -> str:
    """The text, the figure and the table.

    :param found: classification.csv
    :param summary: classification_summary.csv
    :param shares: segmentation_shares.csv
    :return: the section's Markdown
    """
    views = len(shares)
    per_view = found.groupby(["point_id", "side"]).size()
    present = summary[summary.views > 0]
    counted = int(present.objects_counted.notna().sum())
    never = sorted(summary[summary.views == 0].plain_words)
    # Views where the model gave no class to more than 5% of the picture
    unsure = int((shares.share_unlabelled > 0.05).sum())
    return (
        f"The model found {len(present)} of its {len(summary)} classes in the {views} side views, between "
        f"{per_view.min()} and {per_view.max()} in each (median {per_view.median():g}). On average it gave a class to "
        f"{100 * (1 - shares.share_unlabelled.mean()):.1f}% of the street scene; in {unsure} views it left more than "
        f"5% without one.\n\n"
        f"![Four side views with everything the model found in them named]({FIGURE.relative_to(DOC.parent)})\n\n"
        f"*Four side views with everything the model found in them named: a box around each object and a name on each "
        f"area, with the share of the view under each picture. Made by `Scripts/reporting/draw_classification.py`, which "
        f"checks each picture against the published shares and object counts. The names are the model's, mistakes "
        f"included: on 2nd Avenue North it calls a tree grate a manhole.*\n\n"
        + table(summary, views) +
        f"\n\nNever found: {', '.join(never)}.\n\n"
        f"Three things to keep in mind. First, \"everything\" means the {len(summary)} classes the model knows. It has "
        f"none for doors, windows, awnings or graffiti, for example. Second, objects are counted for {counted} of the "
        f"classes found. For other kinds of object, such as traffic signs, the table shows that they are there and how "
        f"much of the view they cover, but not how many there are. Counting them needs `models.py` to be changed and run "
        f"again. "
        f"Third, a class being listed does not mean it is right. The model finds a mountain in "
        f"{int(summary.set_index('class').views['Mountain'])} views, for example, and there is none near Downtown. Only "
        f"street lights and seating have passed the check in step 7.\n")


def main() -> int:
    """Rewrite the part of the doc between the two markers.

    :return: exit code
    """
    # The tables and the figure must exist first
    if not FIGURE.exists():
        sys.exit("run Scripts/reporting/draw_classification.py first")
    found = pd.read_csv(STUDY / "classification.csv")
    summary = pd.read_csv(STUDY / "classification_summary.csv")
    shares = pd.read_csv(STUDY / "segmentation_shares.csv")
    # Keep everything outside the markers as it is
    doc = DOC.read_text()
    before, rest = doc.split(START, 1)
    _, after = rest.split(END, 1)
    DOC.write_text(f"{before}{START}\n\n{section(found, summary, shares)}\n{END}{after}")
    print("wrote the classification section into", DOC)
    return 0


if __name__ == "__main__":
    sys.exit(main())
