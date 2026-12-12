
import os
import csv
import re
import glob
import matplotlib.pyplot as plt

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "logs")

COLS = ["ALTITUDE", "VELOCITY", "DRAG", "THROTTLE"]

units = {
    "ALTITUDE": "/km", "LATITUDE": "/deg", "VELOCITY": "/m/s",
    "VERTICAL_VELOCITY": "/m/s", "AIR_RELATIVE_VELOCITY": "/m/s",
    "THROTTLE": None, "/TOTAL_THRUST": "/kN", "PRESSURE": "/kPa",
    "DYNAMIC_PRESSURE": "/kPa", "DENSITY": "/kg/m^3",
    "DRAG_COEF": None, "AREA": "/m^2", "TARGET_PITCH": "/deg",
    "MEASURED_PITCH": "/deg", "STAGE_FUEL_REMAINING": "%",
    "VESSEL_MASS": "/t", "GRAVITY_MAGNITUDE": "/m/s^2",
    "DRAG": "/kN"
}


def read_series(path, cols):
    """
    Read MET and requested columns from one telemetry CSV.

    DRAG is calculated from DRAG_COEF, DYNAMIC_PRESSURE, and AREA.
    ALTITUDE is converted from meters to kilometers.
    """
    time = []
    values = {col: [] for col in cols}

    with open(path, mode='r', newline='', encoding='utf-8') as file:
        reader = csv.DictReader(file)

        required_columns = set(cols) - {"DRAG"}

        if "DRAG" in cols:
            required_columns.update(["DRAG_COEF", "DYNAMIC_PRESSURE", "AREA"])

        missing = required_columns - set(reader.fieldnames or [])

        if missing:
            raise KeyError(
                f"{path} has no column(s): {', '.join(sorted(missing))}"
            )

        for row in reader:
            raw_alt = float(row["ALTITUDE"])
            if raw_alt >= 70000.0:
                break

            time.append(float(row["MET"]))

            for col in cols:
                if col == "DRAG":
                    values[col].append(
                        float(row["DRAG_COEF"])
                        * float(row["DYNAMIC_PRESSURE"])
                        * float(row["AREA"])
                    )

                elif col == "ALTITUDE":
                    values[col].append(raw_alt / 1000.0)

                else:
                    values[col].append(float(row[col]))

    return time, values


def parse_cd_from_filename(filename):
    """
    Extract the integer Cd value from filenames like:
      BasicRocket_cd=20.csv  ->  20
      simulated_telemetry_cd=20.csv  ->  20
    Returns None if no match.
    """
    match = re.search(r"cd=(\d+)", filename, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def discover_files():
    """
    Discover all telemetry files in LOG_DIR.

    Returns two lists:
      basic_files      – list of (cd_integer_or_None, label, path, is_baseline)
      simulated_files  – list of (cd_integer, label, path)

    Only simulated files whose Cd ends in 0 or 5 are included.
    """
    basic_files = []
    simulated_files = []

    for path in glob.glob(os.path.join(LOG_DIR, "*.csv")):
        if not os.path.isfile(path):
            continue

        filename = os.path.basename(path)

        if filename.startswith("BasicRocket_"):
            if re.search(r"[Bb]aseline", filename):
                basic_files.append((None, "KSP Baseline", path, True))
            else:
                cd_int = parse_cd_from_filename(filename)
                if cd_int is not None:
                    label = f"KSP (Cd={cd_int / 100.0:.2f})"
                    basic_files.append((cd_int, label, path, False))

        elif filename.startswith("simulated_telemetry_cd="):
            cd_int = parse_cd_from_filename(filename)
            if cd_int is None:
                continue
            cd_str = str(cd_int)
            if cd_str[-1] not in ("0", "5"):
                continue
            label = f"Python (Cd={cd_int / 100.0:.2f})"
            simulated_files.append((cd_int, label, path))

    basic_files.sort(key=lambda x: (x[0] is None, x[0]))
    simulated_files.sort(key=lambda x: x[0])

    return basic_files, simulated_files


# ---------------------------------------------------------
# Build a shared color map keyed by cd_integer
# ---------------------------------------------------------

basic_files, simulated_files = discover_files()

all_cd_integers = sorted(set(
    cd for cd, _, __, ___ in basic_files if cd is not None
) | set(
    cd for cd, _, __ in simulated_files
))

cd_colors = plt.cm.tab10.colors
cd_color_map = {cd: cd_colors[i % len(cd_colors)] for i, cd in enumerate(all_cd_integers)}

# ---------------------------------------------------------
# Read all series
# ---------------------------------------------------------

basic_series = []
for cd_int, label, path, is_baseline in basic_files:
    time, values = read_series(path, COLS)
    basic_series.append((cd_int, label, path, is_baseline, time, values))

simulated_series = []
for cd_int, label, path in simulated_files:
    time, values = read_series(path, COLS)
    simulated_series.append((cd_int, label, path, time, values))

# ---------------------------------------------------------
# Publication-style configuration
# ---------------------------------------------------------

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["STIXGeneral"],
    "mathtext.fontset": "stix",
    "font.size": 12,
    "axes.labelsize": 13,
    "axes.titlesize": 14,
    "legend.fontsize": 10,
    "xtick.labelsize": 11,
    "ytick.labelsize": 11,
    "lines.linewidth": 2.0,
    "axes.linewidth": 1.0,
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "savefig.bbox": "tight",
})

num_cols = len(COLS)

fig, axs = plt.subplots(
    num_cols, 1,
    figsize=(9, 3.5 * num_cols),
    sharex=False,
    squeeze=False
)

axs = axs[:, 0]

# ---------------------------------------------------------
# Plot data
# ---------------------------------------------------------

for i, col in enumerate(COLS):
    ax = axs[i]

    # Track the max time of actual data lines so we can set x-limits
    # independently of helper lines (axhline/axvline) that span full axes.
    max_t = 0.0

    # Plot BasicRocket files (solid lines)
    for cd_int, label, path, is_baseline, time, values in basic_series:
        color = "black" if is_baseline else cd_color_map[cd_int]
        ax.plot(
            time,
            values[col],
            label=label,
            color=color,
            linestyle="-",
            linewidth=1.0
        )
        if time:
            max_t = max(max_t, time[-1])

    # Plot simulated files (dashed lines)
    for cd_int, label, path, time, values in simulated_series:
        ax.plot(
            time,
            values[col],
            label=label,
            color=cd_color_map[cd_int],
            linestyle="--",
            linewidth=1.0
        )
        if time:
            max_t = max(max_t, time[-1])

    ax.set_xlim(0, max_t)

    if col == "ALTITUDE":
        ax.axhline(
            y=70,
            color="black",
            linestyle=":",
            linewidth=1.5,
            label="Atmosphere Boundary (70 km)"
        )

    if units.get(col, None) is not None:
        ax.set_ylabel(
            f"{col.replace('_', ' ')} [{units[col]}]",
            labelpad=8
        )
    else:
        ax.set_ylabel(
            f"{col.replace('_', ' ')}",
            labelpad=8
        )

    ax.grid(
        True,
        linestyle="--",
        linewidth=0.4,
        alpha=0.4
    )

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.tick_params(
        direction="out",
        length=4,
        width=0.4
    )

    if i == num_cols - 1:
        ax.set_xlabel("Time (s)", labelpad=8)
    else:
        ax.tick_params(labelbottom=False)
        ax.set_xlabel("")

# ---------------------------------------------------------
# Legends
# ---------------------------------------------------------

# First subplot: atmosphere boundary line only
atm_handles, atm_labels = [], []
for h, l in zip(*axs[0].get_legend_handles_labels()):
    if l == "Atmosphere Boundary (70 km)":
        atm_handles.append(h)
        atm_labels.append(l)
axs[0].legend(atm_handles, atm_labels, loc="best", frameon=False, fontsize=10)

# Build the shared bottom legend with paired (BasicRocket, Simulated) ordering.
# Use subplot index 1 to avoid picking up the atmosphere boundary line.
raw_handles, raw_labels = axs[1].get_legend_handles_labels()

baseline_pairs = [(h, l) for h, l in zip(raw_handles, raw_labels) if "Baseline" in l]
stage_pairs    = [(h, l) for h, l in zip(raw_handles, raw_labels) if "Stage" in l]

cd_set = sorted(set(
    [cd for cd, *_ in basic_series if cd is not None] +
    [cd for cd, *_ in simulated_series]
))

ordered_pairs = []
for cd in cd_set:
    cd_val = cd / 100.0
    for h, l in zip(raw_handles, raw_labels):
        if l == f"KSP (Cd={cd_val:.2f})":
            ordered_pairs.append((h, l))
    for h, l in zip(raw_handles, raw_labels):
        if l == f"Python (Cd={cd_val:.2f})":
            ordered_pairs.append((h, l))

first_pair    = ordered_pairs[:2]
rest_pairs    = ordered_pairs[2:]
final_pairs   = first_pair + baseline_pairs + rest_pairs + stage_pairs
final_handles = [h for h, l in final_pairs]
final_labels  = [l for h, l in final_pairs]

# ---------------------------------------------------------
# Finalize and export
# ---------------------------------------------------------

fig.tight_layout(pad=2.0)

fig.legend(
    final_handles,
    final_labels,
    loc="lower center",
    bbox_to_anchor=(0.5, 0.04),
    frameon=False,
    ncol=4,
    fontsize=10,
)

fig.subplots_adjust(bottom=0.18)

fig.savefig("results_all_cds.pdf", format="pdf")
fig.savefig("results_all_cds.png", format="png", dpi=300)

plt.show()
