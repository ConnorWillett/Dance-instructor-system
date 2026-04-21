print("SCRIPT STARTED - MOTION CAPTURE WITH RELATIVE TIME")

import sys
import os
from pathlib import Path
import cv2
import numpy as np
import math
import csv

from ultralytics import YOLO
import mediapipe as mp

# MediaPipe Setup
try:
    import mediapipe.python.solutions.pose as mp_pose
    import mediapipe.python.solutions.drawing_utils as mp_drawing
except ImportError:
    mp_pose = mp.solutions.pose
    mp_drawing = mp.solutions.drawing_utils

# =====================================================
# One Euro Filter for Smoothing
# =====================================================

class LowPassFilter:
    def __init__(self):
        self.s = None

    def apply(self, x, alpha):
        if self.s is None:
            self.s = x
            return x
        self.s = alpha * x + (1 - alpha) * self.s
        return self.s

class OneEuroFilter:
    def __init__(self, freq, min_cutoff=0.001, beta=0.01, d_cutoff=1.0):
        self.freq = freq
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.x_prev = None
        self.dx_filter = LowPassFilter()
        self.x_filter = LowPassFilter()

    def alpha(self, cutoff):
        te = 1.0 / self.freq
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / te)

    def apply(self, x):
        if self.x_prev is None:
            self.x_prev = x
            return x
        dx = (x - self.x_prev) * self.freq
        self.x_prev = x
        edx = self.dx_filter.apply(dx, self.alpha(self.d_cutoff))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self.x_filter.apply(x, self.alpha(cutoff))

# =====================================================
# Mass Distribution Constants
# =====================================================

HEAD_WEIGHT = 0.08
SHOULDERS_WEIGHT = 0.20
HIPS_WEIGHT = 0.45
ARMS_WEIGHT = 0.10
LEGS_WEIGHT = 0.22
TOTAL_WEIGHT = max(HEAD_WEIGHT + SHOULDERS_WEIGHT + HIPS_WEIGHT + ARMS_WEIGHT + LEGS_WEIGHT, 1e-6)

# =====================================================
# Arguments & Validation
# =====================================================

if len(sys.argv) < 3:
    print("Usage: python mocap_simple.py <video> <target_person_index>")
    sys.exit(1)

video_path = Path(sys.argv[1])
if not video_path.exists():
    print(f"Video not found: {video_path}")
    sys.exit(1)

target_person_idx = int(sys.argv[2])

# =====================================================
# Calculation Helpers
# =====================================================

def compute_center_of_mass(joints):
    lm = mp_pose.PoseLandmark
    try:
        head = joints[lm.NOSE]
        shoulders = np.mean([joints[lm.LEFT_SHOULDER], joints[lm.RIGHT_SHOULDER]], axis=0)
        hips = np.mean([joints[lm.LEFT_HIP], joints[lm.RIGHT_HIP]], axis=0)
        arms = np.mean([joints[lm.LEFT_ELBOW], joints[lm.RIGHT_ELBOW], joints[lm.LEFT_WRIST], joints[lm.RIGHT_WRIST]], axis=0)
        legs = np.mean([joints[lm.LEFT_KNEE], joints[lm.RIGHT_KNEE], joints[lm.LEFT_ANKLE], joints[lm.RIGHT_ANKLE]], axis=0)

        weighted_sum = (
            head * HEAD_WEIGHT + shoulders * SHOULDERS_WEIGHT +
            hips * HIPS_WEIGHT + arms * ARMS_WEIGHT + legs * LEGS_WEIGHT
        )
        return weighted_sum / TOTAL_WEIGHT
    except KeyError:
        return np.array([0.0, 0.0, 0.0])

def compute_com_confidence(landmarks):
    lm = mp_pose.PoseLandmark
    try:
        head_conf = landmarks[lm.NOSE].visibility
        shoulders_conf = np.mean([landmarks[lm.LEFT_SHOULDER].visibility, landmarks[lm.RIGHT_SHOULDER].visibility])
        hips_conf = np.mean([landmarks[lm.LEFT_HIP].visibility, landmarks[lm.RIGHT_HIP].visibility])
        arms_conf = np.mean([landmarks[lm.LEFT_ELBOW].visibility, landmarks[lm.RIGHT_ELBOW].visibility, 
                             landmarks[lm.LEFT_WRIST].visibility, landmarks[lm.RIGHT_WRIST].visibility])
        legs_conf = np.mean([landmarks[lm.LEFT_KNEE].visibility, landmarks[lm.RIGHT_KNEE].visibility, 
                             landmarks[lm.LEFT_ANKLE].visibility, landmarks[lm.RIGHT_ANKLE].visibility])

        weighted_conf = (
            head_conf * HEAD_WEIGHT + shoulders_conf * SHOULDERS_WEIGHT +
            hips_conf * HIPS_WEIGHT + arms_conf * ARMS_WEIGHT + legs_conf * LEGS_WEIGHT
        )
        return weighted_conf / TOTAL_WEIGHT
    except (KeyError, AttributeError):
        return 0.0

# =====================================================
# Model Initialization
# =====================================================

yolo = YOLO("yolov8n.pt")
yolo.fuse()

pose = mp_pose.Pose(
    static_image_mode=False,
    model_complexity=1,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
)

mp_draw = mp.solutions.drawing_utils
landmark_spec = mp_draw.DrawingSpec(color=(0,255,0), thickness=2, circle_radius=2)
connection_spec = mp_draw.DrawingSpec(color=(255,0,0), thickness=2)

# =====================================================
# Video Setup
# =====================================================

cap = cv2.VideoCapture(str(video_path))
fps = cap.get(cv2.CAP_PROP_FPS)
fps = fps if fps > 1 else 30
w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

MAX_PEOPLE = 2
people_filters = {}
for i in range(MAX_PEOPLE):
    people_filters[i] = {}
    for j in range(33):
        people_filters[i][j] = {
            'x': OneEuroFilter(freq=fps, min_cutoff=1.5, beta=0.05),
            'y': OneEuroFilter(freq=fps, min_cutoff=1.5, beta=0.05),
            'z': OneEuroFilter(freq=fps, min_cutoff=1.5, beta=0.05)
        }

out = cv2.VideoWriter("pose_output.mp4", cv2.VideoWriter_fourcc(*"mp4v"), int(fps), (w, h))

csv_file = open("pose_3d_output.csv", "w", newline="")
csv_writer = csv.writer(csv_file)
csv_writer.writerow(["TYPE", "FRAME", "TIME_SEC", "PERSON", "JOINT", "X", "Y", "Z", "CONFIDENCE"])

# =====================================================
# Main Loop
# =====================================================

frame_index = 0

while True:
    ret, frame = cap.read()
    if not ret: break

    # CALCULATE RELATIVE TIME (Starts at 0.0)
    time_sec = frame_index / fps
    time_str = f"{time_sec:.3f}"

    # YOLO Person Detection
    detections = yolo(frame, classes=[0], verbose=False)[0]
    people_coords = []

    if detections.boxes is not None:
        for b in detections.boxes:
            if float(b.conf[0]) < 0.4: continue
            x1, y1, x2, y2 = map(int, b.xyxy[0])
            people_coords.append((x1,y1,x2,y2))

    # Sort by height, take top 2
    people_coords = sorted(people_coords, key=lambda b: (b[3] - b[1]), reverse=True)[:MAX_PEOPLE]

    for pi, (x1, y1, x2, y2) in enumerate(people_coords):
        crop = frame[max(0,y1):min(h,y2), max(0,x1):min(w,x2)]
        if crop.size == 0: continue
        
        rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
        res = pose.process(rgb)

        if not res.pose_landmarks: continue

        joints = {}
        for li, lm in enumerate(res.pose_landmarks.landmark):
            # Apply Smoothing
            smoothed_x = people_filters[pi][li]['x'].apply(lm.x)
            smoothed_y = people_filters[pi][li]['y'].apply(lm.y)
            smoothed_z = people_filters[pi][li]['z'].apply(lm.z)
            
            joints[li] = np.array([smoothed_x, smoothed_y, smoothed_z])
            lm.x, lm.y, lm.z = smoothed_x, smoothed_y, smoothed_z

        # Center of Mass
        com = compute_center_of_mass(joints)
        com_confidence = compute_com_confidence(res.pose_landmarks.landmark)
        
        # Logging
        csv_writer.writerow(["COM", frame_index, time_str, pi, 99, com[0], com[1], com[2], com_confidence])
        for li, lm in enumerate(res.pose_landmarks.landmark):
            conf = lm.visibility if hasattr(lm,"visibility") else 1.0
            csv_writer.writerow(["JOINT", frame_index, time_str, pi, li, lm.x, lm.y, lm.z, conf])

        # Visualization
        mp_draw.draw_landmarks(crop, res.pose_landmarks, mp_pose.POSE_CONNECTIONS, landmark_spec, connection_spec)
        
        # Map normalized COM back to frame coordinates
        com_x = int(com[0] * (x2 - x1)) + x1
        com_y = int(com[1] * (y2 - y1)) + y1
        
        # Only draw target visual aids for the selected target_person_idx
        color = (0, 0, 255) if pi == target_person_idx else (200, 200, 200)
        cv2.circle(frame, (com_x, com_y), 8, color, -1)

        cv2.putText(
            frame, f"P{pi} | Time: {time_str}s", 
            (10, 30 + (pi * 30)), cv2.FONT_HERSHEY_SIMPLEX, 
            0.6, color, 2
        )

        # Restore processed crop to main frame
        frame[max(0,y1):min(h,y2), max(0,x1):min(w,x2)] = crop

    out.write(frame)
    frame_index += 1

cap.release()
out.release()
csv_file.close()
pose.close()

print("DONE - Processing complete.")