import pandas as pd
import numpy as np
import sys
import os

# Force UTF-8 output so Windows cp1252 terminals do not choke on Unicode
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def get_time_column(df):
    candidates = ['SYNC_TIME_SEC', 'TIME_SEC', 'Logger_Time', 'Time', 'Device_Time', 'WALL_TIME']
    for c in candidates:
        if c in df.columns:
            return c
    raise ValueError(f"Could not find a time column. Available columns: {df.columns.tolist()}")


def load_robust_csv(path):
    with open(path, 'r') as f:
        header_line = f.readline().strip().split(',')

    data_peek = pd.read_csv(path, skiprows=1, header=None, nrows=5, skipinitialspace=True)
    num_data_cols = data_peek.shape[1]

    if num_data_cols > len(header_line):
        extra_names = [f"Col_{i}" for i in range(len(header_line), num_data_cols)]
        full_header = header_line + extra_names
        return pd.read_csv(path, skiprows=1, names=full_header,
                           skipinitialspace=True, on_bad_lines='skip')
    else:
        return pd.read_csv(path, skipinitialspace=True, on_bad_lines='skip')


def parse_to_seconds(df, col):
    first_val = str(df[col].iloc[0])
    if ':' in first_val:
        td = pd.to_timedelta(df[col].astype(str).str.strip())
        secs = td.dt.total_seconds()
    else:
        secs = df[col].astype(float)
    return secs - secs.min()


def interpolate_to_grid(df, target_times):
    """
    Interpolates a WIDE-format (one row per timestamp) dataframe onto the
    target 30 Hz grid. Numeric columns use linear interpolation; string/
    categorical columns use forward-fill.
    """
    # Deduplicate: average numerics, keep first of anything else
    agg_dict = {
        col: ('mean' if pd.api.types.is_numeric_dtype(df[col]) else 'first')
        for col in df.columns if col != 't_sec'
    }
    grouped = df.groupby('t_sec').agg(agg_dict)

    # Expand index to include the target grid, interpolate, then snap back
    combined_index = grouped.index.union(target_times).unique().sort_values()
    expanded = grouped.reindex(combined_index)

    num_cols = [c for c in grouped.columns if pd.api.types.is_numeric_dtype(grouped[c])]
    expanded[num_cols] = expanded[num_cols].interpolate(method='index')

    obj_cols = [c for c in grouped.columns if not pd.api.types.is_numeric_dtype(grouped[c])]
    if obj_cols:
        expanded[obj_cols] = expanded[obj_cols].ffill().bfill()

    final = expanded.loc[target_times].copy()
    final.insert(0, 'SYNC_TIME_SEC', target_times)
    return final


def interpolate_mocap_long(df, target_times):
    """
    Interpolates a LONG-format mocap dataframe (multiple rows per timestamp,
    one per joint/type) onto the 30 Hz grid.

    The dataframe must have a 't_sec' column plus whatever identity columns
    distinguish rows within a single timestamp (TYPE, PERSON, JOINT, etc.).
    Each unique combination of those identity columns is treated as an
    independent time-series that gets interpolated separately, then the
    results are stacked back into long format.
    """
    # Identify which columns carry the per-row identity
    # (everything that is NOT numeric and NOT t_sec, plus integer id cols like FRAME/JOINT)
    identity_cols = ['TYPE', 'PERSON', 'JOINT']
    identity_cols = [c for c in identity_cols if c in df.columns]

    if not identity_cols:
        # Fall back to the wide-format path if no identity columns exist
        return interpolate_to_grid(df, target_times)

    print(f"  Long-format mocap detected: {df.groupby(identity_cols).ngroups} unique tracks "
          f"({', '.join(identity_cols)})")

    all_tracks = []

    for key, group in df.groupby(identity_cols, sort=False):
        # Build a clean series for this single joint/type
        g = group.set_index('t_sec').sort_index()

        # Deduplicate timestamps within this track
        g = g[~g.index.duplicated(keep='first')]

        # Numeric value columns for this track
        num_cols = [c for c in g.columns
                    if c not in identity_cols
                    and pd.api.types.is_numeric_dtype(g[c])]
        obj_cols = [c for c in g.columns
                    if c not in identity_cols
                    and not pd.api.types.is_numeric_dtype(g[c])]

        # Expand to a unified index, interpolate, snap to grid
        combined_index = g.index.union(target_times).unique().sort_values()
        expanded = g.reindex(combined_index)
        expanded[num_cols] = expanded[num_cols].interpolate(method='index')
        if obj_cols:
            expanded[obj_cols] = expanded[obj_cols].ffill().bfill()

        track_final = expanded.loc[target_times].copy()
        track_final.insert(0, 'SYNC_TIME_SEC', target_times)

        # Re-attach identity values (they may have been lost if the column was object type)
        if isinstance(key, tuple):
            for col, val in zip(identity_cols, key):
                track_final[col] = val
        else:
            track_final[identity_cols[0]] = key

        all_tracks.append(track_final)

    # Stack all tracks back into long format, sorted by time then original joint order
    result = pd.concat(all_tracks, ignore_index=True)
    result = result.sort_values(['SYNC_TIME_SEC'] + identity_cols).reset_index(drop=True)

    # Restore original column order (SYNC_TIME_SEC first, then the rest)
    original_cols = [c for c in df.columns if c != 't_sec']
    final_cols = ['SYNC_TIME_SEC'] + [c for c in original_cols if c not in ['SYNC_TIME_SEC']]
    result = result[[c for c in final_cols if c in result.columns]]

    return result


def is_long_format_mocap(df):
    """
    Returns True if the dataframe looks like long-format mocap data
    (i.e. it has JOINT/TYPE columns, meaning multiple rows share the same timestamp).
    """
    return 'JOINT' in df.columns or 'TYPE' in df.columns


def main():
    if len(sys.argv) < 2:
        print("Usage: python linearInterpit.py <mocap_file> <sensor_file1> ...")
        sys.exit(1)

    mocap_path = sys.argv[1]
    sensor_paths = sys.argv[2:]

    # ── 1. Load MoCap ──────────────────────────────────────────────────────────
    mocap_df = load_robust_csv(mocap_path)
    mocap_t_col = get_time_column(mocap_df)
    mocap_df['t_sec'] = parse_to_seconds(mocap_df, mocap_t_col)
    # Use per-frame time (not per-row) for duration
    mocap_duration = mocap_df['t_sec'].max()

    # ── 2. Load Sensors ────────────────────────────────────────────────────────
    sensor_data = []
    max_sensor_duration = 0.0
    for path in sensor_paths:
        df = load_robust_csv(path)
        t_col = get_time_column(df)
        df['t_sec'] = parse_to_seconds(df, t_col)
        max_sensor_duration = max(max_sensor_duration, df['t_sec'].max())
        sensor_data.append({'path': path, 'df': df, 't_col': t_col})

    # ── 3. Master 30 Hz grid ───────────────────────────────────────────────────
    final_duration = min(mocap_duration, max_sensor_duration)
    target_times = np.arange(0, final_duration, 1 / 30.0)
    print(f"Generating clean 30Hz grid: {len(target_times)} frames "
          f"({final_duration:.2f}s).")

    # ── 4. Trim MoCap start if it's longer than sensor data ───────────────────
    cut_offset = max(0.0, mocap_duration - max_sensor_duration)
    mocap_df['t_sec'] = mocap_df['t_sec'] - cut_offset

    # Save the video trim offset so the UI can seek past the un-synced lead-in
    with open("sync_offset.txt", "w") as _f:
        _f.write(f"{cut_offset:.6f}\n")
    print(f"  Sync offset: {cut_offset:.3f}s  (saved to sync_offset.txt)")

    # ── 5. Interpolate MoCap ───────────────────────────────────────────────────
    print("Standardizing MoCap to 30Hz...")
    if is_long_format_mocap(mocap_df):
        mocap_synced = interpolate_mocap_long(mocap_df, target_times)
    else:
        mocap_synced = interpolate_to_grid(mocap_df, target_times)

    mocap_out = "synced_" + os.path.basename(mocap_path)
    mocap_synced.to_csv(mocap_out, index=False)
    print(f"  Saved {mocap_out}  ({len(mocap_synced)} rows, "
          f"{mocap_synced['SYNC_TIME_SEC'].nunique()} unique timestamps)")

    # ── 6. Interpolate Sensors ─────────────────────────────────────────────────
    for item in sensor_data:
        name = os.path.basename(item['path'])
        print(f"Upsampling {name} to 30Hz...")
        synced_df = interpolate_to_grid(item['df'], target_times)
        out_name = "synced_" + name
        synced_df.to_csv(out_name, index=False)
        print(f"  Saved {out_name}  ({len(synced_df)} rows)")

    print("\nSuccess: All files upsampled and synced to a fixed 30Hz grid.")


if __name__ == "__main__":
    main()