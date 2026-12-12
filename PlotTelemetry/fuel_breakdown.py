import os
import csv
import math
import glob
import re

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "logs")

STAGE1_FUEL = 8000.0
STAGE2_FUEL = 500.0
TOTAL_FUEL  = STAGE1_FUEL + STAGE2_FUEL

STAGE2_MASS_THRESHOLD = 2000.0

ATMOSPHERE_TOP_M = 70000.0


def compute_fuel_breakdown(path, total_fuel_override=None):
    """
    Parse a telemetry CSV and return (total_fuel, fuel_gravity, fuel_drag) in kg.

    Uses STAGE_FUEL_REMAINING deltas as the mass flow source so staging mass
    drops do not corrupt the calculation.

    At the stage transition the first logged stage-2 value may be < 500 because
    the second stage ignites before the logger triggers; that unlogged burn is
    recovered as (500 - first_stage2_reading).

    If total_fuel_override is provided it replaces the sum computed from the log
    (for runs that cut off before orbital insertion).
    """
    rows = []
    with open(path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            if float(row['ALTITUDE']) >= ATMOSPHERE_TOP_M:
                break
            rows.append({
                'met':       float(row['MET']),
                'fuel':      float(row['STAGE_FUEL_REMAINING']),
                'mass':      float(row['VESSEL_MASS']),
                'cd':        float(row['DRAG_COEF']),
                'q':         float(row['DYNAMIC_PRESSURE']),
                'area':      float(row['AREA']),
                'gravity':   float(row['GRAVITY_MAGNITUDE']),
                'pitch_deg': float(row['MEASURED_PITCH']),
            })

    fuel_drag    = 0.0
    fuel_gravity = 0.0
    fuel_logged  = 0.0

    in_stage2 = False

    for i in range(len(rows) - 1):
        r0 = rows[i]
        r1 = rows[i + 1]

        dt = r1['met'] - r0['met']
        if dt <= 0:
            continue

        stage2_now  = r0['mass'] < STAGE2_MASS_THRESHOLD
        stage2_next = r1['mass'] < STAGE2_MASS_THRESHOLD

        if not in_stage2 and stage2_next and not stage2_now:
            # Staging transition interval
            # Fuel from end of stage 1
            dm_stage1 = max(r0['fuel'], 0.0)
            # Unlogged stage-2 burn before first logger capture
            dm_stage2_unlogged = STAGE2_FUEL - r1['fuel']
            dm = dm_stage1 + max(dm_stage2_unlogged, 0.0)
            in_stage2 = True
        elif r1['fuel'] > r0['fuel']:
            # Stage fuel counter jumped up — staging already handled above,
            # this shouldn't occur, but guard against it
            dm = 0.0
        else:
            dm = r0['fuel'] - r1['fuel']

        fuel_logged += dm

        if dm <= 0:
            continue

        # Forces at mid-interval (use row i values; simple midpoint).
        # DYNAMIC_PRESSURE is logged in kPa (sea level ~= 100 at PRESSURE),
        # multiply by 1000 so drag force is in Newtons and comparable to
        # the gravity force computed below.
        # Gravity loss uses sin(pitch) because MEASURED_PITCH is the flight
        # path angle from horizontal: 90 deg straight up = full gravity loss.
        mass_mid  = r0['mass']
        f_drag    = r0['cd'] * (r0['q'] * 1000.0) * r0['area']
        pitch_rad = math.radians(r0['pitch_deg'])
        f_gravity = mass_mid * r0['gravity'] * math.sin(pitch_rad)

        f_total = f_drag + f_gravity
        if f_total <= 0:
            fuel_gravity += dm
            continue

        fuel_drag    += dm * (f_drag    / f_total)
        fuel_gravity += dm * (f_gravity / f_total)

    total_fuel = total_fuel_override if total_fuel_override is not None else fuel_logged

    # Scale drag/gravity split to match total_fuel when override is used
    if fuel_logged > 0 and total_fuel_override is not None:
        scale = total_fuel / fuel_logged
        fuel_drag    *= scale
        fuel_gravity *= scale

    return total_fuel, fuel_gravity, fuel_drag


def parse_cd_from_filename(filename):
    match = re.search(r"cd=(\d+)", filename, re.IGNORECASE)
    return int(match.group(1)) if match else None


def discover_files():
    ksp_files = []
    py_files  = []

    for path in glob.glob(os.path.join(LOG_DIR, "*.csv")):
        filename = os.path.basename(path)
        if filename.startswith("BasicRocket_"):
            if re.search(r"[Bb]aseline", filename):
                ksp_files.append((None, "Baseline", path))
            else:
                cd_int = parse_cd_from_filename(filename)
                if cd_int is not None:
                    ksp_files.append((cd_int, f"Cd={cd_int/100:.2f}", path))
        elif filename.startswith("simulated_telemetry_cd="):
            cd_int = parse_cd_from_filename(filename)
            if cd_int is not None:
                py_files.append((cd_int, f"Cd={cd_int/100:.2f}", path))

    ksp_files.sort(key=lambda x: (x[0] is None, x[0]))
    py_files.sort(key=lambda x: x[0])
    return ksp_files, py_files


# ---------------------------------------------------------------------------
# Total-fuel overrides for runs that cut off before orbital insertion.
# Key: basename of the CSV.  Value: total fuel used in kg.
# ---------------------------------------------------------------------------
TOTAL_FUEL_OVERRIDES = {
    # e.g. "BasicRocket_cd=50.csv": 8423.0,
}


def main():
    ksp_files, py_files = discover_files()

    col_w = [22, 18, 18, 18]
    headers = ["Run", "Total Fuel (kg)", "Gravity (kg)", "Drag (kg)"]

    def row_str(cells):
        return "  ".join(str(c).ljust(w) for c, w in zip(cells, col_w))

    separator = "-" * sum(col_w + [2 * (len(col_w) - 1)])

    print(row_str(headers))
    print(separator)

    all_cd_integers = sorted(set(
        [cd for cd, _, __ in ksp_files if cd is not None] +
        [cd for cd, _, __ in py_files]
    ))

    # Baseline first (no Cd grouping)
    for cd_int, label, path in ksp_files:
        if cd_int is None:
            override = TOTAL_FUEL_OVERRIDES.get(os.path.basename(path))
            total, grav, drag = compute_fuel_breakdown(path, override)
            print(row_str([f"KSP {label}", f"{total:.1f}", f"{grav:.1f}", f"{drag:.1f}"]))

    print()

    # Grouped by Cd: KSP then Python
    for cd in all_cd_integers:
        cd_val = cd / 100.0

        for cd_int, label, path in ksp_files:
            if cd_int == cd:
                override = TOTAL_FUEL_OVERRIDES.get(os.path.basename(path))
                total, grav, drag = compute_fuel_breakdown(path, override)
                print(row_str([f"KSP {label}", f"{total:.1f}", f"{grav:.1f}", f"{drag:.1f}"]))

        for cd_int, label, path in py_files:
            if cd_int == cd:
                override = TOTAL_FUEL_OVERRIDES.get(os.path.basename(path))
                total, grav, drag = compute_fuel_breakdown(path, override)
                print(row_str([f"Python {label}", f"{total:.1f}", f"{grav:.1f}", f"{drag:.1f}"]))

        print()


if __name__ == "__main__":
    main()
