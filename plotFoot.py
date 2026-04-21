import pandas as pd
import cv2
import numpy as np
import os

# Height of the highlighted band as a fraction of the full image (0–1 scale)
BAND_HEIGHT_FRAC = 0.05   # 5% of image height — tweak as desired

# COP display range — values outside this are clamped to the screen edges.
# Set COP_MIN to the lowest realistic value so the band starts at the top.
COP_MIN = 0.1   # maps to top of image
COP_MAX = 1.0   # maps to bottom of image


def create_foot_overlay(csv_file, background_img_path, output_video, side='left'):
    if not os.path.exists(csv_file):
        print(f"CSV '{csv_file}' not found.")
        return
    if not os.path.exists(background_img_path):
        print(f"Background image '{background_img_path}' not found.")
        return

    bg_frame = cv2.imread(background_img_path)
    if bg_frame is None:
        print(f"Could not read image '{background_img_path}'.")
        return

    img_height, img_width, _ = bg_frame.shape

    df = pd.read_csv(csv_file)

    required_cols = {'Time', 'COP'}
    missing = required_cols - set(df.columns)
    if missing:
        print(f"Missing columns {missing} in {csv_file}. Found: {list(df.columns)}")
        return

    if df.empty:
        print(f"No data rows in {csv_file}.")
        return

    # ── Timing ───────────────────────────────────────────────────────────────
    times = df['Time'].astype(float).values
    total_duration = times[-1] - times[0]

    if total_duration <= 0 or len(times) < 2:
        fps = 30.0
    else:
        fps = (len(times) - 1) / total_duration

    fps = float(np.clip(fps, 1.0, 120.0))

    band_half_px = int((BAND_HEIGHT_FRAC / 2.0) * img_height)

    # ── Video writer ──────────────────────────────────────────────────────────
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_video, fourcc, fps, (img_width, img_height))

    label_side = "LEFT" if side == 'left' else "RIGHT"

    for _, row in df.iterrows():
        frame = bg_frame.copy()

        # Scale COP so COP_MIN → top of screen, COP_MAX → bottom.
        cop = float(row['COP'])
        cop = max(COP_MIN, min(cop, COP_MAX))  # clamp to display range
        frac = (cop - COP_MIN) / (COP_MAX - COP_MIN)

        center_px = int(frac * img_height)

        y1 = max(0, center_px - band_half_px)
        y2 = min(img_height, center_px + band_half_px)

        # ── Semi-transparent blue horizontal band ─────────────────────────────
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, y1), (img_width, y2), (255, 80, 0), -1)
        cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)

        # Border lines
        cv2.line(frame, (0, y1), (img_width, y1), (0, 0, 0), 1)
        cv2.line(frame, (0, y2), (img_width, y2), (0, 0, 0), 1)

        # ── Overlay text ──────────────────────────────────────────────────────
        time_val = float(row['Time'])

        cv2.putText(frame,
                    f"{label_side}  COP = {cop:.3f}",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 3)
        cv2.putText(frame,
                    f"{label_side}  COP = {cop:.3f}",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 1)

        cv2.putText(frame,
                    f"t = {time_val:.3f} s",
                    (10, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 3)
        cv2.putText(frame,
                    f"t = {time_val:.3f} s",
                    (10, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1)

        out.write(frame)

    out.release()
    print(f"Created video: {output_video}  ({len(df)} frames @ {fps:.1f} fps)")


if __name__ == "__main__":
    create_foot_overlay('cop_left_foot.csv',  'footOutlinLeft.jpg',  'left_foot_vis.mp4',  'left')
    create_foot_overlay('cop_right_foot.csv', 'footOutlinRight.jpg', 'right_foot_vis.mp4', 'right')