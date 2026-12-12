import os
import csv
import re
import glob
import matplotlib.pyplot as plt

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "logs")


def parse_cd(filename):
    m = re.search(r"cd=(\d+)", filename, re.IGNORECASE)
    return int(m.group(1)) if m else None


def read_pitch_vs_altitude(path):
    alt_km, pitch = [], []
    with open(path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            a = float(row['ALTITUDE'])
            if a >= 70000.0:
                break
            alt_km.append(a / 1000.0)
            pitch.append(float(row['MEASURED_PITCH']))
    return alt_km, pitch


series = []
for path in sorted(glob.glob(os.path.join(LOG_DIR, "simulated_telemetry_cd=*.csv"))):
    cd_int = parse_cd(os.path.basename(path))
    if cd_int is None:
        continue
    alt, pitch = read_pitch_vs_altitude(path)
    series.append((cd_int, alt, pitch))

series.sort(key=lambda s: s[0])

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
    "lines.linewidth": 1.5,
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "savefig.bbox": "tight",
})

colors = plt.cm.tab10.colors

fig, ax = plt.subplots(figsize=(8, 6))

for i, (cd_int, alt, pitch) in enumerate(series):
    ax.plot(alt, pitch, color=colors[i % len(colors)],
            label=f"Cd={cd_int/100:.2f}")

ax.set_xlabel("Altitude [/km]", labelpad=8)
ax.set_ylabel("Pitch [/deg]", labelpad=8)
ax.set_title("Ascent Trajectory Profile")
ax.grid(True, linestyle="--", linewidth=0.4, alpha=0.4)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.legend(frameon=False)

fig.tight_layout()
fig.savefig("trajectories_vs_altitude.pdf", format="pdf")
fig.savefig("trajectories_vs_altitude.png", format="png", dpi=300)
plt.show()
