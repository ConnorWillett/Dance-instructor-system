"""
forceAnalysis.py

Reads the synced hand MULTI-sensor CSV (open hand) and computes:
  - F_connection  : load-cell force (lbs) — positive = compression, negative = tension
  - F_vertical    : FSR1 + FSR2 (lbs), calibrated per sensor
  - F_lateral     : FSR3 + FSR4 (lbs), calibrated per sensor
  - F_global[x,y,z]: forces rotated into global frame via quaternion integration

Output: output_forces.csv, force_plot_connection.png
"""

import sys
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ── Input file resolution ─────────────────────────────────────────────────────
if len(sys.argv) > 1:
    input_file = sys.argv[1]
    if not os.path.exists(input_file):
        print(f"[forceAnalysis] ERROR: Specified file '{input_file}' not found.")
        sys.exit(1)
    print(f"[forceAnalysis] Reading file passed by caller: {input_file}")
else:
    input_file = None
    if os.path.exists("synced_ports.txt"):
        with open("synced_ports.txt", "r") as f:
            ports = [line.strip() for line in f if line.strip()]
        
        # Check all synced ports to find the MULTI sensor (the one with >5 columns)
        for port in ports:
            safe = port.replace("/", "_").replace("\\", "_").replace(":", "")
            candidate = f"synced_{safe}_data.csv"
            if os.path.exists(candidate):
                with open(candidate, 'r') as check_file:
                    header = check_file.readline()
                    if header.count(',') > 5:  # Multi sensor has many commas
                        input_file = candidate
                        break

    if input_file is None:
        print("[forceAnalysis] No MULTI input file found. Skipping force analysis.")
        sys.exit(0)

    print(f"[forceAnalysis] Auto-detected MULTI file: {input_file}")

# ── Load ──────────────────────────────────────────────────────────────────────
data = pd.read_csv(input_file)
print(f"[forceAnalysis] Columns found ({len(data.columns)}): {data.columns.tolist()}")

N = len(data)

# ── Time ──────────────────────────────────────────────────────────────────────
if 'SYNC_TIME_SEC' in data.columns:
    time = data['SYNC_TIME_SEC'].values.astype(float)
else:
    raw_t = data.iloc[:, 0].values.astype(float)
    time  = raw_t - raw_t[0]

# ── Helper: safely get column by name, then position, else zeros ──────────────
def get_col_safe(df, name, pos):
    if name in df.columns:
        return pd.to_numeric(df[name], errors='coerce').fillna(0.0).values.astype(float)
    offset = 1 if 'SYNC_TIME_SEC' in df.columns else 0
    actual_pos = pos + offset
    if actual_pos < len(df.columns):
        return pd.to_numeric(df.iloc[:, actual_pos], errors='coerce').fillna(0.0).values.astype(float)
    print(f"[forceAnalysis] Column '{name}' not found at pos {pos} — using zeros.")
    return np.zeros(N)

# ── Read raw sensor channels (Matched to provided layout) ─────────────────────
# Raw Indices: 0:Logger, 1:Device, 2:Reading, 3:FSR1(Up), 4:FSR2(Down), 5:FSR3(Left), 6:FSR4(Right)
lc_raw    = get_col_safe(data, 'Reading', 2)
fsr1_raw  = get_col_safe(data, 'Col_3',   3) # Up
fsr2_raw  = get_col_safe(data, 'Col_4',   4) # Down
fsr3_raw  = get_col_safe(data, 'Col_5',   5) # Left
fsr4_raw  = get_col_safe(data, 'Col_6',   6) # Right

# Assuming Accel takes 7, 8, 9, Gyro starts at 10
gyroX_raw = get_col_safe(data, 'Col_10', 10)
gyroY_raw = get_col_safe(data, 'Col_11', 11)
gyroZ_raw = get_col_safe(data, 'Col_12', 12)

has_imu = np.any(gyroX_raw != 0) or np.any(gyroY_raw != 0)
print(f"[forceAnalysis] IMU data {'found — using quaternion integration' if has_imu else 'not found — using identity orientation'}.")

# ── Load cell calibration (multi open-hand) ───────────────────────────────────
LC_SLOPE     =  5.1355e-6   # lbs per ADU
LC_INTERCEPT = -1.7163      # lbs

F_connection = LC_SLOPE * lc_raw + LC_INTERCEPT

# ── Per-sensor FSR calibration (hand multi-sensor, measured) ─────────────────
FSR1_SLOPE  = 0.002221
FSR2_SLOPE  = 0.001384
FSR3_SLOPE  = 0.001519
FSR4_SLOPE  = 0.001832
FSR4_ZERO   = 350.0          # ADU reading at 0 lbs for FSR4

F1 = FSR1_SLOPE * fsr1_raw
F2 = FSR2_SLOPE * fsr2_raw
F3 = FSR3_SLOPE * fsr3_raw
F4 = np.maximum(0.0, FSR4_SLOPE * (fsr4_raw - FSR4_ZERO))

F_vertical = F1 + F2    # heel/toe pair (Up/Down)
F_lateral  = F3 + F4    # medial/lateral pair (Left/Right)

# ── IMU scaling — MPU6050 standard ───────────────────────────────────────────
gx = np.deg2rad(gyroX_raw / 131.0)
gy = np.deg2rad(gyroY_raw / 131.0)
gz = np.deg2rad(gyroZ_raw / 131.0)

dt = float(np.mean(np.diff(time))) if N > 1 else 1.0 / 30.0

# ── Quaternion orientation integration ───────────────────────────────────────
q = np.zeros((N, 4))
q[0] = [1.0, 0.0, 0.0, 0.0]

for i in range(1, N):
    q_prev = q[i - 1]
    wx, wy, wz = gx[i], gy[i], gz[i]
    Omega = np.array([
        [ 0,  -wx, -wy, -wz],
        [ wx,   0,  wz, -wy],
        [ wy, -wz,   0,  wx],
        [ wz,  wy, -wx,   0]
    ])
    q_new = q_prev + 0.5 * (Omega @ q_prev) * dt
    norm = np.linalg.norm(q_new)
    q[i] = q_new / norm if norm > 0 else q_prev

# ── Rotate local forces to global frame ──────────────────────────────────────
F_local  = np.column_stack([F_connection, F_vertical, F_lateral])
F_global = np.zeros((N, 3))

for i in range(N):
    qw, qx, qy, qz = q[i]
    R = np.array([
        [1 - 2*qy**2 - 2*qz**2,   2*(qx*qy - qz*qw),       2*(qx*qz + qy*qw)    ],
        [2*(qx*qy + qz*qw),        1 - 2*qx**2 - 2*qz**2,   2*(qy*qz - qx*qw)    ],
        [2*(qx*qz - qy*qw),        2*(qy*qz + qx*qw),        1 - 2*qx**2 - 2*qy**2]
    ])
    F_global[i] = R @ F_local[i]

# ── Save output ───────────────────────────────────────────────────────────────
output = pd.DataFrame({
    'SYNC_TIME_SEC': time,
    'F_connection':  F_connection,
    'F_vertical':    F_vertical,
    'F_lateral':     F_lateral,
    'Fx_global':     F_global[:, 0],
    'Fy_global':     F_global[:, 1],
    'Fz_global':     F_global[:, 2],
})
output.to_csv('output_forces.csv', index=False)
print('[forceAnalysis] Done — output saved to output_forces.csv')

# ── Plot: Screen 2 — Connection force ────────────────────────────────────────
fig2, ax2 = plt.subplots(1, 1, figsize=(10, 4))

ax2.plot(time, F_connection, linewidth=1.5, color='steelblue')
ax2.axhline(0, color='gray', linewidth=0.8, linestyle='--')
ax2.set_ylabel('F_connection (lbs)\n+ compression  − tension')
ax2.set_xlabel('Time (s)')
ax2.set_title('Hand Connection Force (Multi-Sensor, Calibrated)')
ax2.grid(True)

fig2.tight_layout()
fig2.savefig('force_plot_connection.png', dpi=150)
print('[forceAnalysis] Saved force_plot_connection.png')
plt.close(fig2)

# ── Plot: Screen 3 — Vertical and Lateral forces ──────────────────────────────
fig3, axes3 = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

axes3[0].plot(time, F_vertical, linewidth=1.5, color='seagreen')
axes3[0].set_ylabel('F_lateral (lbs)\nFSR1 + FSR2')
axes3[0].grid(True)

axes3[1].plot(time, F_lateral, linewidth=1.5, color='tomato')
axes3[1].set_ylabel('F_vertical (lbs)\nFSR3 + FSR4')
axes3[1].set_xlabel('Time (s)')
axes3[1].grid(True)

fig3.tight_layout()
fig3.savefig('force_plot_vertical_lateral.png', dpi=150)
print('[forceAnalysis] Saved force_plot_vertical_lateral.png')
plt.close(fig3)

if __name__ == "__main__":
    pass  # removed plt.show() so it doesn't pause your automated pipeline