"""
COMPloting.py

Reads synced_pose_3d_output.csv and produces two static 2D COM trajectory plots:
  - com_plot_xz.png  : top-down view  (Z on x-axis, X on y-axis)
  - com_plot_yz.png  : side view      (Z on x-axis, Y on y-axis)

Each plot shows both people's full trajectory as a line with a colour gradient
(light = early, dark = late) and marks start/end points.
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.collections as mc
import os

# ── Load & filter ─────────────────────────────────────────────────────────────
file = "synced_pose_3d_output.csv"
if not os.path.exists(file):
    raise FileNotFoundError(f"Could not find '{file}'")

df = pd.read_csv(file)
com = df[df["TYPE"] == "COM"].copy()

p0 = com[com["PERSON"] == 0].sort_values("SYNC_TIME_SEC").reset_index(drop=True)
p1 = com[com["PERSON"] == 1].sort_values("SYNC_TIME_SEC").reset_index(drop=True)

# Trim to the shorter of the two so indices always match
N = min(len(p0), len(p1))
p0, p1 = p0.iloc[:N], p1.iloc[:N]

x0, y0, z0 = p0["X"].values, p0["Y"].values, p0["Z"].values
x1, y1, z1 = p1["X"].values, p1["Y"].values, p1["Z"].values


# ── Helper: draw a gradient line ──────────────────────────────────────────────
def gradient_line(ax, xs, ys, cmap_name, label, zorder=2):
    """Draw a trajectory whose colour fades from light (start) to dark (end)."""
    points = np.array([xs, ys]).T.reshape(-1, 1, 2)
    segs   = np.concatenate([points[:-1], points[1:]], axis=1)
    t      = np.linspace(0, 1, len(segs))
    cmap   = plt.get_cmap(cmap_name)
    lc     = mc.LineCollection(segs, array=t, cmap=cmap, linewidth=2, zorder=zorder)
    ax.add_collection(lc)

    # Start & end markers
    ax.plot(xs[0],  ys[0],  'o', color=cmap(0.15), markersize=7, zorder=zorder+1)
    ax.plot(xs[-1], ys[-1], 's', color=cmap(0.85), markersize=7, zorder=zorder+1)

    # Invisible line just for the legend
    ax.plot([], [], color=cmap(0.5), linewidth=2, label=label)


def finish_plot(ax, xlabel, ylabel, title):
    ax.set_xlabel(xlabel, fontsize=11)
    ax.set_ylabel(ylabel, fontsize=11)
    ax.set_title(title, fontsize=13, fontweight="bold")
    ax.legend(fontsize=10)
    ax.grid(True, alpha=0.35)
    ax.set_aspect("equal", adjustable="datalim")


# ── Plot 1: X vs Z (top-down) ─────────────────────────────────────────────────
fig1, ax1 = plt.subplots(figsize=(8, 6))

gradient_line(ax1, z0, x0, "Blues",   "Person 0", zorder=2)
gradient_line(ax1, z1, x1, "Oranges", "Person 1", zorder=2)

ax1.autoscale()
finish_plot(ax1, "Z (m)", "X (m)", "COM Trajectory — Top-Down View (X vs Z)")

fig1.tight_layout()
fig1.savefig("com_plot_xz.png", dpi=150)
plt.close(fig1)
print("Saved com_plot_xz.png")

# ── Plot 2: Y vs Z (side view) ────────────────────────────────────────────────
fig2, ax2 = plt.subplots(figsize=(8, 6))

gradient_line(ax2, z0, y0, "Blues",   "Person 0", zorder=2)
gradient_line(ax2, z1, y1, "Oranges", "Person 1", zorder=2)

ax2.autoscale()
finish_plot(ax2, "Z (m)", "Y (m)", "COM Trajectory — Side View (Y vs Z)")

fig2.tight_layout()
fig2.savefig("com_plot_yz.png", dpi=150)
plt.close(fig2)
print("Saved com_plot_yz.png")