from pathlib import Path
from PIL import Image
import numpy as np
import cv2
import pandas as pd
import os

# --- Ask user for source and export directories ---
from tkinter import Tk, filedialog

root = Tk()
root.withdraw()  # Hide main window
source_dir = Path(filedialog.askdirectory(title="Select source image folder"))
export_dir = Path(filedialog.askdirectory(title="Select export folder"))
mask_dir = export_dir / "mask"
presentation_dir = export_dir / "presentation"

# Create export folders
mask_dir.mkdir(parents=True, exist_ok=True)
for c in ['red', 'green', 'blue']:
    (mask_dir / c).mkdir(exist_ok=True)
presentation_dir.mkdir(exist_ok=True)

# --- Functions ---
def adjust_channel_example(img_array, channel_name):
    """Interactive adjustment for example image"""
    window_name = f"Adjust {channel_name} - Example"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 600, 600)

    def nothing(x): pass
    cv2.createTrackbar('Brightness x100', window_name, 100, 300, nothing)
    cv2.createTrackbar('Contrast x100', window_name, 100, 300, nothing)

    while True:
        brightness = cv2.getTrackbarPos('Brightness x100', window_name) / 100.0
        contrast = cv2.getTrackbarPos('Contrast x100', window_name) / 100.0
        adjusted = np.clip(img_array * contrast + (brightness-1.0)*255, 0, 255).astype(np.uint8)
        cv2.imshow(window_name, adjusted)
        key = cv2.waitKey(100) & 0xFF
        if key == ord('q'):  # Confirm
            cv2.destroyAllWindows()
            return adjusted, brightness, contrast
        elif key == 27:  # ESC
            cv2.destroyAllWindows()
            print("User stopped the script.")
            exit()

def apply_adjustment(img_array, channel, settings):
    """Apply saved brightness/contrast adjustment"""
    b = settings[channel]['brightness']
    c = settings[channel]['contrast']
    return np.clip(img_array * c + (b-1.0)*255, 0, 255).astype(np.uint8)

def measure_area(mask):
    total_pixels = mask.size
    signal_pixels = np.sum(mask > 0)
    return signal_pixels, (signal_pixels / total_pixels) * 100

def process_image(img_array, file_stem, settings):
    """Process one image with saved settings"""
    r_ch, g_ch, b_ch = cv2.split(img_array)

    # Apply adjustments
    r_adj = apply_adjustment(r_ch, 'r', settings)
    g_adj = apply_adjustment(g_ch, 'g', settings)
    b_adj = apply_adjustment(b_ch, 'b', settings)

    # Threshold each channel
    _, r_mask = cv2.threshold(r_adj, 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU)
    _, g_mask = cv2.threshold(g_adj, 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU)
    _, b_mask = cv2.threshold(b_adj, 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU)

    # Measure area
    r_area, r_pct = measure_area(r_mask)
    g_area, g_pct = measure_area(g_mask)
    b_area, b_pct = measure_area(b_mask)

    # Save masks
    Image.fromarray(r_mask).save(mask_dir / 'red' / f"{file_stem}_mask_red.png")
    Image.fromarray(g_mask).save(mask_dir / 'green' / f"{file_stem}_mask_green.png")
    Image.fromarray(b_mask).save(mask_dir / 'blue' / f"{file_stem}_mask_blue.png")

    # Create presentation (side by side)
    h, w = img_array.shape[:2]
    spacing = 10
    merged = np.zeros((h, w*4 + spacing*3, 3), dtype=np.uint8)
    merged[:, :w] = cv2.merge([r_adj, np.zeros_like(r_adj), np.zeros_like(r_adj)])
    merged[:, w+spacing:2*w+spacing] = cv2.merge([np.zeros_like(g_adj), g_adj, np.zeros_like(g_adj)])
    merged[:, 2*w+2*spacing:3*w+2*spacing] = cv2.merge([np.zeros_like(b_adj), np.zeros_like(b_adj), b_adj])
    merged[:, 3*w+3*spacing:4*w+3*spacing] = cv2.merge([r_adj, g_adj, b_adj])
    Image.fromarray(merged).save(presentation_dir / f"{file_stem}_presentation.png")

    return {
        'filename': f"{file_stem}.png",
        'R_area_pixels': r_area, 'R_area_%': r_pct,
        'G_area_pixels': g_area, 'G_area_%': g_pct,
        'B_area_pixels': b_area, 'B_area_%': b_pct
    }

# --- Load images ---
image_files = [f for f in source_dir.glob("*.*") if f.suffix.lower() in ['.jpg','.jpeg','.png','.tif','.tiff']]
if not image_files:
    print("No images found in source folder.")
    exit()
print(f"Found {len(image_files)} images.")

# --- Example image adjustment ---
example_file = image_files[0]
img_example = np.array(Image.open(example_file).convert('RGB'))
b_ch, g_ch, r_ch = cv2.split(img_example)

adjustment_settings = {'r':{}, 'g':{}, 'b':{}}
r_adj, r_b, r_c = adjust_channel_example(r_ch, 'Blue (DAPI)')
g_adj, g_b, g_c = adjust_channel_example(g_ch, 'Green (Ki67)')
b_adj, b_b, b_c = adjust_channel_example(b_ch, 'Red (GFAP)')

adjustment_settings['r']['brightness'], adjustment_settings['r']['contrast'] = r_b, r_c
adjustment_settings['g']['brightness'], adjustment_settings['g']['contrast'] = g_b, g_c
adjustment_settings['b']['brightness'], adjustment_settings['b']['contrast'] = b_b, b_c

# --- Show example merged preview (scaled to 2400px width) ---
h, w = img_example.shape[:2]
spacing = 10
merged_example = np.zeros((h, w*4 + spacing*3, 3), dtype=np.uint8)

# Create merged example image
merged_example = np.zeros((h, w*4 + spacing*3, 3), dtype=np.uint8)
merged_example[:, :w] = cv2.merge([r_adj, np.zeros_like(r_adj), np.zeros_like(r_adj)])
merged_example[:, w+spacing:2*w+spacing] = cv2.merge([np.zeros_like(g_adj), g_adj, np.zeros_like(g_adj)])
merged_example[:, 2*w+2*spacing:3*w+2*spacing] = cv2.merge([np.zeros_like(b_adj), np.zeros_like(b_adj), b_adj])
merged_example[:, 3*w+3*spacing:4*w+3*spacing] = cv2.merge([r_adj, g_adj, b_adj])

# --- Scale down to max width 1200px ---
max_width = 1200
h_m, w_m = merged_example.shape[:2]
if w_m > max_width:
    scale = max_width / w_m
    new_h = int(h_m * scale)
    merged_example = cv2.resize(merged_example, (max_width, new_h), interpolation=cv2.INTER_AREA)

# Show the example
cv2.imshow("Example Merged Image", merged_example)
key = cv2.waitKey(0) & 0xFF
cv2.destroyAllWindows()
if key == 27:  # ESC: Stop script
    print("User stopped the script.")
    exit()

# --- Process all images ---
results = []
for f in image_files:
    try:
        img_array = np.array(Image.open(f).convert('RGB'))
        res = process_image(img_array, f.stem, adjustment_settings)
        results.append(res)
        print(f"Processed {f.name}")
    except Exception as e:
        print(f"Error processing {f.name}: {e}")

# --- Export results to Excel ---
if results:
    df_res = pd.DataFrame(results)
    df_res.to_excel(export_dir / "stain_area_results.xlsx", index=False, sheet_name="Raw_data")
    print(f"\nResults exported to {export_dir / 'stain_area_results.xlsx'}")
