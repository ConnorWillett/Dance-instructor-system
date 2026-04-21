import sys
import os
import subprocess
import time
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                               QHBoxLayout, QPushButton, QLabel, QStackedWidget,
                               QFileDialog, QSlider, QLineEdit, QMessageBox, QCheckBox)
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import (QCamera, QMediaCaptureSession, QMediaRecorder,
                                   QMediaFormat, QMediaPlayer, QMediaDevices)
from PySide6.QtMultimediaWidgets import QVideoWidget


class CapturePanel(QWidget):
    def __init__(self, switch_callback, results_page):
        super().__init__()
        self.switch_callback = switch_callback
        self.results_page = results_page

        # --- Process Management ---
        self.hand_process = None
        self.foot_process = None
        self.is_logging = False
        self.venv_py = sys.executable

        layout = QVBoxLayout()

        # --- Header ---
        title = QLabel("Step 1: Capture Video & Scale Data")
        title.setStyleSheet("font-size: 20px; font-weight: bold; color: #2c3e50; margin-bottom: 10px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # --- Camera Viewfinder ---
        self.video_widget = QVideoWidget()
        self.video_widget.setMinimumHeight(350)
        self.video_widget.setStyleSheet("background-color: black; border-radius: 10px;")

        # Prefer a plug-in camera over the built-in webcam.
        available_cameras = QMediaDevices.videoInputs()
        if len(available_cameras) > 1:
            selected_camera = available_cameras[-1]
            self.camera = QCamera(selected_camera)
            print(f"[Camera] Using external camera: {selected_camera.description()}")
        else:
            self.camera = QCamera()
            print("[Camera] No external camera found — using default.")

        self.capture_session = QMediaCaptureSession()
        self.capture_session.setCamera(self.camera)
        self.capture_session.setVideoOutput(self.video_widget)

        self.recorder = QMediaRecorder()
        self.capture_session.setRecorder(self.recorder)
        m_format = QMediaFormat()
        m_format.setFileFormat(QMediaFormat.FileFormat.MPEG4)
        self.recorder.setMediaFormat(m_format)

        self.current_input_path = os.path.abspath("mocap_raw_capture.mp4")
        self.recorder.setOutputLocation(QUrl.fromLocalFile(self.current_input_path))
        self.camera.start()

        self.status_label = QLabel("System Ready.")
        self.status_label.setStyleSheet("color: #7f8c8d; font-style: italic;")

        # --- Height Inputs & Analysis Selection ---
        height_layout = QHBoxLayout()
        self.height1_input = QLineEdit("1.75")
        self.height2_input = QLineEdit("1.60")

        self.chk_analyze_lead = QCheckBox("Analyze Lead")
        self.chk_analyze_follow = QCheckBox("Analyze Follow")

        self.chk_analyze_lead.setChecked(True)
        self.chk_analyze_lead.toggled.connect(lambda checked: self.chk_analyze_follow.setChecked(not checked) if checked else None)
        self.chk_analyze_follow.toggled.connect(lambda checked: self.chk_analyze_lead.setChecked(not checked) if checked else None)

        height_layout.addWidget(QLabel("Lead Height (m):"))
        height_layout.addWidget(self.height1_input)
        height_layout.addWidget(self.chk_analyze_lead)
        height_layout.addSpacing(20)
        height_layout.addWidget(QLabel("Follow Height (m):"))
        height_layout.addWidget(self.height2_input)
        height_layout.addWidget(self.chk_analyze_follow)

        # --- Weight Input ---
        wait_layout = QHBoxLayout()
        wait_layout.addWidget(QLabel("Subject Weight (kg):"))
        self.weight_input = QLineEdit("70")
        self.weight_input.setFixedWidth(60)
        wait_layout.addWidget(self.weight_input)
        wait_layout.addStretch()

        # --- Buttons ---
        controls = QHBoxLayout()

        self.btn_sync = QPushButton("Step 1: Sync Gages")
        self.btn_sync.setStyleSheet("background-color: #3498db; color: white; font-weight: bold;")
        self.btn_sync.clicked.connect(self.run_sync)

        self.btn_record = QPushButton("Step 2: Start Recording & Logging")
        self.btn_record.setMinimumHeight(50)
        self.btn_record.setStyleSheet("font-weight: bold; background-color: #ecf0f1;")
        self.btn_record.clicked.connect(self.toggle_capture)

        controls.addWidget(self.btn_sync)
        controls.addWidget(self.btn_record)

        self.btn_run = QPushButton("Step 3: Run Analysis")
        self.btn_run.setStyleSheet("""
            QPushButton { background-color: #27ae60; color: white; font-weight: bold; padding: 15px; border-radius: 5px; }
            QPushButton:disabled { background-color: #95a5a6; }
        """)
        self.btn_run.clicked.connect(self.run_full_analysis)

        layout.addWidget(title)
        layout.addWidget(self.video_widget)
        layout.addWidget(self.status_label)
        layout.addLayout(height_layout)
        layout.addLayout(wait_layout)
        layout.addLayout(controls)
        layout.addWidget(self.btn_run)
        self.setLayout(layout)

    def run_sync(self):
        self.status_label.setText("Syncing devices... Please wait.")
        self.btn_sync.setEnabled(False)
        QApplication.processEvents()

        try:
            self.status_label.setText("Syncing Hand Sensors (Multi/Single)...")
            QApplication.processEvents()
            subprocess.run([self.venv_py, "sync_hand.py"], check=True)

            self.status_label.setText("Syncing Foot Sensors...")
            QApplication.processEvents()
            subprocess.run([self.venv_py, "synce_foot.py"], check=True)

            self.status_label.setText("Sync complete. Ready to record.")
        except Exception as e:
            QMessageBox.critical(self, "Sync Error", f"Could not sync devices: {e}")
            self.status_label.setText("Sync Failed.")

        self.btn_sync.setEnabled(True)

    def toggle_capture(self):
        if not self.chk_analyze_lead.isChecked() and not self.chk_analyze_follow.isChecked():
            QMessageBox.warning(self, "Selection Required", "Please select Lead or Follow for analysis before recording.")
            return

        if self.is_logging:
            # --- Stop ---
            if self.recorder.recorderState() == QMediaRecorder.RecordingState:
                self.recorder.stop()
            if self.hand_process:
                self.hand_process.terminate()
                self.hand_process = None
            if self.foot_process:
                self.foot_process.terminate()
                self.foot_process = None

            self.is_logging = False
            self.btn_record.setText("Step 2: Start Recording & Logging")
            self.btn_record.setStyleSheet("font-weight: bold; background-color: #ecf0f1;")
            self.status_label.setText("Capture Finished. Files saved.")
        else:
            # --- Start ---
            self.is_logging = True
            self.recorder.record()
            try:
                self.hand_process = subprocess.Popen([self.venv_py, "read_scales.py"])
                self.foot_process = subprocess.Popen([self.venv_py, "read_scales_foot.py"])
                self.status_label.setText("RECORDING & LOGGING ACTIVE...")
                self.btn_record.setText("Stop Capture")
                self.btn_record.setStyleSheet("background-color: #e74c3c; color: white;")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not start logging scripts: {e}")
                self.toggle_capture()

    def run_full_analysis(self):
        try:
            h_lead = float(self.height1_input.text())
            h_follow = float(self.height2_input.text())

            if self.chk_analyze_lead.isChecked():
                target_idx = "1" if h_lead >= h_follow else "0"
            else:
                target_idx = "1" if h_follow >= h_lead else "0"
        except ValueError:
            QMessageBox.warning(self, "Input Error", "Heights must be valid numbers.")
            return

        self.btn_run.setEnabled(False)
        self.btn_run.setText("Processing Data...")
        QApplication.processEvents()

        try:
            # --- STEP 1: Run preMocap.py ---
            self.status_label.setText("Step 1/8: Extracting Pose Data (preMocap.py)...")
            QApplication.processEvents()

            subprocess.run([
                self.venv_py, "preMocap.py",
                self.current_input_path,
                target_idx
            ], check=True)

            # --- STEP 2: Run linearInterpit.py ---
            self.status_label.setText("Step 2/8: Synchronizing Data (linearInterpit.py)...")
            QApplication.processEvents()

            sensor_logs = []

            if os.path.exists("pose_3d_output.csv"):
                sensor_logs.append("pose_3d_output.csv")

            hand_ports = []
            if os.path.exists("synced_ports.txt"):
                with open("synced_ports.txt", "r") as f:
                    hand_ports = [line.strip() for line in f if line.strip()]
                for port in hand_ports:
                    filename = f"{port}_data.csv"
                    if os.path.exists(filename):
                        sensor_logs.append(filename)
                    else:
                        print(f"[!] Warning: Expected file {filename} not found.")

            for f in ["left_foot_data.csv", "right_foot_data.csv"]:
                if os.path.exists(f):
                    sensor_logs.append(f)

            if sensor_logs:
                subprocess.run([self.venv_py, "linearInterpit.py"] + sensor_logs, check=True)
            else:
                print("No sensor logs found to synchronize.")

            # --- STEP 2.5: Force Analysis (uses hand MULTI-sensor: detected by column count) ---
            # NOTE: This block must be at this indentation level (outside the if/else above)
            force_input_file = None
            for port in hand_ports:
                safe = port.replace("/", "_").replace("\\", "_").replace(":", "")
                for candidate in [f"synced_{safe}_data.csv", f"{safe}_data.csv"]:
                    if os.path.exists(candidate):
                        try:
                            with open(candidate, 'r') as _f:
                                _header = _f.readline()
                            if _header.count(',') > 5:   # MULTI sensor has many columns
                                force_input_file = candidate
                                break
                        except Exception:
                            pass
                if force_input_file:
                    break

            if force_input_file:
                self.status_label.setText("Step 2.5/8: Computing Connection Forces (forceAnalysis.py)...")
                QApplication.processEvents()
                subprocess.run([self.venv_py, "forceAnalysis.py", force_input_file], check=True)
            else:
                print("[!] No hand multi-sensor file found — skipping force analysis.")

                # --- STEP 3: Kinematics Analysis ---
            self.status_label.setText("Step 3/8: Calculating Kinematics...")
            QApplication.processEvents()

            subprocess.run([
                self.venv_py, "calculate_acceleration.py",
                "synced_pose_3d_output.csv", "pose_3d_kinematics_final.csv"
            ], check=True)

            # --- STEP 4: Visuals (Hand) ---
            self.status_label.setText("Step 4/8: Plotting Hand Data...")
            QApplication.processEvents()
            subprocess.run([self.venv_py, "plotHand.py"], check=True)

            # --- STEP 5: Compute Centre of Pressure for each foot ---
            # Must run BEFORE plotFoot.py so the CSVs are populated
            self.status_label.setText("Step 5/8: Computing Centre of Pressure (left foot)...")
            QApplication.processEvents()
            subprocess.run([
                "cop_left.exe",
                "synced_left_foot_data.csv",
                "cop_left_foot.csv"
            ], check=True)

            self.status_label.setText("Step 5/8: Computing Centre of Pressure (right foot)...")
            QApplication.processEvents()
            subprocess.run([
                "cop_right.exe",
                "synced_right_foot_data.csv",
                "cop_right_foot.csv"
            ], check=True)

            # --- STEP 6: Visuals (Foot) — runs after COP CSVs are ready ---
            self.status_label.setText("Step 6/8: Generating Foot Visuals...")
            QApplication.processEvents()
            subprocess.run([self.venv_py, "plotFoot.py"], check=True)

            # --- STEP 7: Build Final Dataset ---
            self.status_label.setText("Step 7/8: Building final dataset (buildDataset.py)...")
            QApplication.processEvents()

            # Determine mode and lead index for buildDataset
            if self.chk_analyze_lead.isChecked():
                analysis_mode = "lead"
                lead_idx = target_idx          # analyzing the lead, lead_idx = target
            else:
                analysis_mode = "follow"
                lead_idx = str(1 - int(target_idx))  # lead is the OTHER person

            subprocess.run([
                self.venv_py, "Builddataset.py",
                target_idx,
                analysis_mode,
                lead_idx
            ], check=True)

            # --- STEP 8: COM Trajectory Plots ---
            self.status_label.setText("Step 8/8: Plotting COM Trajectories (COMPloting.py)...")
            QApplication.processEvents()
            subprocess.run([self.venv_py, "COMPloting.py"], check=True)

            # --- Resolve result graph paths ---
            graph_force  = ""
            graph_single = ""
            graph_vl     = ""
            graph_com_xz = ""
            graph_com_yz = ""

            force_plot = "force_plot_connection.png"
            if os.path.exists(force_plot):
                graph_force = os.path.abspath(force_plot)

            vl_plot = "force_plot_vertical_lateral.png"
            if os.path.exists(vl_plot):
                graph_vl = os.path.abspath(vl_plot)

            if os.path.exists("com_plot_xz.png"):
                graph_com_xz = os.path.abspath("com_plot_xz.png")
            if os.path.exists("com_plot_yz.png"):
                graph_com_yz = os.path.abspath("com_plot_yz.png")

            if os.path.exists("synced_ports.txt"):
                with open("synced_ports.txt", "r") as f:
                    ports = [line.strip() for line in f if line.strip()]
                # Find the SINGLE-sensor port by column count (≤5 cols), not by order
                for port in ports:
                    safe_port2 = port.replace("/", "_").replace("\\", "_").replace(":", "")
                    candidate_csv = f"synced_{safe_port2}_data.csv"
                    single_img = f"{safe_port2}_data.png"
                    if os.path.exists(candidate_csv):
                        try:
                            with open(candidate_csv, 'r') as _f:
                                _header = _f.readline()
                            if _header.count(',') <= 5 and os.path.exists(single_img):
                                graph_single = os.path.abspath(single_img)
                                break
                        except Exception:
                            pass

            self.status_label.setText("Analysis Complete.")

            self.results_page.load_results(
                os.path.abspath("pose_output.mp4"),
                graph_force,
                graph_single,
                os.path.abspath("left_foot_vis.mp4"),
                os.path.abspath("right_foot_vis.mp4"),
                graph_vl
            )
            # Push images to page 2 (force detail) and page 3 (COM)
            app_window = self.window()
            if hasattr(app_window, 'page_force_detail'):
                app_window.page_force_detail.load_image(graph_vl)
            if hasattr(app_window, 'page_com'):
                app_window.page_com.load_images(graph_com_xz, graph_com_yz)
            self.switch_callback()

        except Exception as e:
            QMessageBox.critical(self, "Analysis Error", str(e))
            self.status_label.setText("Analysis Failed.")
        finally:
            self.btn_run.setEnabled(True)
            self.btn_run.setText("Step 3: Run Analysis")


class ResultsPanel(QWidget):
    def __init__(self, switch_callback, detail_callback, com_callback):
        super().__init__()
        self.detail_callback = detail_callback
        self.com_callback = com_callback
        layout = QVBoxLayout()
        content_layout = QHBoxLayout()

        # --- LEFT COLUMN ---
        left_col = QVBoxLayout()

        left_col.addWidget(QLabel("<b>Processed Results (Main Video)</b>"))
        self.player_widget = QVideoWidget()
        self.player_widget.setMinimumSize(400, 300)
        self.media_player = QMediaPlayer()
        self.media_player.setVideoOutput(self.player_widget)
        left_col.addWidget(self.player_widget)

        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 0)
        self.position_slider.sliderMoved.connect(self.set_position)
        self.media_player.positionChanged.connect(self.update_position)
        self.media_player.durationChanged.connect(self.update_duration)

        self.btn_play_pause = QPushButton("Play / Pause")
        self.btn_play_pause.clicked.connect(self.toggle_playback)

        left_col.addWidget(self.position_slider)
        left_col.addWidget(self.btn_play_pause)

        left_col.addWidget(QLabel("<b>Closed Hand (Single Sensor)</b>"))
        self.single_label = QLabel("Waiting for Closed Hand Graph...")
        self.single_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.single_label.setStyleSheet("border: 1px solid #bdc3c7;")
        self.single_label.setMinimumHeight(200)
        left_col.addWidget(self.single_label)
        left_col.addStretch()

        # --- RIGHT COLUMN ---
        right_col = QVBoxLayout()

        right_col.addWidget(QLabel("<b>Connection Force (Open Hand)</b>"))
        self.force_label = QLabel("Waiting for Force Graph...")
        self.force_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.force_label.setStyleSheet("border: 1px solid #bdc3c7;")
        self.force_label.setMinimumHeight(200)
        right_col.addWidget(self.force_label)

        right_col.addWidget(QLabel("<b>Foot COP Visualization</b>"))
        feet_layout = QHBoxLayout()

        left_foot_box = QVBoxLayout()
        left_foot_box.addWidget(QLabel("<b>Left Foot COP</b>"))
        self.left_foot_widget = QVideoWidget()
        self.left_foot_widget.setMinimumHeight(200)
        self.left_foot_player = QMediaPlayer()
        self.left_foot_player.setVideoOutput(self.left_foot_widget)
        left_foot_box.addWidget(self.left_foot_widget)

        right_foot_box = QVBoxLayout()
        right_foot_box.addWidget(QLabel("<b>Right Foot COP</b>"))
        self.right_foot_widget = QVideoWidget()
        self.right_foot_widget.setMinimumHeight(200)
        self.right_foot_player = QMediaPlayer()
        self.right_foot_player.setVideoOutput(self.right_foot_widget)
        right_foot_box.addWidget(self.right_foot_widget)

        feet_layout.addLayout(left_foot_box)
        feet_layout.addLayout(right_foot_box)
        right_col.addLayout(feet_layout)
        right_col.addStretch()

        content_layout.addLayout(left_col, 1)
        content_layout.addLayout(right_col, 1)

        self.btn_back = QPushButton("Back to Capture")
        self.btn_back.clicked.connect(switch_callback)

        self.btn_force_detail = QPushButton("View Vertical & Lateral Forces →")
        self.btn_force_detail.setStyleSheet("background-color: #8e44ad; color: white; font-weight: bold;")
        self.btn_force_detail.clicked.connect(self.detail_callback)

        self.btn_com = QPushButton("View COM Trajectories →")
        self.btn_com.setStyleSheet("background-color: #16a085; color: white; font-weight: bold;")
        self.btn_com.clicked.connect(self.com_callback)

        nav_layout = QHBoxLayout()
        nav_layout.addWidget(self.btn_back)
        nav_layout.addWidget(self.btn_force_detail)
        nav_layout.addWidget(self.btn_com)

        layout.addLayout(content_layout)
        layout.addLayout(nav_layout)
        self.setLayout(layout)

    def update_position(self, position):
        self.position_slider.setValue(position)

    def set_position(self, position):
        # Never allow scrubbing before the synced start
        offset = getattr(self, '_sync_offset_ms', 0)
        position = max(position, offset)
        self.media_player.setPosition(position)
        # Foot videos start at t=0 (generated from already-synced data)
        self.left_foot_player.setPosition(position - offset)
        self.right_foot_player.setPosition(position - offset)

    def update_duration(self, duration):
        self.position_slider.setRange(0, duration)

    def toggle_playback(self):
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
            self.left_foot_player.pause()
            self.right_foot_player.pause()
        else:
            self.media_player.play()
            self.left_foot_player.play()
            self.right_foot_player.play()

    def load_results(self, video_path, force_img, single_img, left_vid="", right_vid="", vl_img=""):
        # Read the sync offset written by linearInterpit.py so the video
        # starts at the point where all sensors were already running.
        self._sync_offset_ms = 0
        offset_file = os.path.join(os.path.dirname(video_path), "sync_offset.txt")
        if not os.path.exists(offset_file):
            offset_file = "sync_offset.txt"
        if os.path.exists(offset_file):
            try:
                with open(offset_file) as f:
                    self._sync_offset_ms = int(float(f.read().strip()) * 1000)
            except Exception:
                self._sync_offset_ms = 0

        if os.path.exists(video_path):
            # Seek to synced start once media is buffered (one-shot connection)
            self.media_player.mediaStatusChanged.connect(self._on_main_media_ready)
            self.media_player.setSource(QUrl.fromLocalFile(video_path))
            self.media_player.play()
        if os.path.exists(left_vid):
            self.left_foot_player.setSource(QUrl.fromLocalFile(left_vid))
            self.left_foot_player.play()
        if os.path.exists(right_vid):
            self.right_foot_player.setSource(QUrl.fromLocalFile(right_vid))
            self.right_foot_player.play()

        if force_img and os.path.exists(force_img):
            pix1 = QPixmap(force_img)
            self.force_label.setPixmap(pix1.scaled(
                self.force_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            ))
        else:
            self.force_label.setText("No Force Graph Found")

        if single_img and os.path.exists(single_img):
            pix2 = QPixmap(single_img)
            self.single_label.setPixmap(pix2.scaled(
                self.single_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            ))
        else:
            self.single_label.setText("No Closed Hand Graph Found")

        # Forward vertical/lateral image to page 2 via the detail callback's panel.
        # We store it so DanceMocapApp can retrieve it after construction.
        self._vl_img = vl_img

    def _on_main_media_ready(self, status):
        from PySide6.QtMultimedia import QMediaPlayer as _QMP
        if status == _QMP.MediaStatus.BufferedMedia:
            if self._sync_offset_ms > 0:
                self.media_player.setPosition(self._sync_offset_ms)
                # Shift the slider so the user can't scrub into the un-synced lead-in
                duration = self.media_player.duration()
                self.position_slider.setRange(self._sync_offset_ms, duration)
            self.media_player.mediaStatusChanged.disconnect(self._on_main_media_ready)


class COMPanel(QWidget):
    """Page 3 — COM trajectory plots (XZ top-down, YZ side view)."""
    def __init__(self, switch_callback):
        super().__init__()
        layout = QVBoxLayout()

        title = QLabel("<b>Centre of Mass Trajectories</b>")
        title.setStyleSheet("font-size: 18px; color: #2c3e50; margin-bottom: 8px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        plots_layout = QHBoxLayout()

        xz_box = QVBoxLayout()
        xz_box.addWidget(QLabel("<b>Top-Down View (X vs Z)</b>"))
        self.xz_label = QLabel("Waiting for XZ plot...")
        self.xz_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.xz_label.setStyleSheet("border: 1px solid #bdc3c7;")
        self.xz_label.setMinimumHeight(350)
        xz_box.addWidget(self.xz_label)

        yz_box = QVBoxLayout()
        yz_box.addWidget(QLabel("<b>Side View (Y vs Z)</b>"))
        self.yz_label = QLabel("Waiting for YZ plot...")
        self.yz_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.yz_label.setStyleSheet("border: 1px solid #bdc3c7;")
        self.yz_label.setMinimumHeight(350)
        yz_box.addWidget(self.yz_label)

        plots_layout.addLayout(xz_box)
        plots_layout.addLayout(yz_box)
        layout.addLayout(plots_layout, stretch=1)

        self.btn_back = QPushButton("← Back to Results")
        self.btn_back.clicked.connect(switch_callback)
        layout.addWidget(self.btn_back)

        self.setLayout(layout)

    def load_images(self, xz_path, yz_path):
        for path, label in [(xz_path, self.xz_label), (yz_path, self.yz_label)]:
            if path and os.path.exists(path):
                pix = QPixmap(path)
                label.setPixmap(pix.scaled(
                    label.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                ))
            else:
                label.setText("No plot found")


class ForceDetailPanel(QWidget):
    """Page 2 — Vertical & Lateral force plots. Add more widgets here later."""
    def __init__(self, switch_callback):
        super().__init__()
        self.switch_callback = switch_callback
        layout = QVBoxLayout()

        title = QLabel("<b>Vertical & Lateral Forces (Open Hand)</b>")
        title.setStyleSheet("font-size: 18px; color: #2c3e50; margin-bottom: 8px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        self.vl_label = QLabel("Waiting for Vertical / Lateral Graph...")
        self.vl_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vl_label.setStyleSheet("border: 1px solid #bdc3c7;")
        self.vl_label.setMinimumHeight(400)
        layout.addWidget(self.vl_label, stretch=1)

        # ── placeholder for future widgets ───────────────────────────────────
        # Add more QLabels / plots here later; they will stack below the image.

        self.btn_back = QPushButton("← Back to Results")
        self.btn_back.clicked.connect(switch_callback)
        layout.addWidget(self.btn_back)

        self.setLayout(layout)

    def load_image(self, img_path):
        if img_path and os.path.exists(img_path):
            pix = QPixmap(img_path)
            self.vl_label.setPixmap(pix.scaled(
                self.vl_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            ))
        else:
            self.vl_label.setText("No Vertical / Lateral Graph Found")


class DanceMocapApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Dance Force & Mocap Logger")
        self.resize(1100, 520)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.page_force_detail = ForceDetailPanel(lambda: self.stack.setCurrentIndex(1))
        self.page_com = COMPanel(lambda: self.stack.setCurrentIndex(1))
        self.page_results = ResultsPanel(
            lambda: self.stack.setCurrentIndex(0),
            lambda: self.stack.setCurrentIndex(2),
            lambda: self.stack.setCurrentIndex(3)
        )
        self.page_capture = CapturePanel(lambda: self.stack.setCurrentIndex(1), self.page_results)

        self.stack.addWidget(self.page_capture)       # index 0
        self.stack.addWidget(self.page_results)       # index 1
        self.stack.addWidget(self.page_force_detail)  # index 2
        self.stack.addWidget(self.page_com)           # index 3

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = DanceMocapApp()
    window.show()
    sys.exit(app.exec())