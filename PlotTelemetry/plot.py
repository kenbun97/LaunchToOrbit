import sys
import csv
import matplotlib.pyplot as plt

time = []
values = {}

if(len(sys.argv) < 3):
    print("Usage: python plot.py <csv_file> <column_name>")
    sys.exit(1)

fileName = sys.argv[1]
cols = sys.argv[2:]
num_cols = len(cols)

# 1. Open and read the CSV file
with open("../logs/" + fileName, mode='r', newline='', encoding='utf-8') as file:
  reader = csv.DictReader(file)  # Reads rows as dictionaries using headers
  for row in reader:
    # Convert string values to float/int before plotting
    time.append(float(row["MET"]))
    for col in cols:
        if col not in values:
            values[col] = []
        values[col].append(float(row[col]))

# Open Simualted Telemetry CSV file and read the data
with open("../logs/simulated_telemetry.csv", mode='r', newline='', encoding='utf-8') as file:
    reader = csv.DictReader(file)  # Reads rows as dictionaries using headers
    for row in reader:
        # Convert string values to float/int before plotting
        time.append(float(row["time_elapsed"]))
        for col in cols:
            if col not in values:
                values[col] = []
            values[col].append(float(row[col]))

# 2. Plot the extracted list
fig, axs = plt.subplots(num_cols, 1, figsize=(10, 5 * num_cols), sharex=True)
for i, col in enumerate(cols):
    axs[i].set_title(f"{col}")
    axs[i].plot(time, values[col], label=col)
    axs[i].set_ylabel(col)
plt.xlabel('Time')
plt.grid(True)
plt.show()