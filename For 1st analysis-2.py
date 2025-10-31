# vessel_stats_from_export.py
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
from tkinter import Tk, filedialog
from scipy.stats import shapiro, levene, ttest_ind, mannwhitneyu, f_oneway
import os
import math

plt.rcParams.update({'figure.max_open_warning': 0})

# ---------------------------
# Ask user to choose the Excel file
# ---------------------------
root = Tk()
root.withdraw()
excel_path_str = filedialog.askopenfilename(title="Select exported Excel file (Raw measurements)",
                                            filetypes=[("Excel files", "*.xlsx *.xls")])
if not excel_path_str:
    raise SystemExit("No file selected.")
excel_path = Path(excel_path_str)
out_folder = excel_path.parent / "Statistic_graph"
out_folder.mkdir(parents=True, exist_ok=True)

# ---------------------------
# Read raw measurements sheet (assumes raw rows include filename, animal, group, vessel_count, vessel_area_%, DAPI_area_%)
# ---------------------------
# Try to find a sheet with raw data — default to first sheet if names unknown
xls = pd.ExcelFile(excel_path)
# Prefer sheet names commonly used
candidate_names = ["Raw_data", "Raw_measurements", "Raw", "raw", "Sheet1"]
sheet_name = None
for s in xls.sheet_names:
    if s in candidate_names:
        sheet_name = s
        break
if sheet_name is None:
    sheet_name = xls.sheet_names[0]

df_raw = pd.read_excel(excel_path, sheet_name=sheet_name)

# Normalize column names to expected minimal set
cols_lower = [c.lower() for c in df_raw.columns]
def find_col(possible_names):
    for name in possible_names:
        if name.lower() in cols_lower:
            return df_raw.columns[cols_lower.index(name.lower())]
    return None

# expected columns (try to detect)
filename_col = find_col(["filename", "file", "file name", "image"])
animal_col   = find_col(["animal", "animal_id", "animal id"])
group_col    = find_col(["group", "treatment", "condition"])
vessel_count_col = find_col(["vessel_count","vessel count","vessels","num_vessels","vessel number"])
vessel_area_col  = find_col(["vessel_area_%","vessel_area","vessel area","vessel_area_percent","vessel area %","vessel_area_pct"])
dapi_area_col    = find_col(["dapi_area_%","dapi_area","dapi area","dapi_area_percent","dapi area %","dapi_area_pct"])

# If any are missing, try reasonable fallbacks or raise error
if filename_col is None:
    filename_col = df_raw.columns[0]  # fall back to first column

if animal_col is None:
    # Try to extract animal from filename later; create column if missing
    df_raw["animal"] = df_raw[filename_col].astype(str).str.extract(r"(sm\d+)", expand=False)
    animal_col = "animal"

if group_col is None:
    # allow missing groups (user may have already names folders); if missing, try extracting from filename
    if "group" not in df_raw.columns:
        df_raw["group"] = df_raw[animal_col].astype(str).apply(lambda a: None)
    group_col = "group"

# vessel_count_col / vessel_area_col / dapi_area_col must exist (or user must adjust)
if vessel_count_col is None or vessel_area_col is None or dapi_area_col is None:
    raise SystemExit("Missing expected measurement columns. Found columns: " + ", ".join(df_raw.columns))

# Keep a working copy
df = df_raw.copy()

# ensure numeric
for c in [vessel_count_col, vessel_area_col, dapi_area_col]:
    df[c] = pd.to_numeric(df[c], errors="coerce")

# rename to standard names
df = df.rename(columns={
    filename_col: "filename",
    animal_col: "animal",
    group_col: "group",
    vessel_count_col: "vessel_count",
    vessel_area_col: "vessel_area_pct",
    dapi_area_col: "dapi_area_pct"
})

# Ensure animal and group columns are string
df["animal"] = df["animal"].astype(str)
df["group"] = df["group"].astype(str)

# ---------------------------
# Step 1: Compute ratios for each row
# R_count_over_DAPI = vessel_count / DAPI_area_%   (if DAPI_area_% == 0 -> NaN)
# R_area_over_DAPI  = vessel_area_% / DAPI_area_%
# ---------------------------
def safe_div(a, b):
    a = np.array(a, dtype=float)
    b = np.array(b, dtype=float)
    with np.errstate(divide='ignore', invalid='ignore'):
        res = np.where((b==0) | np.isnan(b), np.nan, a / b)
    return res

df["R_count_over_DAPI"] = safe_div(df["vessel_count"], df["dapi_area_pct"])
df["R_area_over_DAPI"]  = safe_div(df["vessel_area_pct"], df["dapi_area_pct"])

# Save Ratios sheet (append/replace)
with pd.ExcelWriter(excel_path, mode="a", engine="openpyxl", if_sheet_exists="replace") as writer:
    df[["animal","group","vessel_count","vessel_area_pct","dapi_area_pct",
        "R_count_over_DAPI","R_area_over_DAPI"]].to_excel(writer, sheet_name="Ratios", index=False)

# ---------------------------
# Step 2: Outlier detection within animal replicates
# For each animal and each metric (R_count_over_DAPI, R_area_over_DAPI)
# compute z-score across the replicates of that animal and produce pvalue = 2*(1 - Phi(|z|))
# We keep data and only flag outliers (p < 0.05)
# ---------------------------
from scipy.stats import norm
import numpy as np
import pandas as pd

outlier_rows = []

for animal, gdf in df.groupby("animal"):
    for metric in ["R_count_over_DAPI", "R_area_over_DAPI"]:
        vals = gdf[metric].values.astype(float)
        n_vals = np.sum(~np.isnan(vals))

        if n_vals <= 1:
            for idx, v in zip(gdf.index, vals):
                outlier_rows.append({
                    "index": idx,
                    "animal": animal,
                    "metric": metric,
                    "value": v,
                    "z_score": np.nan,
                    "p_value": np.nan,
                    "is_outlier": False
                })
            continue

        mu = np.nanmean(vals)
        sigma = np.nanstd(vals, ddof=0)

        if sigma == 0 or np.isnan(sigma):
            for idx, v in zip(gdf.index, vals):
                outlier_rows.append({
                    "index": idx,
                    "animal": animal,
                    "metric": metric,
                    "value": v,
                    "z_score": 0.0,
                    "p_value": 1.0,
                    "is_outlier": False
                })
            continue

        z = (vals - mu) / sigma
        pvals = 2 * (1 - norm.cdf(np.abs(z)))

        for i, (idx, v) in enumerate(zip(gdf.index, vals)):
            outlier_rows.append({
                "index": idx,
                "animal": animal,
                "metric": metric,
                "value": v,
                "z_score": z[i],
                "p_value": pvals[i],
                "is_outlier": bool(pvals[i] < 0.05)
            })

# Create Outliers DataFrame
outlier_df = pd.DataFrame(outlier_rows)

# Ensure p_value and z_score are numeric and is_outlier is boolean
if "p_value" in outlier_df.columns:
    outlier_df["p_value"] = pd.to_numeric(outlier_df["p_value"], errors="coerce")
if "z_score" in outlier_df.columns:
    outlier_df["z_score"] = pd.to_numeric(outlier_df["z_score"], errors="coerce")
if "is_outlier" in outlier_df.columns:
    outlier_df["is_outlier"] = outlier_df["is_outlier"].astype(bool)

# Directly assign values into df using .loc (use .values to avoid index alignment issues)
for metric in ["R_count_over_DAPI", "R_area_over_DAPI"]:
    tmp = outlier_df[outlier_df["metric"] == metric].set_index("index")
    if not tmp.empty:
        df.loc[tmp.index, f"{metric}_z"] = tmp["z_score"].values
        df.loc[tmp.index, f"{metric}_p"] = tmp["p_value"].values
        df.loc[tmp.index, f"{metric}_is_outlier"] = tmp["is_outlier"].values
    else:
        # ensure columns exist even if no outliers for metric
        df[f"{metric}_z"] = df.get(f"{metric}_z")
        df[f"{metric}_p"] = df.get(f"{metric}_p")
        df[f"{metric}_is_outlier"] = df.get(f"{metric}_is_outlier")

# Save to Excel (write explicit columns to ensure p_value is present)
with pd.ExcelWriter(excel_path, mode="a", engine="openpyxl", if_sheet_exists="replace") as writer:
    cols_order = ["index", "animal", "metric", "value", "z_score", "p_value", "is_outlier"]
    existing_cols = [c for c in cols_order if c in outlier_df.columns]
    outlier_df[existing_cols].to_excel(writer, sheet_name="Outliers", index=False)
    df.to_excel(writer, sheet_name="Ratios_WithFlags", index=False)

print("✅ Ratios and Outliers sheets created.")

# ---------------------------
# Step 3: Build per-animal average tables and group-wide wide-format tables
# For both ratio metrics (R_count_over_DAPI, R_area_over_DAPI)
# produce wide tables: columns are groups; rows 1..N are per-animal means in that group (order arbitrary but consistent),
# pad with NaN where group has fewer animals; final row labelled 'SD' with group SD
# ---------------------------
group_order = ["Control", "rGOPEI", "Stimulation", "rGOPEI Stimulation"]
per_animal_means = df.groupby(["animal","group"]).agg({
    "R_count_over_DAPI": "mean",
    "R_area_over_DAPI": "mean"
}).reset_index()

def build_wide_table(metric):
    # collect lists per group (each value = mean per animal)
    gdict = {}
    max_len = 0
    for g in group_order:
        arr = per_animal_means.loc[per_animal_means["group"]==g, metric].dropna().tolist()
        gdict[g] = arr
        max_len = max(max_len, len(arr))
    # pad
    for g in gdict:
        vals = gdict[g]
        if len(vals) < max_len:
            vals = vals + [np.nan] * (max_len - len(vals))
        gdict[g] = vals
    # build DataFrame with index 1..max_len and then 'SD'
    table = pd.DataFrame(gdict)
    table.index = list(range(1, max_len+1))
    # compute SD (sample sd ddof=1) on columns
    sd_row = table.astype(float).std(axis=0, ddof=1)
    sd_df = pd.DataFrame([sd_row.values], columns=table.columns, index=["SD"])
    final = pd.concat([table, sd_df], axis=0)
    return final

wide_R_count = build_wide_table("R_count_over_DAPI")
wide_R_area  = build_wide_table("R_area_over_DAPI")

# Save wide tables into Excel
with pd.ExcelWriter(excel_path, mode="a", engine="openpyxl", if_sheet_exists="replace") as writer:
    wide_R_count.to_excel(writer, sheet_name="PerAnimal_R_count", index=True, index_label="")
    wide_R_area.to_excel(writer, sheet_name="PerAnimal_R_area", index=True, index_label="")

# Also save per-animal mean tidy table
with pd.ExcelWriter(excel_path, mode="a", engine="openpyxl", if_sheet_exists="replace") as writer:
    per_animal_means.to_excel(writer, sheet_name="PerAnimalMeans", index=False)

# ---------------------------
# Step 4: Statistical testing
# For each ratio table we will:
#  - compute normality per group (Shapiro)
#  - compute Levene variance test
#  - overall test: ANOVA if (all groups normal and lev_p>0.05), else Kruskal-Wallis
#  - pairwise comparisons: decide per pair which test to use according to flowchart, run it, record stat + p
# ---------------------------
from scipy.stats import kruskal, shapiro, levene, ttest_ind, f_oneway, mannwhitneyu
import pandas as pd
import numpy as np

def run_stats_and_pairwise(df_per_animal_mean, metric_name):
    # df_per_animal_mean: tidy per-animal means with columns ['animal', 'group', metric_name]
    results = {}
    # prepare groups as arrays of per-animal means
    groups_data = {}
    for g in group_order:
        arr = df_per_animal_mean.loc[df_per_animal_mean["group"]==g, metric_name].dropna().values
        groups_data[g] = arr

    # normality per group (Shapiro) - only if n>=3
    normality = {}
    for g, arr in groups_data.items():
        if len(arr) >= 3:
            normality[g] = float(shapiro(arr)[1])
        else:
            normality[g] = np.nan

    # Levene (need at least 2 groups with >=2)
    valid_groups_for_levene = [v for v in groups_data.values() if len(v) >= 2]
    if len(valid_groups_for_levene) >= 2:
        lev_stat, lev_p = levene(*valid_groups_for_levene)
    else:
        lev_stat, lev_p = np.nan, np.nan

    # overall test
    nonempty_groups = [v for v in groups_data.values() if len(v) > 0]
    if len(nonempty_groups) < 2:
        overall_test = {"test": None, "stat": np.nan, "p": np.nan}
    else:
        normals = [normality[g] for g in group_order if not np.isnan(normality[g])]
        all_normal = all([p > 0.05 for p in normals]) if normals else False
        equal_var = (not np.isnan(lev_p)) and (lev_p > 0.05)
        if all_normal and equal_var:
            stat, p = f_oneway(*[groups_data[g] for g in group_order if len(groups_data[g])>0])
            overall_test = {"test": "ANOVA", "stat": float(stat), "p": float(p)}
        else:
            stat, p = kruskal(*[groups_data[g] for g in group_order if len(groups_data[g])>0])
            overall_test = {"test": "Kruskal-Wallis", "stat": float(stat), "p": float(p)}

    # pairwise comparisons
    pairwise = []
    existing_groups = [g for g in group_order if len(groups_data[g])>0]
    for i in range(len(existing_groups)):
        for j in range(i+1, len(existing_groups)):
            g1 = existing_groups[i]; g2 = existing_groups[j]
            d1 = groups_data[g1]; d2 = groups_data[g2]

            g1_normal = (len(d1) >= 3 and shapiro(d1)[1] > 0.05)
            g2_normal = (len(d2) >= 3 and shapiro(d2)[1] > 0.05)
            lev_ok = True
            try:
                lev_stat_pair, lev_p_pair = levene(d1, d2)
                lev_ok = (lev_p_pair > 0.05)
            except Exception:
                lev_ok = False

            if g1_normal and g2_normal:
                if lev_ok:
                    stat, p = ttest_ind(d1, d2, equal_var=True)
                    test_used = "Student t-test"
                else:
                    stat, p = ttest_ind(d1, d2, equal_var=False)
                    test_used = "Welch t-test"
            else:
                if len(d1)>0 and len(d2)>0:
                    stat, p = mannwhitneyu(d1, d2, alternative="two-sided")
                else:
                    stat, p = np.nan, np.nan
                test_used = "Mann-Whitney U"

            pairwise.append({
                "metric": metric_name,
                "group1": g1,
                "group2": g2,
                "n1": len(d1),
                "n2": len(d2),
                "statistic": float(stat) if not (stat is None) and not np.isnan(stat) else np.nan,
                "p_value": float(p) if not (p is None) and not np.isnan(p) else np.nan,
                "test_used": test_used
            })

    return {
        "normality_p": normality,
        "levene_p": lev_p,
        "overall_test": overall_test,
        "pairwise": pd.DataFrame(pairwise)
    }

# --- Prepare tidy per-animal table ---
per_animal_tidy = per_animal_means.copy()  # columns: animal, group, R_count_over_DAPI, R_area_over_DAPI

R_res = run_stats_and_pairwise(
    per_animal_tidy[["animal","group","R_count_over_DAPI"]],
    "R_count_over_DAPI"
)
G_res = run_stats_and_pairwise(
    per_animal_tidy[["animal","group","R_area_over_DAPI"]],
    "R_area_over_DAPI"
)

# --- Save all outputs to Excel ---
with pd.ExcelWriter(excel_path, mode="a", engine="openpyxl", if_sheet_exists="replace") as writer:
    # overall
    pd.DataFrame([R_res["overall_test"]]).to_excel(writer, sheet_name="Overall_R_count", index=False)
    pd.DataFrame([G_res["overall_test"]]).to_excel(writer, sheet_name="Overall_R_area", index=False)

    # normality
    pd.DataFrame.from_dict(R_res["normality_p"], orient="index", columns=["p_value"]).to_excel(writer, sheet_name="Normality_R_count")
    pd.DataFrame.from_dict(G_res["normality_p"], orient="index", columns=["p_value"]).to_excel(writer, sheet_name="Normality_R_area")

    # Levene
    pd.DataFrame({"levene_p_R_count":[R_res["levene_p"]]}).to_excel(writer, sheet_name="Levene_R_count", index=False)
    pd.DataFrame({"levene_p_R_area":[G_res["levene_p"]]}).to_excel(writer, sheet_name="Levene_R_area", index=False)

    # pairwise
    R_res["pairwise"].to_excel(writer, sheet_name="Pairwise_R_count", index=False)
    G_res["pairwise"].to_excel(writer, sheet_name="Pairwise_R_area", index=False)
print("✅ Statistics sheets created.")

# ---------------------------
# Step 5: Plot pairwise histograms and boxplots and export graphs
# Save graphs into out_folder (Statistic_graph)
# We'll create one subfolder per metric
# ---------------------------
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.stats import shapiro, ttest_ind, mannwhitneyu

# --- Utility function to get stars for p-value ---
def pval_to_stars(p):
    if p <= 0.001:
        return '***'
    elif p <= 0.01:
        return '**'
    elif p <= 0.05:
        return '*'
    else:
        return ''

# --- Function to plot histogram + boxplot for each pair ---
def plot_pairwise_and_save(pairwise_df, df_per_animal_mean, metric_name, out_folder):
    """
    pairwise_df: DataFrame with columns ['group1','group2','p_value','test_used']
    df_per_animal_mean: per-animal tidy DataFrame with columns ['animal','group', metric_name]
    metric_name: string, name of column to plot
    out_folder: Path to save images
    """
    out_folder.mkdir(parents=True, exist_ok=True)
    group_order = df_per_animal_mean["group"].unique().tolist()

    for _, row in pairwise_df.iterrows():
        g1 = row['group1']
        g2 = row['group2']
        pval = row['p_value']

        # get per-animal values
        d1 = df_per_animal_mean.loc[df_per_animal_mean["group"]==g1, metric_name].dropna().values
        d2 = df_per_animal_mean.loc[df_per_animal_mean["group"]==g2, metric_name].dropna().values

        pair_data = [d1, d2]
        pair_means = [np.nanmean(d) for d in pair_data]
        pair_sds = [np.nanstd(d, ddof=1) for d in pair_data]

        # --- Create combined figure ---
        fig, axs = plt.subplots(1, 2, figsize=(12, 5))

        # Histogram/barplot
        bars = axs[0].bar([g1,g2], pair_means, yerr=pair_sds, capsize=8, color=['#4C72B0', '#55A868'], alpha=0.8)
        axs[0].set_ylabel(metric_name)
        axs[0].spines['top'].set_visible(False)
        axs[0].spines['right'].set_visible(False)
        # Add stars
        star = pval_to_stars(pval)
        if star:
            y_max = max(pair_means) + max(pair_sds)*1.2
            axs[0].plot([0,0,1,1],[y_max]*4,'k-')
            axs[0].text(0.5, y_max*1.05, star, ha='center', fontsize=14)

        # Boxplot
        bp = axs[1].boxplot(pair_data, labels=[g1,g2], patch_artist=True,
                            boxprops=dict(facecolor='#B0C4DE', color='k'),
                            medianprops=dict(color='red'))
        axs[1].set_ylabel(metric_name)
        axs[1].spines['top'].set_visible(False)
        axs[1].spines['right'].set_visible(False)

        # Save figure
        fig_path = out_folder / f"{metric_name}_{g1}_vs_{g2}.png"
        fig.savefig(fig_path, dpi=300)
        plt.close(fig)

# --- Example usage ---
# Make sure the metric columns exist in per_animal_means
# For R_count_over_DAPI
plot_pairwise_and_save(
    R_res["pairwise"], 
    per_animal_means,                # keep original column names
    "R_count_over_DAPI",             # must match the DataFrame column
    out_folder / "R_count"
)

# For R_area_over_DAPI
plot_pairwise_and_save(
    G_res["pairwise"], 
    per_animal_means,
    "R_area_over_DAPI",
    out_folder / "R_area"
)

# ---------------------------
# Step 6: Save all outputs into Excel (consolidated)
# We'll create/replace sheets: Ratios (done), Ratios_WithFlags (done), Outliers (done),
# PerAnimalMeans (done), PerAnimal_R_count (done), PerAnimal_R_area (done),
# Overall & Pairwise (done), and also save pairwise CSVs if desired.
# ---------------------------
# Already wrote several sheets above; re-open and write pairwise into Excel too
with pd.ExcelWriter(excel_path, mode="a", engine="openpyxl", if_sheet_exists="replace") as writer:
    R_res["pairwise"].to_excel(writer, sheet_name="Pairwise_R_count", index=False)
    G_res["pairwise"].to_excel(writer, sheet_name="Pairwise_R_area", index=False)
    pd.DataFrame([R_res["overall_test"]]).to_excel(writer, sheet_name="Overall_R_count", index=False)
    pd.DataFrame([G_res["overall_test"]]).to_excel(writer, sheet_name="Overall_R_area", index=False)
    # Also the per-animal mean tidy and the wide tables
    per_animal_means.to_excel(writer, sheet_name="PerAnimalMeans", index=False)
    wide_R_count.to_excel(writer, sheet_name="PerAnimal_R_count", index=True, index_label="")
    wide_R_area.to_excel(writer, sheet_name="PerAnimal_R_area", index=True, index_label="")

print("✅ All finished.")
print("Files written:")
print(" - Excel:", excel_path)
print(" - Graphs folder:", out_folder)
