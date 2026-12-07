import os
import sys
import csv
import matplotlib.pyplot as plt

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "logs")
SIMULATED_FILE = "simulated_telemetry.csv"

if(len(sys.argv) < 3):
    print("Usage: python plot.py <csv_file> <column_name> [column_name ...]")
    sys.exit(1)

fileName = sys.argv[1]
cols = sys.argv[2:]
num_cols = len(cols)


def read_series(path, cols):
    """
    Read MET and the requested columns from one telemetry CSV.

    Both the flown log and the simulated log share the same header, so the
    same reader serves each. Returns (time, {column: values}).
    """
    time = []
    values = {col: [] for col in cols}

    with open(path, mode='r', newline='', encoding='utf-8') as file:
        reader = csv.DictReader(file)

        missing = [col for col in cols if col not in (reader.fieldnames or [])]
        if missing:
            raise KeyError(f"{path} has no column(s): {', '.join(missing)}")

        for row in reader:
            time.append(float(row["MET"]))
            for col in cols:
                values[col].append(float(row[col]))

    return time, values


# The flown log and the simulated log are separate runs on a shared time base,
# so they are plotted as separate traces rather than concatenated into one.
series = []

flown_time, flown_values = read_series(os.path.join(LOG_DIR, fileName), cols)
series.append((fileName, flown_time, flown_values))

simulated_path = os.path.join(LOG_DIR, SIMULATED_FILE)
if fileName != SIMULATED_FILE and os.path.exists(simulated_path):
    sim_time, sim_values = read_series(simulated_path, cols)
    series.append(("simulated", sim_time, sim_values))

fig, axs = plt.subplots(num_cols, 1, figsize=(10, 5 * num_cols), sharex=True,
                        squeeze=False)
axs = axs[:, 0]
for i, col in enumerate(cols):
    axs[i].set_title(f"{col}")
    for label, time, values in series:
        axs[i].plot(time, values[col], label=label)
    axs[i].set_ylabel(col)
    axs[i].grid(True)
    axs[i].legend()
axs[-1].set_xlabel('Time')
plt.show()