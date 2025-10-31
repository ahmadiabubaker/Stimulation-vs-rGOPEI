import os, glob, imageio
from analysis_utils import detect_green_cells_and_annotate
import pandas as pd
from openpyxl import load_workbook

green_folder = r"M:\Animal experiment 3\NIKON AZ100M animal experiment stimulation and rGOPEI\exp3\GFAP_r - KI67_g - DAPI_b\2X-2.5x\FITC"
export_folder = r"c:\Users\Min\Desktop\Test for phyton\exports"
os.makedirs(export_folder, exist_ok=True)

# collect all tif/jpg files
files = sorted(
    glob.glob(os.path.join(green_folder, "*.tif")) +
    glob.glob(os.path.join(green_folder, "*.tiff")) +
    glob.glob(os.path.join(green_folder, "*.jpg")) +
    glob.glob(os.path.join(green_folder, "*.jpeg"))
)
if not files:
    raise SystemExit("No images found in folder: " + green_folder)

rows = []
for img_path in files:
    base = os.path.splitext(os.path.basename(img_path))[0]
    annot_out = os.path.join(export_folder, f"{base}_annotated.tif")
    try:
        # run detection for each image (non-debug, returns int count)
        count = detect_green_cells_and_annotate(
            img_path, annot_out,
            h_low=30, h_high=100,
            s_low=30, s_high=255,
            v_low=20, v_high=255,
            min_area=15, max_area=8000,
            min_circularity=0.08,
            debug=False
        )
        print(f"[OK] {base}: {count} green cells (annotated saved to {annot_out})")
    except Exception as e:
        print(f"[ERR] {base}: detection failed: {e}")
        count = None

    rows.append({"filename": base, "green_count": int(count) if count is not None else None})

# Export counts to Excel (results.xlsx in export folder, sheet 'green_counts')
excel_path = os.path.join(export_folder, "results.xlsx")
new_df = pd.DataFrame(rows)

if os.path.exists(excel_path):
    try:
        existing = pd.read_excel(excel_path, sheet_name="green_counts")
    except Exception:
        existing = pd.DataFrame(columns=["filename", "green_count"])
    combined = pd.concat([existing, new_df], ignore_index=True)

    # preserve other sheets: load workbook and remove/replace green_counts
    book = load_workbook(excel_path)
    if "green_counts" in book.sheetnames:
        book.remove(book["green_counts"])
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        writer.book = book
        writer.sheets = {ws.title: ws for ws in writer.book.worksheets}
        combined.to_excel(writer, sheet_name="green_counts", index=False)
else:
    with pd.ExcelWriter(excel_path, engine="openpyxl", mode="w") as writer:
        new_df.to_excel(writer, sheet_name="green_counts", index=False)

print(f"Green counts exported to: {excel_path} (sheet: green_counts)")
