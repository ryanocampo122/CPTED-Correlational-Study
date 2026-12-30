#!/usr/bin/env python3
"""
draw_classification.py
======================
CPTED Vision | Four side views with everything the model found in them named on the photo

Each picture is the plain photo with a name on every kind of thing the model found: a box around each object (a pole,
a bench, a traffic sign) and a name placed on each area (the building, the road, the sky). Beside the pictures it
prints the full list for the view with the share of each class, from classification.csv.

The model is not run. Its class for every pixel is read back from the pictures already saved in Docs/figures: an
overlay there is 0.45 x photo + 0.55 x class colour, and the photo is saved next to it, so
    class colour = (overlay - 0.45 x photo) / 0.55
and the nearest class colour among the classes published for that view is the class. Each map is compared with
segmentation_shares.csv, and the script stops if any class is further off than TOLERANCE. The object boxes come from
classification_examples.json, and the script stops if they do not match object_counts.csv.

Writes Docs/figures/model_details/classification_examples.png, and with --pictures <folder> also each photo on its own.

USAGE (repository root):  .venv/bin/python Scripts/reporting/draw_classification.py [--pictures <folder>]
"""
# Command-line options, the example list and file paths
import argparse
import json
import sys
from pathlib import Path

# Pictures, tables and shape tools
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from scipy import ndimage  # noqa: E402

# The class list and the shared class colours
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "Scripts" / "cv_study"))
from classify import CLASSES, plain, slug  # noqa: E402
from make_figures_november import class_palette  # noqa: E402

# The study folder, the saved pictures, the example views and the figure this script makes
STUDY = REPO / "Data" / "cv_study_2026-11"
FIGURES = REPO / "Docs" / "figures"
FIG12 = FIGURES / "mid_point_november" / "fig12_segmentation_examples.png"
SMALL = FIGURES / "segmentation_all"
EXAMPLES = HERE / "classification_examples.json"
OUT = FIGURES / "model_details" / "classification_examples.png"

# Class names by id in the model's order: the 63 street classes, then the two of the camera's own car
LABELS = [name for name, _ in CLASSES] + ["Car Mount", "Ego Vehicle"]
CAMERA_CAR = "Ego Vehicle"

# Where fig12's panels are, in its own pixels: photo column, overlay column, top of each row, panel size
FIG12_PHOTO_X, FIG12_OVERLAY_X = 13, 746
FIG12_TOPS = [48, 584, 1120, 1656]
FIG12_SIZE = (636, 476)

# Where the overlay starts in a small picture (240 wide, then a gap of 6)
SMALL_WIDTH, SMALL_OVERLAY_X = 240, 246

# The largest gap allowed between a share in the recovered map and the published one. The small pictures are
# compressed and 1/4 size, so thin things lose or gain a little at their edges
TOLERANCE = 0.025

# Size of a side view, and of the text on it
VIEW = (1024, 768)
TEXT_SIZE = 23

# An area smaller than this many pixels gets a box like an object, because its name would not fit on it
SMALL_AREA = 5000

# Object colours that stand out on a photo (the areas keep the colours of fig12)
OBJECT_COLOURS = {"Pole": (47, 124, 246), "Street Light": (250, 210, 20), "Billboard": (15, 118, 110),
                  "Traffic Sign (Front)": (150, 30, 40), "Traffic Light": (214, 40, 100), "Bench": (247, 95, 160),
                  "Trash Can": (139, 92, 246), "Bike Rack": (16, 190, 140), "Manhole": (90, 60, 50),
                  "Banner": (120, 40, 140), "Car": (249, 115, 22)}


def published_ids(row: pd.Series) -> list[int]:
    """The class ids that the published shares say are in one view.

    :param row: the view's row of segmentation_shares.csv
    :return: class ids, with the camera's own car if it shows
    """
    ids = []
    # Go through the 63 street classes
    for i in range(len(CLASSES)):
        # Present = share > 0
        if row[f"share_{slug(LABELS[i])}"] > 0:
            ids.append(i)
    # The camera's own car is kept in a column of its own
    if row.camera_vehicle_share_of_picture > 0:
        ids.append(LABELS.index(CAMERA_CAR))
    return ids


def recover_map(photo: np.ndarray, overlay: np.ndarray, row: pd.Series) -> np.ndarray:
    """The model's class for every pixel, read back from a saved overlay.

    :param photo: the photo as saved beside the overlay, height x width x 3
    :param overlay: the photo with the class colours laid over it, the same size
    :param row: the view's row of segmentation_shares.csv
    :return: class id per pixel, -1 where the model gave no class
    """
    # Colour per class; the last row is white, for pixels with no class
    palette = class_palette(LABELS).astype(float)
    ids = np.array(published_ids(row) + [len(LABELS)])
    # class colour = (overlay - 0.45 x photo) / 0.55
    colour = (overlay.astype(float) - 0.45 * photo) / 0.55
    # d(p, k) = |colour(p) - palette(k)|, for every pixel p and every class k in the view
    distance = np.linalg.norm(colour[:, :, None, :] - palette[ids][None, None, :, :], axis=-1)
    # class(p) = argmin_k d(p, k)
    label_map = ids[distance.argmin(axis=-1)]
    return np.where(label_map == len(LABELS), -1, label_map)


def load_map(example: dict, row: pd.Series) -> np.ndarray:
    """The class map of one example view from whichever saved picture shows it best.

    :param example: one entry of classification_examples.json
    :param row: the view's row of segmentation_shares.csv
    :return: class id per pixel, -1 where the model gave no class
    """
    # Only the small picture exists for this view
    if example["fig12_row"] is None:
        path = SMALL / f"{example['point_id']}_{example['side']}.jpg"
        picture = np.asarray(Image.open(path).convert("RGB")).astype(float)
        return recover_map(picture[:, :SMALL_WIDTH], picture[:, SMALL_OVERLAY_X:], row)
    # fig12 shows it larger: cut out its photo panel and its overlay panel
    picture = np.asarray(Image.open(FIG12).convert("RGB")).astype(float)
    top = FIG12_TOPS[example["fig12_row"]]
    width, height = FIG12_SIZE
    photo = picture[top:top + height, FIG12_PHOTO_X:FIG12_PHOTO_X + width]
    overlay = picture[top:top + height, FIG12_OVERLAY_X:FIG12_OVERLAY_X + width]
    return recover_map(photo, overlay, row)


def check_map(label_map: np.ndarray, row: pd.Series, name: str) -> float:
    """Stop if a recovered map does not agree with the published shares.

    :param label_map: class id per pixel
    :param row: the view's row of segmentation_shares.csv
    :param name: the view's name, for the message
    :return: the largest gap over all classes
    """
    # The street scene is everything but the camera's own car
    scene = label_map.size - np.count_nonzero(label_map >= len(CLASSES))
    gaps = []
    # Go through the 63 street classes
    for i in range(len(CLASSES)):
        # gap = |pixels of the class / scene - published share|
        gaps.append(abs(np.count_nonzero(label_map == i) / scene - row[f"share_{slug(LABELS[i])}"]))
    worst = int(np.argmax(gaps))
    # Too far off: the picture is not the one the shares were made from
    if gaps[worst] > TOLERANCE:
        sys.exit(f"{name}: {LABELS[worst]} is {gaps[worst]:.3f} away from its published share")
    return gaps[worst]


def check_boxes(example: dict, row: pd.Series) -> None:
    """Stop if the example's boxes are not one for every object the model counted in the view.

    :param example: one entry of classification_examples.json
    :param row: the view's row of object_counts.csv
    """
    drawn = [box["class"] for box in example["counted"]]
    # Go through every class
    for name, _ in CLASSES:
        column = f"count_{slug(name)}"
        # Only the classes that are counted: boxes must equal the published count
        if column in row and drawn.count(name) != row[column]:
            sys.exit(f"{example['point_id']} {example['side']}: {drawn.count(name)} boxes for {name}, "
                     f"{row[column]} published")


def overlap(first: tuple, second: tuple) -> float:
    """Area that two rectangles share.

    :param first: left, top, right, bottom
    :param second: left, top, right, bottom
    :return: the area in pixels, 0 if they do not touch
    """
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return max(width, 0) * max(height, 0)


class Labeller:
    """Places names on one photo so that they cover each other and the boxed objects as little as possible."""

    def __init__(self, photo: Image.Image, boxes: list[tuple]):
        """Start with the photo and the boxes that names should stay off.

        :param photo: the side view
        :param boxes: every object box in the view
        """
        self.photo = photo
        self.draw = ImageDraw.Draw(photo)
        self.font = ImageFont.truetype(str(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans-Bold.ttf"),
                                       TEXT_SIZE)
        self.boxes = boxes
        self.placed = []

    def size(self, text: str) -> tuple[int, int]:
        """Width and height of a name with its padding.

        :param text: the name
        :return: width, height in pixels
        """
        return int(self.draw.textlength(text, font=self.font)) + 16, TEXT_SIZE + 11

    def cost(self, spot: tuple) -> float:
        """How much a name placed here would cover.

        :param spot: left, top, right, bottom of the name
        :return: covered area, names counted much more than boxes
        """
        covered = 0.0
        # Names already placed (with a small margin around them)
        for other in self.placed:
            covered += 200 * overlap((spot[0] - 5, spot[1] - 5, spot[2] + 5, spot[3] + 5), other)
        # Boxed objects
        for box in self.boxes:
            # A small object would vanish under a name, so covering it costs more than covering part of a big one
            area = max((box[2] - box[0]) * (box[3] - box[1]), 1)
            covered += overlap(spot, box) * (12 if area < 12000 else 1.5)
        return covered

    def write(self, spot: tuple, text: str, colour: tuple) -> None:
        """Draw one name.

        :param spot: left, top, right, bottom
        :param text: the name
        :param colour: the class colour behind it
        """
        # Dark text on light colours, white text on dark ones
        ink = (17, 24, 39) if np.dot(colour, [0.299, 0.587, 0.114]) > 135 else (255, 255, 255)
        self.draw.rounded_rectangle(spot, radius=7, fill=tuple(colour), outline=(255, 255, 255), width=2)
        self.draw.text((spot[0] + 8, (spot[1] + spot[3]) / 2), text, font=self.font, fill=ink, anchor="lm")
        self.placed.append(spot)

    def name_box(self, box: tuple, text: str, colour: tuple) -> bool:
        """Name a boxed object just outside its box, on the side with the most room.

        :param box: the object's box
        :param text: the name
        :param colour: the class colour
        :return: True if the name was drawn, False if there was no free place
        """
        width, height = self.size(text)
        left, top, right, bottom = box
        middle_x, middle_y = (left + right - width) / 2, (top + bottom - height) / 2
        # Above, below, right and left of the box, centred or lined up with an end
        corners = [(middle_x, top - height - 5), (middle_x, bottom + 5),
                   (right + 6, middle_y), (left - width - 6, middle_y), (left, top - height - 5), (left, bottom + 5), (right - width, top - height - 5),
                   (right - width, bottom + 5), (right + 6, top), (left - width - 6, top),
                   (right + 6, bottom - height), (left - width - 6, bottom - height),
                   (right + 6, top + (bottom - top) / 4), (left - width - 6, top + (bottom - top) / 4),
                   (right + 6, bottom + 5), (left - width - 6, bottom + 5), (right + 6, top - height - 5),
                   (left - width - 6, top - height - 5)]
        best, lowest = None, None
        # Go through the places around the box
        for i in range(len(corners)):
            # Keep the name inside the photo
            x = min(max(corners[i][0], 4), VIEW[0] - width - 4)
            y = min(max(corners[i][1], 4), VIEW[1] - height - 4)
            spot = (round(x), round(y), round(x + width), round(y + height))
            # cost = area covered + a little for the later places in the list
            cost = self.cost(spot) + 6 * i
            # If this place covers less than the best so far
            if lowest is None or cost < lowest:
                best, lowest = spot, cost
        # No name at all is better than one on top of another name
        for other in self.placed:
            if overlap(best, other) > 0:
                return False
        self.write(best, text, colour)
        return True

    def name_area(self, area: np.ndarray, text: str, colour: tuple) -> None:
        """Name an area on the area itself, where it is widest and least covered.

        :param area: True where the area is, the size of the photo
        :param text: the name
        :param colour: the class colour
        """
        width, height = self.size(text)
        # Share of the name's rectangle that would lie on the area, for every place its middle could be
        cover = ndimage.uniform_filter(area.astype(float), size=(height, width), mode="constant")
        best, lowest = None, None
        # Go through a grid of places, 12 pixels apart
        for y in range(height // 2 + 4, VIEW[1] - height // 2 - 4, 12):
            for x in range(width // 2 + 4, VIEW[0] - width // 2 - 4, 12):
                # The middle of the name must be on the area
                if not area[y, x]:
                    continue
                spot = (x - width // 2, y - height // 2, x - width // 2 + width, y - height // 2 + height)
                # cost = covered area + the part of the name that hangs over something else
                cost = self.cost(spot) + 1500 * (1 - cover[y, x])
                # If this place is better than the best so far
                if lowest is None or cost < lowest:
                    best, lowest = spot, cost
        # A thin area (a curb) may have no grid point on it: its middle pixel then
        if best is None:
            rows, columns = np.nonzero(area)
            k = len(rows) // 2
            x = min(max(int(columns[k]) - width // 2, 4), VIEW[0] - width - 4)
            y = min(max(int(rows[k]) - height // 2, 4), VIEW[1] - height - 4)
            best = (x, y, x + width, y + height)
        self.write(best, text, colour)


def draw_view(example: dict, label_map: np.ndarray, photo: Image.Image) -> Image.Image:
    """One photo with everything the model found in it named.

    :param example: one entry of classification_examples.json
    :param label_map: class id per pixel
    :param photo: the side view
    :return: the picture
    """
    palette = class_palette(LABELS)
    objects = example["counted"] + example["not_counted"]
    boxes = [tuple(o["box"]) for o in objects]
    picture = photo.copy()
    labeller = Labeller(picture, boxes)
    # A box around every object: a white line outside a coloured one, so it shows on light and dark
    for o in objects:
        left, top, right, bottom = o["box"]
        labeller.draw.rectangle([left - 3, top - 3, right + 3, bottom + 3], outline=(255, 255, 255), width=2)
        labeller.draw.rectangle([left - 1, top - 1, right + 1, bottom + 1], outline=OBJECT_COLOURS[o["class"]], width=4)
    # The class map at the photo's size
    full = np.asarray(Image.fromarray(label_map.astype(np.int16)).resize(VIEW, Image.Resampling.NEAREST))
    boxed = [o["class"] for o in objects]
    # The areas: every class in the view that has no box, the smallest first because it has the fewest places to go
    ids = [i for i in np.unique(full) if i >= 0 and LABELS[i] not in boxed]
    ids.sort(key=lambda i: np.count_nonzero(full == i))
    # Name one object of each class first, the biggest, so that every class is named somewhere
    objects = sorted(objects, key=lambda o: -(o["box"][2] - o["box"][0]) * (o["box"][3] - o["box"][1]))
    first = [o for k, o in enumerate(objects) if o["class"] not in [p["class"] for p in objects[:k]]]
    for o in sorted(first, key=lambda o: (o["box"][2] - o["box"][0]) * (o["box"][3] - o["box"][1])):
        if not labeller.name_box(tuple(o["box"]), plain(o["class"]), OBJECT_COLOURS[o["class"]]):
            sys.exit(f"{example['point_id']} {example['side']}: no room to name {o['class']}")
    # Then the areas
    for i in ids:
        # The thickest connected part of the area: the one holding the pixel that is furthest from the area's edge
        # (the longest part can be a thin line that the picture's compression left along another object)
        parts, _ = ndimage.label(full == i)
        depth = ndimage.distance_transform_edt(full == i)
        part = parts == parts.flat[int(np.argmax(depth))]
        words = "camera's own car" if LABELS[i] == CAMERA_CAR else plain(LABELS[i])
        colour = tuple(int(c) for c in palette[i])
        # A small area: a box around it and its name beside the box
        if part.sum() < SMALL_AREA and np.count_nonzero(full == i) < SMALL_AREA:
            rows, columns = np.nonzero(part)
            box = (int(columns.min()), int(rows.min()), int(columns.max()), int(rows.max()))
            labeller.draw.rectangle([box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3], outline=(255, 255, 255), width=2)
            labeller.draw.rectangle([box[0] - 1, box[1] - 1, box[2] + 1, box[3] + 1], outline=colour, width=4)
            if not labeller.name_box(box, words, colour):
                sys.exit(f"{example['point_id']} {example['side']}: no room to name {words}")
        # Any other area: its name on the area itself
        else:
            labeller.name_area(part, words, colour)
    # Then the other objects, wherever there is still room
    for o in objects:
        if o not in first:
            labeller.name_box(tuple(o["box"]), plain(o["class"]), OBJECT_COLOURS[o["class"]])
    return picture


def listing(found: pd.DataFrame) -> str:
    """Everything in one view in words: "building 37%, road 24%, 2 signs 2%, ...".

    :param found: the view's rows of classification.csv
    :return: the list, the biggest share first
    """
    parts = []
    # Go through the classes in the view
    for i in range(len(found)):
        row = found.iloc[i]
        # Percent, or "<1%" when it would round to 0
        percent = f"{round(100 * row.share)}%" if row.share >= 0.005 else "<1%"
        parts.append(f"{plain(row['class'])} {percent}")
    return ", ".join(parts)


def main() -> int:
    """Draw the four example views, check them, and save the figure.

    :return: exit code
    """
    # An optional folder for the single pictures
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pictures", help="also save each named photo on its own in this folder")
    parser.add_argument("--out", default=str(OUT), help="where to save the figure")
    options = parser.parse_args()
    # The published tables and the example views
    shares = pd.read_csv(STUDY / "segmentation_shares.csv").set_index(["point_id", "side"])
    counts = pd.read_csv(STUDY / "object_counts.csv").set_index(["point_id", "side"])
    found = pd.read_csv(STUDY / "classification.csv")
    manifest = pd.read_csv(STUDY / "image_manifest.csv").set_index("point_id")
    examples = json.loads(EXAMPLES.read_text())["views"]
    fig, axes = plt.subplots(2, 2, figsize=(12.4, 11.2))
    # Go through the four views
    for k in range(len(examples)):
        example = examples[k]
        view = (example["point_id"], example["side"])
        name = f"{view[0]} {view[1]}"
        # The model's class for every pixel, checked against the published shares; the boxes against the counts
        label_map = load_map(example, shares.loc[view])
        gap = check_map(label_map, shares.loc[view], name)
        check_boxes(example, counts.loc[view])
        # The named photo
        photo = Image.open(STUDY / manifest.loc[view[0], f"view_{view[1]}"]).convert("RGB")
        picture = draw_view(example, label_map, photo)
        these = found[(found.point_id == view[0]) & (found.side == view[1])]
        print(f"[classification] {name}, {example['street']}: {len(these)} classes; largest gap to a published share "
              f"{gap:.4f}\n    {listing(these)}")
        # On its own, if asked for
        if options.pictures:
            Path(options.pictures).mkdir(parents=True, exist_ok=True)
            picture.save(Path(options.pictures) / f"{view[0]}_{view[1]}.png")
        # In the figure, with the full list under it
        ax = axes.flat[k]
        ax.imshow(picture)
        ax.set_title(f"{name}, {example['street']}, {counts.loc[view].capture_year}: {len(these)} classes", loc="left",
                     fontsize=10, weight="bold")
        ax.set_xlabel(wrap(listing(these)), fontsize=8.2, loc="left")
        ax.set_xticks([]), ax.set_yticks([])
    fig.text(0.995, 0.004, "Images: Mapillary contributors (CC BY-SA 4.0). Classes: Mask2Former (Mapillary Vistas), as "
             "the model gave them, mistakes included", ha="right", fontsize=7, color="#555")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.97, bottom=0.07, hspace=0.2, wspace=0.03)
    fig.savefig(options.out, dpi=130, metadata={"Software": None})
    plt.close(fig)
    return 0


def wrap(text: str, width: int = 98) -> str:
    """Break a list over lines at its commas.

    :param text: the list
    :param width: the longest line in characters
    :return: the text with line breaks
    """
    lines = [""]
    # Go through the items
    for item in text.split(", "):
        # Start a new line when this item no longer fits
        if len(lines[-1]) + len(item) + 2 > width:
            lines.append("")
        lines[-1] += item + ", "
    return "\n".join(line.strip() for line in lines).rstrip(",")


if __name__ == "__main__":
    sys.exit(main())
