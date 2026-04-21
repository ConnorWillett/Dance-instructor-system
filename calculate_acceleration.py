import pandas as pd
import numpy as np
from scipy.signal import savgol_filter
import os

def get_time_column(df):
    """Detects the time column used in the synced output."""
    candidates = ['SYNC_TIME_SEC', 'TIME_SEC', 't_sec', 'FRAME']
    for c in candidates:
        if c in df.columns:
            return c
    raise ValueError(f"Could not find a time or frame column. Columns: {df.columns.tolist()}")

def calculate_mocap_kinematics(input_file, output_file):
    """
    Calculates smoothed velocity and acceleration for synced mocap data.
    """
    if not os.path.exists(input_file):
        print(f"Error: {input_file} not found.")
        return

    # 1. Load the dataset
    print(f"Reading {input_file}...")
    df = pd.read_csv(input_file)
    
    # 2. Preparation
    time_col = get_time_column(df)
    
    # Sort for continuity: Person -> Joint -> Time
    # Note: 'TYPE' is included in sorting to keep 'COM' and 'JOINT' separate
    sort_cols = ['PERSON', 'TYPE', 'JOINT', time_col]
    df = df.sort_values(by=[c for c in sort_cols if c in df.columns]).reset_index(drop=True)

    # Determine dt (delta time) dynamically from the first few rows
    if time_col != 'FRAME':
        # Calculate average dt from the time column
        dt = df[time_col].diff().median()
    else:
        # Fallback to 30fps if only frame numbers exist
        dt = 1.0 / 30.0
    
    print(f"Detected time step (dt): {dt:.4f}s")

    # --- Savitzky-Golay Parameters ---
    WINDOW = 11 
    POLY = 3

    # 3. Smooth Positions & Calculate Velocity
    print(f"Smoothing positions and calculating velocity...")
    
    group_cols = ['PERSON', 'JOINT']
    if 'TYPE' in df.columns:
        group_cols.insert(1, 'TYPE')

    for col in ['X', 'Y', 'Z']:
        # Apply filter to each joint's timeline individually
        df[col] = df.groupby(group_cols)[col].transform(
            lambda x: savgol_filter(x, window_length=WINDOW, polyorder=POLY) if len(x) > WINDOW else x
        )

    # Calculate Velocity (units/s)
    df['VX'] = df.groupby(group_cols)['X'].diff() / dt
    df['VY'] = df.groupby(group_cols)['Y'].diff() / dt
    df['VZ'] = df.groupby(group_cols)['Z'].diff() / dt

    # 4. Smooth Velocity & Calculate Acceleration
    print("Smoothing velocity and calculating acceleration...")
    
    for v_col in ['VX', 'VY', 'VZ']:
        # Use bfill() to handle the NaN created by diff() instead of filling with 0
        df[v_col] = df.groupby(group_cols)[v_col].transform(
            lambda x: savgol_filter(x.bfill(), window_length=WINDOW, polyorder=POLY) if len(x) > WINDOW else x
        )

    # Calculate Acceleration (units/s^2)
    df['AX'] = df.groupby(group_cols)['VX'].diff() / dt
    df['AY'] = df.groupby(group_cols)['VY'].diff() / dt
    df['AZ'] = df.groupby(group_cols)['VZ'].diff() / dt

    # 5. Final Smoothing for Acceleration
    print("Finalizing acceleration smoothing...")
    for a_col in ['AX', 'AY', 'AZ']:
        df[a_col] = df.groupby(group_cols)[a_col].transform(
            lambda x: savgol_filter(x.bfill(), window_length=WINDOW, polyorder=POLY) if len(x) > WINDOW else x
        )

    # 6. Cleanup & Save
    df = df.fillna(0.0)
    
    # Re-sort to original temporal order for viewing
    df = df.sort_values(by=[time_col, 'PERSON', 'JOINT']).reset_index(drop=True)
    
    df.to_csv(output_file, index=False)
    print(f"Success! Smoothed kinematics saved to: {output_file}")

if __name__ == "__main__":
    # Use the synced filename from the interpolation step
    INPUT_FILENAME = 'synced_pose_3d_output.csv'
    OUTPUT_FILENAME = 'processed_kinematics.csv'
    
    calculate_mocap_kinematics(INPUT_FILENAME, OUTPUT_FILENAME)