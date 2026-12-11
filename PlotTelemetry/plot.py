
import os
import sys
import csv
import re
import glob
import matplotlib.pyplot as plt

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "logs")
SIMULATED_FILE = "simulated_telemetry.csv"
DRAG_FILE_PATTERN = "simulated_telemetry_cd=*"

if len(sys.argv) < 3:
    print("Usage: python plot.py <csv_file> <column_name> [column_name ...]")
    sys.exit(1)

fileName = sys.argv[1]
cols = sys.argv[2:]
num_cols = len(cols)

units = {
    "ALTITUDE": "km", "LATITUDE": "deg", "VELOCITY": "m/s",
    "VERTICAL_VELOCITY": "m/s", "AIR_RELATIVE_VELOCITY": "m/s",
    "THROTTLE": None, "TOTAL_THRUST": "kN", "PRESSURE": "kPa",
    "DYNAMIC_PRESSURE": "kPa", "DENSITY": "kg/m^3",
    "DRAG_COEF": None, "AREA": "m^2", "TARGET_PITCH": "deg",
    "MEASURED_PITCH": "deg", "STAGE_FUEL_REMAINING": "%",
    "VESSEL_MASS": "t", "GRAVITY_MAGNITUDE": "m/s^2",
    "DRAG": "kN"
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

        # Determine the actual CSV columns required
        required_columns = set(cols) - {"DRAG"}

        if "DRAG" in cols:
            required_columns.update([
                "DRAG_COEF",
                "DYNAMIC_PRESSURE",
                "AREA"
            ])

        missing = required_columns - set(reader.fieldnames or [])

        if missing:
            raise KeyError(
                f"{path} has no column(s): {', '.join(sorted(missing))}"
            )

        for row in reader:
            time.append(float(row["MET"]))

            for col in cols:
                if col == "DRAG":
                    values[col].append(
                        float(row["DRAG_COEF"])
                        * float(row["DYNAMIC_PRESSURE"])
                        * float(row["AREA"])
                    )

                elif col == "ALTITUDE":
                    values[col].append(float(row[col]) / 1000.0)

                else:
                    values[col].append(float(row[col]))

    return time, values



def find_drag_files():
    """
    Automatically discover simulated telemetry files.

    Only files whose Cd filename value ends in 0 or 5
    are included.

    Filename Cd values are 100 times the actual coefficient.
    """
    pattern = os.path.join(LOG_DIR, DRAG_FILE_PATTERN)

    drag_files = []

    for path in glob.glob(pattern):
        if not os.path.isfile(path):
            continue

        filename = os.path.basename(path)

        match = re.fullmatch(
            r"simulated_telemetry_cd=(\d+)(?:\.csv)?",
            filename
        )

        if not match:
            continue

        cd_integer = int(match.group(1))

        # Only include coefficients ending in 0 or 5
        if match.group(1)[-1] not in ("0", "5"):
            continue

        cd_value = cd_integer / 100.0

        drag_files.append((cd_value, path))

    # Sort numerically by Cd
    drag_files.sort(key=lambda item: item[0])

    return drag_files


# ---------------------------------------------------------
# Read telemetry
# ---------------------------------------------------------

# Always read the flown telemetry
flown_time, flown_values = read_series(
    os.path.join(LOG_DIR, fileName), cols
)

# Read the standard simulated telemetry only for non-DRAG columns
standard_cols = [col for col in cols if col != "DRAG"]

simulated_time = None
simulated_values = None

if standard_cols:
    simulated_path = os.path.join(LOG_DIR, SIMULATED_FILE)

    if fileName != SIMULATED_FILE and os.path.exists(simulated_path):
        simulated_time, simulated_values = read_series(
            simulated_path, standard_cols
        )

# Discover drag coefficient simulations if DRAG is requested
drag_series = []

if "DRAG" in cols:
    drag_files = find_drag_files()

    if not drag_files:
        print("Warning: No matching drag coefficient telemetry files found.")

    for cd_value, path in drag_files:
        time, values = read_series(path, ["DRAG"])

        drag_series.append((
            f"Python (Cd={cd_value:.2f})",
            time,
            values
        ))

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

# Colorblind-friendly palette
colors = plt.cm.tab10.colors

fig, axs = plt.subplots(
    num_cols, 1,
    figsize=(9, 3.5 * num_cols),
    sharex=True,
    squeeze=False
)

axs = axs[:, 0]

# ---------------------------------------------------------
# Plot data
# ---------------------------------------------------------

for i, col in enumerate(cols):
    ax = axs[i]
    ax.set_xlim(0, 222)

    if col == "DRAG":

        # Plot KSP telemetry
        ax.plot(
            flown_time,
            flown_values[col],
            label="KSP",
            color=colors[0],
            linewidth=1.0
        )

        # Plot every discovered Cd simulation
        for j, (label, time, values) in enumerate(drag_series):
            ax.plot(
                time,
                values[col],
                label=label,
                color=colors[(j + 1) % len(colors)],
                linewidth=1.0
            )

    else:

        # Plot KSP telemetry
        ax.plot(
            flown_time,
            flown_values[col],
            label="KSP",
            color=colors[0],
            linewidth=1.0
        )

        # Plot standard Python simulation
        if simulated_time is not None:
            ax.plot(
                simulated_time,
                simulated_values[col],
                label="Python",
                color=colors[1],
                linewidth=1.0
            )

    if col == "ALTITUDE":
        # Atmosphere boundary at 70 km
        ax.axhline(
            y=70,
            color="black",
            linestyle=":",
            linewidth=1.5,
            label="Atmosphere Boundary (70 km)"
        )

    # Labels and formatting
    if units.get(col, None) is not None:
        ax.set_ylabel(
            f"{col.replace('_', ' ')} [/{units[col]}]",
            labelpad=8
        )
    else:
        ax.set_ylabel(
            f"{col.replace('_', ' ')}",
            labelpad=8
        )

    # Subtle grid
    ax.grid(
        True,
        linestyle="--",
        linewidth=0.4,
        alpha=0.4
    )

    # Remove unnecessary borders
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    # Clean tick formatting
    ax.tick_params(
        direction="out",
        length=4,
        width=0.4
    )

    # Staging event
    ax.axvline(
        x=117.2,
        color="red",
        linestyle="--",
        linewidth=1.5,
        label="Stage Separation"
    )

    # Legend (after all plot elements are added)
    ax.legend(
        loc="best",
        frameon=False,
        ncol=1
    )

# ---------------------------------------------------------
# Finalize and export
# ---------------------------------------------------------

axs[-1].set_xlabel("Time (s)", labelpad=8)

fig.tight_layout(pad=2.0)

fig.savefig("results.pdf", format="pdf")
fig.savefig("results.png", format="png", dpi=300)

plt.show()
