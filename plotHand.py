import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from sklearn.linear_model import LinearRegression
import os
import sys

# Force UTF-8 output so Windows cp1252 terminals do not choke on Unicode
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def get_calibration_model(filepath):
    """Loads calibration data and returns a linear regression model."""
    if not os.path.exists(filepath):
        print(f" [!] Calibration file {filepath} not found.")
        return None
    try:
        df_cal = pd.read_csv(filepath)
        y_col = 'Weight' if 'Weight' in df_cal.columns else 'Force'
        return LinearRegression().fit(df_cal[['Reading']].values, df_cal[y_col].values)
    except Exception as e:
        print(f" [!] Error loading calibration {filepath}: {e}")
        return None

def process_all_files():
    print("--- Plotting Recently Synced Hand Data ---")

    # Load calibration model only for the SINGLE hand sensor
    calib_single = get_calibration_model('Book 21(Sheet1).csv')

    if not os.path.exists("synced_ports.txt"):
        print(" [!] 'synced_ports.txt' not found.")
        return

    with open("synced_ports.txt", "r") as f:
        synced_ports = [line.strip() for line in f if line.strip()]

    # ── Plot the SINGLE file(s) ───────────────────────────────────────────────────
    for port in synced_ports:
        safe_port = port.replace("/", "_").replace("\\", "_").replace(":", "")
        synced_csv = f"synced_{safe_port}_data.csv"
        
        if os.path.exists(synced_csv):
            try:
                df = pd.read_csv(synced_csv)
                
                # Identify SINGLE vs MULTI by column count
                # If it has more than 5 columns, it's MULTI. Skip it.
                if len(df.columns) > 5:
                    print(f"Skipping {synced_csv} (Detected as MULTI sensor)")
                    continue
                
                print(f"Processing {synced_csv} [SINGLE]...")

                t_col = 'SYNC_TIME_SEC' if 'SYNC_TIME_SEC' in df.columns else df.columns[0]

                if 'Reading' not in df.columns:
                    print(f" [!] 'Reading' column not found in {synced_csv}. Skipping.")
                    continue

                df['Raw_Val'] = pd.to_numeric(df['Reading'], errors='coerce')
                df = df.dropna(subset=['Raw_Val', t_col])

                # Apply calibration model
                if calib_single:
                    df['Force'] = calib_single.predict(df[['Raw_Val']].values)
                    df['Relative_Force'] = df['Force'] - df['Force'].iloc[0]
                else:
                    df['Relative_Force'] = df['Raw_Val'] - df['Raw_Val'].iloc[0]

                df['Rel_Sec'] = df[t_col].astype(float)

                plt.figure(figsize=(12, 6))
                plt.plot(df['Rel_Sec'], df['Relative_Force'], color='red', linewidth=2)
                plt.title('Synced Force Data: Closed Hand (Single-Sensor)')
                plt.xlabel('Time (Seconds)')
                plt.ylabel('Force (lbs) [Relative]')
                plt.grid(True, linestyle='--', alpha=0.7)

                output_png = f"{safe_port}_data.png"
                plt.savefig(output_png)
                plt.close()
                print(f" [+] Saved plot -> {output_png}")

            except Exception as e:
                print(f" [!] Error processing {synced_csv}: {e}")

if __name__ == "__main__":
    process_all_files()