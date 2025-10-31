import cv2
import numpy as np
import pandas as pd
import re
from pathlib import Path
from tkinter import Tk, filedialog
import os

# --- Channel detection ---
def detect_channel(img_gray, img_color=None):
    """Detect whether image is blue (DAPI) or red (Alexa Fluor 546 vessels)."""
    if img_color is not None:
        red_intensity = img_color[:,:,2].sum()
        blue_intensity = img_color[:,:,0].sum()
        return "red" if red_intensity > blue_intensity else "blue"
    else:
        mean_intensity = np.mean(img_gray)
        return "red" if mean_intensity > 100 else "blue"

# --- Measurement functions ---
def count_vessels(img_gray):
    """Count vessel-like structures (red channel)."""
    _, thresh = cv2.threshold(img_gray, 0, 255, cv2.THRESH_OTSU)
    kernel = np.ones((3,3), np.uint8)
    cleaned = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel, iterations=2)
    num_labels, labels = cv2.connectedComponents(cleaned)
    percent_area = (np.sum(cleaned>0)/cleaned.size)*100
    return num_labels - 1, cleaned, percent_area

def count_dapi_area(img_gray):
    """Measure % area of DAPI (blue channel)."""
    _, thresh = cv2.threshold(img_gray, 0, 255, cv2.THRESH_OTSU)
    percent_area = (np.sum(thresh>0)/thresh.size)*100
    return thresh, percent_area

# --- Folder selection ---
root = Tk()
root.withdraw()
base_dir = Path(filedialog.askdirectory(title="Select base folder (contains groups)"))
export_dir = Path(filedialog.askdirectory(title="Select export folder"))

mask_dir = export_dir / "masks"
mask_dir.mkdir(parents=True, exist_ok=True)

rep_dir = export_dir / "representative_images"
rep_dir.mkdir(parents=True, exist_ok=True)

# --- Data storage ---
records = []          # per-animal (as before)
image_records = []    # NEW: per-image

# --- Walk through groups and animals ---
for group_folder in base_dir.iterdir():
    if not group_folder.is_dir():
        continue
    group = group_folder.name

    for animal_folder in group_folder.iterdir():
        if not animal_folder.is_dir():
            continue
        animal = animal_folder.name

        dapi_img = None
        dapi_mask = None
        vessel_img = None
        vessel_mask = None
        vessel_count = 0
        vessel_area_pct = 0
        dapi_area_pct = 0

        # (Optionally collect cumulative values if multiple images)
        vessel_counts_list = []
        vessel_area_list = []
        dapi_area_list = []

        for f in animal_folder.glob("*.tif"):
            img_color = cv2.imread(str(f))
            if img_color is None:
                continue
            img_gray = cv2.cvtColor(img_color, cv2.COLOR_BGR2GRAY)

            channel = detect_channel(img_gray, img_color)

            if channel == "red":
                v_count, v_mask, v_area = count_vessels(img_gray)
                vessel_count = v_count
                vessel_mask = v_mask
                vessel_img = img_gray
                vessel_area_pct = v_area
                vessel_counts_list.append(v_count)
                vessel_area_list.append(v_area)

                save_path = mask_dir / group / animal / "vessels"
                save_path.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(save_path / f"{f.stem}_vessel_mask.png"), v_mask)

                image_records.append({
                    "group": group,
                    "animal": animal,
                    "filename": f.name,
                    "channel": "red",
                    "vessel_count": v_count,
                    "vessel_area_%": v_area,
                    "DAPI_area_%": np.nan
                })

            elif channel == "blue":
                d_mask, d_area = count_dapi_area(img_gray)
                dapi_img = img_gray
                dapi_mask = d_mask
                dapi_area_pct = d_area
                dapi_area_list.append(d_area)

                save_path = mask_dir / group / animal / "DAPI"
                save_path.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(save_path / f"{f.stem}_dapi_mask.png"), d_mask)

                image_records.append({
                    "group": group,
                    "animal": animal,
                    "filename": f.name,
                    "channel": "blue",
                    "vessel_count": np.nan,
                    "vessel_area_%": np.nan,
                    "DAPI_area_%": d_area
                })

        # Per-animal summary (aggregate instead of just last)
        if vessel_counts_list or vessel_area_list or dapi_area_list:
            records.append({
                "group": group,
                "animal": animal,
                "vessel_count": np.nansum(vessel_counts_list) if vessel_counts_list else 0,
                "vessel_area_%": np.nanmean(vessel_area_list) if vessel_area_list else 0,
                "DAPI_area_%": np.nanmean(dapi_area_list) if dapi_area_list else 0
            })

        # --- Representative merged image ---
        if dapi_img is not None and vessel_img is not None:
            h, w = dapi_img.shape

            # Convert masks to proper BGR channels
            dapi_rgb = np.zeros((h, w, 3), dtype=np.uint8)
            dapi_rgb[:, :, 0] = dapi_mask  # Blue channel for DAPI

            vessel_rgb = np.zeros((h, w, 3), dtype=np.uint8)
            vessel_rgb[:, :, 2] = vessel_mask  # Red channel for vessels

            # Merge by simple addition to avoid blending artifacts
            merged = cv2.add(dapi_rgb, vessel_rgb)

            # Side-by-side presentation
            presentation = np.zeros((h, w*3, 3), dtype=np.uint8)
            presentation[:, 0:w, :] = dapi_rgb
            presentation[:, w:2*w, :] = vessel_rgb
            presentation[:, 2*w:3*w, :] = merged

            # Ensure representative output folder exists and save
            rep_path = rep_dir / group / animal
            rep_path.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(rep_path / f"{animal}_representative.png"), presentation)

# --- Save summary + per-image to Excel ---
df_summary = pd.DataFrame(records)
df_images = pd.DataFrame(image_records)   # PerImage sheet

# --- create base keys for matching ---
def _clean_stem(fn: str) -> str:
    s = Path(fn).stem
    s = re.sub(r'\s+', ' ', s).strip()                 # normalize spaces
    s = re.sub(r'\s*_+\s*', '_', s)                   # collapse spaces around underscores
    return s

def _red_base(fn: str) -> str:
    # remove trailing numeric groups like _1 or _1_1 from red filenames so they match the blue filename stem
    s = _clean_stem(fn)
    s = re.sub(r'(_\d+)+$', '', s)
    s = s.strip('_ ')
    return s

def _blue_base(fn: str) -> str:
    # keep blue stem as canonical (may contain single trailing number like _1)
    return _clean_stem(fn)

matched_pairs = []
matched_ratios = []

if not df_images.empty:
    df_red = df_images[df_images["channel"] == "red"].copy()
    df_blue = df_images[df_images["channel"] == "blue"].copy()

    # compute matching keys
    df_red["filename_base"] = df_red["filename"].apply(_red_base)
    df_blue["filename_base"] = df_blue["filename"].apply(_blue_base)

    # Merge: prefer exact group/animal/filename_base match
    merged = pd.merge(
        df_red[["group", "animal", "filename_base", "filename", "vessel_count", "vessel_area_%"]],
        df_blue[["group", "animal", "filename_base", "filename", "DAPI_area_%"]],
        on=["group", "animal", "filename_base"],
        how="inner",
        suffixes=("_red", "_blue")
    )

    # Build Matched_Paired using the blue filename as canonical (per your example)
    if not merged.empty:
        for _, r in merged.iterrows():
            # use the blue filename for the paired record (keep formatting)
            blue_fn = r["filename_blue"]
            # clean stray spaces around underscores for output filename
            out_fn = re.sub(r'\s*_+\s*', '_', str(blue_fn)).strip()
            matched_pairs.append({
                "group": r["group"],
                "animal": r["animal"],
                "filename": out_fn,
                "vessel_count": r["vessel_count"],
                "vessel_area_%": r["vessel_area_%"],
                "DAPI_area_%": r["DAPI_area_%"]
            })

            # safe ratios
            dapi = r["DAPI_area_%"]
            def safe_div(n, d):
                try:
                    d = float(d)
                    if d == 0 or np.isnan(d):
                        return np.nan
                    return float(n) / d
                except Exception:
                    return np.nan

            matched_ratios.append({
                "group": r["group"],
                "animal": r["animal"],
                "filename": out_fn,
                "vessel_count/DAPI_area_%": safe_div(r["vessel_count"], dapi),
                "vessel_area_%/DAPI_area_%": safe_div(r["vessel_area_%"], dapi)
            })

# DataFrames for sheets
df_paired = pd.DataFrame(matched_pairs)    # Matched_Paired
df_ratios = pd.DataFrame(matched_ratios)   # Matched_Ratios

# --- Write all sheets to same Excel file (replace sheets if present) ---
excel_path = export_dir / "vessel_counts_with_DAPI.xlsx"
writer_kwargs = {"engine": "openpyxl"}
if excel_path.exists():
    writer_kwargs.update({"mode": "a", "if_sheet_exists": "replace"})
else:
    writer_kwargs.update({"mode": "w"})

with pd.ExcelWriter(excel_path, **writer_kwargs) as writer:
    if not df_summary.empty:
        df_summary.to_excel(writer, sheet_name="Summary_PerAnimal", index=False)
    if not df_images.empty:
        df_images.to_excel(writer, sheet_name="PerImage", index=False)
    if not df_paired.empty:
        df_paired.to_excel(writer, sheet_name="Matched_Paired", index=False)
    if not df_ratios.empty:
        df_ratios.to_excel(writer, sheet_name="Matched_Ratios", index=False)

print(f"✅ Done! Results saved in {excel_path}")
print(f"✅ Masks saved in {mask_dir}")
print(f"✅ Representative images saved in {rep_dir}")
