"""
buildDataset.py  <person_idx> <mode> <lead_idx>

Merges all synced data into a single wide CSV — one row per 30Hz frame.

Arguments
---------
person_idx  : integer index of the person to analyse (0 or 1)
mode        : "lead" or "follow"
lead_idx    : integer index of the lead dancer (used in follow mode to pull
              the lead's right-arm joints into the dataset)

Columns produced
----------------
SYNC_TIME_SEC
FRAME

-- Per joint of the target person (joints 0-32) --
J{n}_X  J{n}_Y  J{n}_Z          <- 3-D position
J{n}_AX J{n}_AY J{n}_AZ         <- acceleration

-- Centre of mass (joint id 99) --
COM_X  COM_Y  COM_Z
COM_AX COM_AY COM_AZ

-- Lead right-arm joints (follow mode only, JOINT_ID 200/201/202) --
LEAD_RIGHT_SHOULDER (joint 12)  -> JOINT_ID = 200
LEAD_RIGHT_ELBOW    (joint 14)  -> JOINT_ID = 201
LEAD_RIGHT_WRIST    (joint 16)  -> JOINT_ID = 202

-- Hand sensors --
  JOINT_ID=101  HAND_SINGLE_FORCE  (closed hand, calibrated lbs)

-- Foot COP --
  JOINT_ID=102  LEFT_COPx  LEFT_COPy
  JOINT_ID=103  RIGHT_COPx RIGHT_COPy

-- Connection Forces (from forceAnalysis.py / output_forces.csv) --
  JOINT_ID=104  F_connection  F_vertical  F_lateral
                Fx_global  Fy_global  Fz_global

Output
------
final_dataset.csv
"""

import sys
import os
import pandas as pd
import numpy as np
from sklearn.linear_model import LinearRegression

# ── UTF-8 stdout so Windows cp1252 terminals don't choke ──────────────────────
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# MediaPipe joint indices for the lead's right arm and full hand
LEAD_RIGHT_ARM_JOINTS = {
    12: 200,   # RIGHT_SHOULDER
    14: 201,   # RIGHT_ELBOW
    16: 202,   # RIGHT_WRIST
    18: 203,   # RIGHT_PINKY
    20: 204,   # RIGHT_INDEX
    22: 205,   # RIGHT_THUMB
}

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def load_csv_safe(path, label="file"):
    if not os.path.exists(path):
        print(f" [!] {label}: '{path}' not found — skipping.")
        return None
    try:
        df = pd.read_csv(path)
        if df.empty:
            print(f" [!] {label}: '{path}' is empty — skipping.")
            return None
        return df
    except Exception as e:
        print(f" [!] {label}: could not read '{path}': {e}")
        return None


def pivot_kinematics(df, person_idx):
    """
    Filter to one person and return a long-format table.
    Layout: SYNC_TIME_SEC | FRAME | JOINT_TYPE | JOINT_ID | X | Y | Z | AX | AY | AZ
    """
    person_df = df[df['PERSON'] == person_idx].copy()
    if person_df.empty:
        raise ValueError(f"No data found for PERSON={person_idx}. "
                         f"Available persons: {sorted(df['PERSON'].unique())}")

    keep = ['SYNC_TIME_SEC', 'FRAME', 'TYPE', 'JOINT', 'X', 'Y', 'Z', 'AX', 'AY', 'AZ']
    long = person_df[keep].copy()
    long = long.rename(columns={'TYPE': 'JOINT_TYPE', 'JOINT': 'JOINT_ID'})
    long = long.sort_values(['SYNC_TIME_SEC', 'JOINT_ID']).reset_index(drop=True)
    return long


def extract_lead_right_arm(df, lead_idx):
    """
    Pull the lead dancer's right arm and hand joints from the
    full kinematics dataframe and remap them to the 200+ ID range.
    """
    lead_df = df[df['PERSON'] == lead_idx].copy()
    if lead_df.empty:
        print(f" [!] Lead right arm: no data found for PERSON={lead_idx} — skipping.")
        return None

    arm_rows = []
    # This now iterates through all 6 points defined above
    for mp_joint, new_id in LEAD_RIGHT_ARM_JOINTS.items():
        joint_df = lead_df[lead_df['JOINT'] == mp_joint].copy()
        if joint_df.empty:
            continue
            
        joint_df = joint_df.rename(columns={'TYPE': 'JOINT_TYPE', 'JOINT': 'JOINT_ID'})
        joint_df['JOINT_ID']   = new_id
        joint_df['JOINT_TYPE'] = 'LEAD_RIGHT_ARM_HAND'
        
        keep = ['SYNC_TIME_SEC', 'FRAME', 'JOINT_TYPE', 'JOINT_ID', 'X', 'Y', 'Z', 'AX', 'AY', 'AZ']
        arm_rows.append(joint_df[[c for c in keep if c in joint_df.columns]])

    if not arm_rows:
        return None

    result = pd.concat(arm_rows, ignore_index=True)
    print(f"  Lead right arm & hand joints added: {list(LEAD_RIGHT_ARM_JOINTS.keys())}")
    return result

def get_calibration_model(filepath):
    if not os.path.exists(filepath):
        print(f" [!] Calibration file '{filepath}' not found — will use raw ADC values.")
        return None
    try:
        df_cal = pd.read_csv(filepath)
        y_col = 'Weight' if 'Weight' in df_cal.columns else 'Force'
        model = LinearRegression().fit(df_cal[['Reading']].values, df_cal[y_col].values)
        print(f"  Calibration loaded from '{filepath}' (target column: '{y_col}')")
        return model
    except Exception as e:
        print(f" [!] Error loading calibration '{filepath}': {e}")
        return None


def load_hand_sensors(kin_times, ports_file='synced_ports.txt'):
    """
    Read the synced SINGLE hand-sensor CSV (second port, closed hand).
    Snaps timestamps onto the kinematics grid.
    """
    if not os.path.exists(ports_file):
        print(f" [!] '{ports_file}' not found — hand sensor data will be absent.")
        return None

    with open(ports_file, 'r') as f:
        ports = [line.strip() for line in f if line.strip()]

    if len(ports) < 2:
        print(" [!] synced_ports.txt has fewer than 2 ports — SINGLE sensor not found.")
        return None

    single_port = ports[1]
    safe = single_port.replace('/', '_').replace('\\', '_').replace(':', '')
    path = f"synced_{safe}_data.csv"

    sensor = load_csv_safe(path, label='HAND_SINGLE')
    if sensor is None:
        return None

    if 'Reading' not in sensor.columns:
        print(f" [!] HAND_SINGLE: 'Reading' column missing in '{path}' — skipping.")
        return None

    sensor['Reading'] = pd.to_numeric(sensor['Reading'], errors='coerce')
    sensor = sensor.dropna(subset=['Reading', 'SYNC_TIME_SEC'])

    calib = get_calibration_model('Book 21(Sheet3).csv')
    if calib is not None:
        force_values = calib.predict(sensor[['Reading']].values)
        print("  HAND_SINGLE: calibration applied — column stored as HAND_SINGLE_FORCE (lbs)")
    else:
        force_values = sensor['Reading'].values
        print("  HAND_SINGLE: no calibration — storing raw ADC values as HAND_SINGLE_FORCE")

    hand_df = sensor[['SYNC_TIME_SEC']].copy().reset_index(drop=True)
    hand_df['HAND_SINGLE_FORCE'] = force_values

    # --- NEW: Snap hand timestamps to the kinematics timestamps ---
    kin_ref = pd.DataFrame({'SYNC_TIME_SEC': np.sort(kin_times.unique())})
    hand_sorted = hand_df.sort_values('SYNC_TIME_SEC').reset_index(drop=True)
    
    snapped = pd.merge_asof(
        hand_sorted,
        kin_ref.rename(columns={'SYNC_TIME_SEC': 'SYNC_TIME_SEC_kin'}),
        left_on='SYNC_TIME_SEC',
        right_on='SYNC_TIME_SEC_kin',
        direction='nearest'
    )
    snapped['SYNC_TIME_SEC'] = snapped['SYNC_TIME_SEC_kin']
    snapped = snapped.drop(columns=['SYNC_TIME_SEC_kin'])
    
    return snapped

def load_cop_data(kin_times):
    """
    Load COP data from cop_left_foot.csv and cop_right_foot.csv.
    Snaps timestamps onto the kinematics grid.
    """
    left  = load_csv_safe('cop_left_foot.csv',  label='LEFT_COP')
    right = load_csv_safe('cop_right_foot.csv', label='RIGHT_COP')

    frames = []

    if left is not None:
        left = left.rename(columns={'Time': 'SYNC_TIME_SEC',
                                    'COPx': 'LEFT_COPx',
                                    'COPy': 'LEFT_COPy'})
        frames.append(left[['SYNC_TIME_SEC', 'LEFT_COPx', 'LEFT_COPy']])

    if right is not None:
        right = right.rename(columns={'Time': 'SYNC_TIME_SEC',
                                      'COPx': 'RIGHT_COPx',
                                      'COPy': 'RIGHT_COPy'})
        frames.append(right[['SYNC_TIME_SEC', 'RIGHT_COPx', 'RIGHT_COPy']])

    if not frames:
        return None

    cop_df = frames[0]
    for extra in frames[1:]:
        cop_df = cop_df.merge(extra, on='SYNC_TIME_SEC', how='outer')

    kin_ref = pd.DataFrame({'SYNC_TIME_SEC': np.sort(kin_times.unique())})
    cop_sorted = cop_df.sort_values('SYNC_TIME_SEC').reset_index(drop=True)
    cop_snapped = pd.merge_asof(
        cop_sorted,
        kin_ref.rename(columns={'SYNC_TIME_SEC': 'SYNC_TIME_SEC_kin'}),
        left_on='SYNC_TIME_SEC',
        right_on='SYNC_TIME_SEC_kin',
        direction='nearest'
    )
    cop_snapped['SYNC_TIME_SEC'] = cop_snapped['SYNC_TIME_SEC_kin']
    cop_snapped = cop_snapped.drop(columns=['SYNC_TIME_SEC_kin'])
    return cop_snapped


def load_forces(kin_times):
    """Load output_forces.csv and snap to kinematics grid."""
    df = load_csv_safe('output_forces.csv', label='FORCES')
    if df is None:
        return None

    if 'SYNC_TIME_SEC' not in df.columns:
        df = df.rename(columns={df.columns[0]: 'SYNC_TIME_SEC'})
        df['SYNC_TIME_SEC'] = df['SYNC_TIME_SEC'] - df['SYNC_TIME_SEC'].iloc[0]

    kin_ref   = pd.DataFrame({'SYNC_TIME_SEC': np.sort(kin_times.unique())})
    df_sorted = df.sort_values('SYNC_TIME_SEC').reset_index(drop=True)
    snapped   = pd.merge_asof(
        df_sorted,
        kin_ref.rename(columns={'SYNC_TIME_SEC': 'SYNC_TIME_SEC_kin'}),
        left_on='SYNC_TIME_SEC',
        right_on='SYNC_TIME_SEC_kin',
        direction='nearest'
    )
    snapped['SYNC_TIME_SEC'] = snapped['SYNC_TIME_SEC_kin']
    snapped = snapped.drop(columns=['SYNC_TIME_SEC_kin'])

    force_cols = ['SYNC_TIME_SEC', 'F_connection', 'F_vertical', 'F_lateral',
                  'Fx_global', 'Fy_global', 'Fz_global']
    snapped = snapped[[c for c in force_cols if c in snapped.columns]]
    return snapped


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print("Usage: python Builddataset.py <person_idx> [mode] [lead_idx]")
        print("  mode     : 'lead' or 'follow'  (default: lead)")
        print("  lead_idx : integer index of the lead dancer (required in follow mode)")
        sys.exit(1)

    try:
        person_idx = int(sys.argv[1])
    except ValueError:
        print(f"[ERROR] person_idx must be an integer, got: '{sys.argv[1]}'")
        sys.exit(1)

    mode     = sys.argv[2].lower() if len(sys.argv) > 2 else "lead"
    lead_idx = int(sys.argv[3])    if len(sys.argv) > 3 else person_idx

    if mode not in ("lead", "follow"):
        print(f"[ERROR] mode must be 'lead' or 'follow', got: '{mode}'")
        sys.exit(1)

    kinematics_file = 'processed_kinematics.csv'

    print(f"--- Building Final Dataset (person={person_idx}, mode={mode}, lead={lead_idx}) ---")

    # ── 1. Kinematics ─────────────────────────────────────────────────────────
    print(f"Loading kinematics from '{kinematics_file}'...")
    kin = load_csv_safe(kinematics_file, label='kinematics')
    if kin is None:
        print("[ERROR] Kinematics file is required. Aborting.")
        sys.exit(1)

    print(f"  Pivoting for person {person_idx}...")
    try:
        long = pivot_kinematics(kin, person_idx)
    except ValueError as e:
        print(f"[ERROR] {e}")
        sys.exit(1)

    unique_frames = long['SYNC_TIME_SEC'].nunique()
    print(f"  Long-format mocap: {len(long)} rows "
          f"({unique_frames} frames x {len(long['JOINT_ID'].unique())} joints)")

    mocap_cols = ['SYNC_TIME_SEC', 'FRAME', 'JOINT_TYPE', 'JOINT_ID', 'X', 'Y', 'Z', 'AX', 'AY', 'AZ']
    long = long[mocap_cols]

    frame_map = long.groupby('SYNC_TIME_SEC')['FRAME'].first()

    # ── 2. Lead right-arm joints (follow mode only) ───────────────────────────
    lead_arm_rows = []
    if mode == "follow":
        print(f"Follow mode: extracting lead (person={lead_idx}) right-arm joints...")
        arm_df = extract_lead_right_arm(kin, lead_idx)
        if arm_df is not None:
            lead_arm_rows.append(arm_df)
    else:
        print("Lead mode: no follow data included.")

    # ── 3. Hand sensor — SINGLE only (closed hand) ────────────────────────────
    print("Loading hand sensor data (SINGLE / closed hand only)...")
    hand_df = load_hand_sensors(long['SYNC_TIME_SEC'])
    hand_rows = []

    if hand_df is not None:
        row = hand_df[['SYNC_TIME_SEC', 'HAND_SINGLE_FORCE']].copy()
        row['FRAME']      = row['SYNC_TIME_SEC'].map(frame_map)
        row['JOINT_TYPE'] = 'HAND_SINGLE_FORCE'
        row['JOINT_ID']   = 101
        hand_rows.append(row)
        print("  Hand row: HAND_SINGLE_FORCE (JOINT_ID=101, calibrated lbs)")
    else:
        print("  No SINGLE hand sensor data found.")

    # ── 4. Foot COP ───────────────────────────────────────────────────────────
    print("Loading Centre of Pressure data...")
    cop_df = load_cop_data(long['SYNC_TIME_SEC'])
    foot_rows = []

    if cop_df is not None:
        for label, cop_cols, jid in [
            ('LEFT_FOOT',  ['LEFT_COPx',  'LEFT_COPy'],  102),
            ('RIGHT_FOOT', ['RIGHT_COPx', 'RIGHT_COPy'], 103),
        ]:
            present = [c for c in cop_cols if c in cop_df.columns]
            if not present:
                continue
            row = cop_df[['SYNC_TIME_SEC'] + present].copy()
            row['FRAME']      = row['SYNC_TIME_SEC'].map(frame_map)
            row['JOINT_TYPE'] = label
            row['JOINT_ID']   = jid
            foot_rows.append(row)
            print(f"  {label} COP columns: {present}")
    else:
        print("  No COP data found.")

    # ── 5. Connection forces (JOINT_ID=104) ───────────────────────────────────
    print("Loading connection force data (from forceAnalysis.py output)...")
    forces_df = load_forces(long['SYNC_TIME_SEC'])
    force_rows = []
    if forces_df is not None:
        row = forces_df.copy()
        row['FRAME']      = row['SYNC_TIME_SEC'].map(frame_map)
        row['JOINT_TYPE'] = 'CONNECTION_FORCE'
        row['JOINT_ID']   = 104
        force_rows.append(row)
        print("  CONNECTION_FORCE row added (JOINT_ID=104)")
    else:
        print("  No force data found.")

    # ── 6. Stack and sort ─────────────────────────────────────────────────────
    all_parts = [long]
    all_parts.extend(lead_arm_rows)
    all_parts.extend(hand_rows)
    all_parts.extend(foot_rows)
    all_parts.extend(force_rows)

    result = pd.concat(all_parts, ignore_index=True, sort=False)
    result = result.sort_values(['SYNC_TIME_SEC', 'JOINT_ID']).reset_index(drop=True)

    out_path = 'final_dataset.csv'
    result.to_csv(out_path, index=False)

    n_rows_per_frame = result.groupby('SYNC_TIME_SEC').size().max()
    print(f"\nSuccess! Final dataset saved to '{out_path}'")
    print(f"  Rows   : {len(result)}  (~{n_rows_per_frame} rows per frame)")
    print(f"  Columns: {len(result.columns)}")
    print(f"  Mode   : {mode.upper()}")
    if mode == "follow":
        print(f"  Lead right-arm joints included: JOINT_IDs 200 (shoulder), 201 (elbow), 202 (wrist)")

if __name__ == "__main__":
    main()