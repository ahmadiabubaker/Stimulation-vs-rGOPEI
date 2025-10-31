# CD31 Vessel and DAPI Image Analysis Scripts

This repository contains the exact Python scripts used in our study to quantify vascular structures (CD31/Alexa 546), DAPI area, and channel-specific stains, and to perform downstream statistics and plotting. The code is provided verbatim as used in the analysis; no changes have been made to source files.

- OS used: Windows
- Primary language: Python
- Typical workflow: export masks/measurements from images → compute per-animal metrics and ratios → run statistical tests → export tables and figures.

> Important: These scripts expect specific folder layouts and Excel sheet names as produced during the study. Where paths are hard-coded or inputs are selected via a file dialog, follow the usage notes below.

## Scripts overview

- `The 1st CD31 analysis phyton-2.py`
  - Walks group/animal directories of TIFF images; detects red (vessel) vs blue (DAPI) channels per image.
  - Saves binary masks for each channel and representative merged images.
  - Computes per-animal summary and per-image measurements, then produces matched paired rows and ratios.
  - Output: `vessel_counts_with_DAPI.xlsx` with sheets `Summary_PerAnimal`, `PerImage`, `Matched_Paired`, `Matched_Ratios` plus image masks and representative PNGs in the chosen export folder.
  - Input: uses interactive folder pickers for the base data folder and the export folder.

- `For merge image-4.py`
  - Lets you interactively tune brightness/contrast for R/G/B channels using an example image, applies Otsu thresholding, saves masks and a side-by-side presentation image per file.
  - Output: `stain_area_results.xlsx` with `Raw_data` sheet, and PNG masks in `export/mask/{red,green,blue}`, plus merged previews in `export/presentation`.
  - Input: interactive folder pickers for source and export directories.

- `For 1st analysis-2.py`
  - Loads the exported Excel file of raw measurements; creates ratios normalized by DAPI, flags outliers, builds per-animal tables, runs group-level statistics (normality, Levene, ANOVA/Kruskal, pairwise tests), and exports graphs.
  - Output: multiple sheets appended to the selected Excel file (including `Ratios`, `Outliers`, `PerAnimalMeans`, `PerAnimal_R_count`, `PerAnimal_R_area`, overall and pairwise stats) and figures saved under `Statistic_graph/` beside the Excel file.
  - Input: interactive file picker for the Excel source; expects a sheet like `Raw_data` (falls back to the first sheet if names differ).

- `statistical analysis with graph.py`
  - Similar statistics pipeline for area ratios (R/B and G/B). Performs normality, Levene, ANOVA or Kruskal–Wallis with Tukey HSD or Dunn posthoc, and Mann–Whitney pairwise tests; saves histograms and boxplots with significance.
  - Output: adds `Ratios`, `Outliers`, `Avg_R_B`, `Avg_G_B`, `R_Stats`, `G_Stats`, `R_Posthoc`, `G_Posthoc`, `R_MWU`, `G_MWU` sheets to the source Excel; saves plots in `statistic_graph/` in the chosen export folder.
  - Input: interactive pickers for source Excel and export folder.

- `count cell green.py`
  - Counts green-positive cells in each image and writes an annotated image per input.
  - Output: `results.xlsx` with `green_counts` sheet in the export folder and annotated images alongside.
  - Input: image folder path and export folder are declared at the top of the script.
  - Note: This script depends on a project-specific function `analysis_utils.detect_green_cells_and_annotate` which is not included here. Provide `analysis_utils.py` with that function on your `PYTHONPATH`, or adapt the import to your local copy. No code in this repository has been altered.

- `count cell green analysis-3.py`
  - Post-processes an Excel export of measurement results; extracts animal IDs, assigns groups by ID ranges, detects ratio-like columns, summarizes per-animal and per-group, and runs omnibus and pairwise tests.
  - Output: adds/replaces sheets `Processed`, `Ratio_By_Animal`, `Ratio_Summary`, `Ratio_Table_By_Group`, `Group_Comparisons`, and `Pairwise_MannWhitney` in the detected Excel file (or writes `Results_processed_simplified.xlsx` nearby if appending fails).
  - Input: a folder path at the top of the script (`SRC`) containing the Excel file to process.

## Environment and installation

These scripts were developed and run on Windows with Python 3.10+. Create an isolated environment and install the required packages:

```powershell
# From this folder
python -m venv .venv; .\.venv\Scripts\Activate.ps1; python -m pip install --upgrade pip
pip install -r requirements.txt
```

Notes:
- `tkinter` is part of standard CPython on Windows. If your Python lacks it, install a standard distribution from python.org.
- `opencv-python` requires Visual C++ runtime on Windows.

## Usage (PowerShell examples)

- CD31 and DAPI analysis (group/animal folder layout):

```powershell
python "The 1st CD31 analysis phyton-2.py"
```

- Channel adjustment, mask generation, and area export:

```powershell
python "For merge image-4.py"
```

- Ratios, outliers, tables, stats, and graphs from an Excel export:

```powershell
python "For 1st analysis-2.py"
```

- Statistics workflow for R/B and G/B area ratios:

```powershell
python "statistical analysis with graph.py"
```

- Green cell counting and annotation (requires `analysis_utils.detect_green_cells_and_annotate`):

```powershell
python "count cell green.py"
```

- Post-processing of generic results Excel:

```powershell
python "count cell green analysis-3.py"
```

## Inputs and outputs at a glance

- Image inputs: TIFF/JPG/PNG; scripts create per-channel masks and merged presentations.
- Excel outputs: consolidated workbooks with one sheet per stage (raw, ratios, per-animal, wide tables, stats, pairwise, etc.). Many scripts append sheets to an existing Excel file using `openpyxl`.
- Figures: PNG histograms/boxplots with significance markers saved under the chosen export folder.

## Reproducibility

- Randomness: No stochastic algorithms are used; thresholding relies on Otsu’s method (deterministic per image).
- Versions: See `requirements.txt`. Record the Python version and OS in your paper’s methods.
- Data: Due to data privacy/size, raw image data are not included. Place your images in the expected folder layout and follow the prompts.

## How to cite

If you use these scripts in your work, please cite the repository. A machine-readable citation file is provided in `CITATION.cff`.

BibTeX template (fill in authors, year, repo URL/DOI once the GitHub repository and release/DOI are created):

```bibtex
@software{REPLACE_WITH_KEY,
  title        = {CD31 Vessel and DAPI Image Analysis Scripts},
  author       = {REPLACE WITH AUTHORS},
  year         = {2025},
  version      = {v1.0.0},
  url          = {https://github.com/REPLACE_WITH_OWNER/REPO},
  doi          = {REPLACE_WITH_DOI_IF_AVAILABLE}
}
```

## Licensing

No license has been selected yet. By default, all rights are reserved. If you wish others to reuse or adapt the code, add a standard open-source license (e.g., MIT, BSD-3-Clause, Apache-2.0). See https://choosealicense.com/ for guidance.

## Acknowledgements

- Built with NumPy, pandas, SciPy, OpenCV, Pillow, matplotlib, statsmodels, and scikit-posthocs.
- Thanks to our lab colleagues for feedback during analysis.
