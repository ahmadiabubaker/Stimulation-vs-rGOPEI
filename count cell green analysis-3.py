import re
from pathlib import Path
import pandas as pd

SRC = Path(r"C:\Users\Min\Desktop\Test for phyton\exports")
# find any Excel file in SRC (not just "Results")
cands = list(SRC.glob("*.xlsx")) + list(SRC.glob("*.xls")) + list(SRC.glob("*.xlsm"))
if not cands:
    raise FileNotFoundError(f"No Excel file found in {SRC}")
EXCEL = cands[0]

df = pd.read_excel(EXCEL)

# find filename-like column
file_col = None
for k in ("file name", "filename", "file", "name", "file_name"):
    for col in df.columns:
        if col.lower() == k:
            file_col = col
            break
    if file_col:
        break
if file_col is None:
    str_cols = [c for c in df.columns if df[c].dtype == object]
    if not str_cols:
        raise ValueError("No filename column found")
    file_col = str_cols[0]

# extract animal id and assign group
def extract_animal(s):
    if pd.isna(s):
        return None
    m = re.search(r"(sm0*\d+)", str(s), re.IGNORECASE)
    return m.group(1).lower() if m else None

def assign_group(animal):
    if not animal:
        return "Unknown"
    n = int(re.search(r"(\d+)", animal).group(1))
    if 51 <= n <= 58: return "Control"
    if 59 <= n <= 65: return "rGOPEI"
    if 66 <= n <= 72: return "Stimulation"
    if 73 <= n <= 78: return "rGOPEI Stimulation"
    return "Unknown"

df["animal"] = df[file_col].apply(extract_animal)
df["group"] = df["animal"].apply(assign_group)

# detect ratio columns
num_cols = df.select_dtypes(include="number").columns.tolist()
ratio_cols = [c for c in num_cols if "ratio" in c.lower() or "%" in c or "percent" in c.lower()]
if not ratio_cols:
    for c in num_cols:
        vals = df[c].dropna()
        if len(vals) and (vals.between(0, 1).mean() >= 0.8):
            ratio_cols.append(c)

# per-animal means for ratio columns
if ratio_cols:
    animal_means = df.groupby("animal")[ratio_cols].mean().reset_index()
    animal_groups = df[["animal", "group"]].drop_duplicates("animal")
    animal_means = animal_means.merge(animal_groups, on="animal", how="left")
    animal_means["ratio_mean"] = animal_means[ratio_cols].mean(axis=1)

    # Ratio_Table_By_Group: one column per group with each animal's ratio_mean
    desired = ["Control", "rGOPEI", "Stimulation", "rGOPEI Stimulation"]
    grouped = {g: animal_means.loc[animal_means["group"] == g].sort_values("animal")["ratio_mean"].tolist() for g in desired}
    maxlen = max((len(v) for v in grouped.values()), default=0)
    table = pd.DataFrame({g: (grouped[g] + [pd.NA] * (maxlen - len(grouped[g]))) for g in desired})
    # append SD row (std of per-animal means in each group)
    sd_row = {g: (pd.Series(grouped[g]).std(ddof=1) if len(grouped[g]) > 1 else (0.0 if len(grouped[g])==1 else pd.NA)) for g in desired}
    table.loc["SD"] = sd_row

    # group summary (n, mean, sd)
    summary = []
    for g in desired:
        vals = pd.Series(grouped[g]).dropna()
        summary.append({"group": g, "n_animals": int(vals.count()), "mean_ratio": float(vals.mean()) if not vals.empty else pd.NA, "sd_ratio": float(vals.std(ddof=1)) if len(vals)>1 else (0.0 if len(vals)==1 else pd.NA)})
    group_summary = pd.DataFrame(summary)

    # statistical tests (ANOVA, Kruskal-Wallis, pairwise Mann-Whitney)
    try:
        import numpy as np
        from scipy import stats
        arrays = [np.array(grouped[g]) for g in desired if len(grouped[g])>0]
        tests = {}
        if len(arrays) >= 2:
            try:
                fstat, fp = stats.f_oneway(*arrays)
                tests["ANOVA_p"] = float(fp)
            except Exception:
                tests["ANOVA_p"] = pd.NA
            try:
                kstat, kp = stats.kruskal(*arrays)
                tests["Kruskal_p"] = float(kp)
            except Exception:
                tests["Kruskal_p"] = pd.NA
        else:
            tests["ANOVA_p"] = pd.NA
            tests["Kruskal_p"] = pd.NA

        # pairwise Mann-Whitney with Bonferroni
        from itertools import combinations
        pairs = []
        combos = list(combinations(desired, 2))
        for (g1,g2) in combos:
            v1 = [float(x) for x in grouped[g1] if pd.notna(x)]
            v2 = [float(x) for x in grouped[g2] if pd.notna(x)]
            if v1 and v2:
                try:
                    u, p = stats.mannwhitneyu(v1, v2, alternative="two-sided")
                    pairs.append({"group1": g1, "group2": g2, "n1": len(v1), "n2": len(v2), "U": float(u), "p_value": float(p)})
                except Exception:
                    pairs.append({"group1": g1, "group2": g2, "n1": len(v1), "n2": len(v2), "U": pd.NA, "p_value": pd.NA})
            else:
                pairs.append({"group1": g1, "group2": g2, "n1": len(v1), "n2": len(v2), "U": pd.NA, "p_value": pd.NA})
        pairwise_df = pd.DataFrame(pairs)
        if not pairwise_df.empty:
            m = len(pairwise_df)
            pairwise_df["p_bonferroni"] = pairwise_df["p_value"].apply(lambda p: min(p*m,1.0) if pd.notna(p) else pd.NA)
    except Exception:
        tests = {"ANOVA_p": pd.NA, "Kruskal_p": pd.NA}
        pairwise_df = pd.DataFrame()

    # write sheets
    out = SRC / "Results_processed_simplified.xlsx"
    try:
        with pd.ExcelWriter(EXCEL, engine="openpyxl", mode="a", if_sheet_exists="replace") as w:
            df.to_excel(w, sheet_name="Processed", index=False)
            animal_means.to_excel(w, sheet_name="Ratio_By_Animal", index=False)
            group_summary.to_excel(w, sheet_name="Ratio_Summary", index=False)
            table.to_excel(w, sheet_name="Ratio_Table_By_Group", index=True)
            # write tests
            pd.DataFrame([tests]).to_excel(w, sheet_name="Group_Comparisons", index=False)
            pairwise_df.to_excel(w, sheet_name="Pairwise_MannWhitney", index=False)
    except Exception:
        # fallback to new file
        with pd.ExcelWriter(out, engine="openpyxl", mode="w") as w:
            df.to_excel(w, sheet_name="Processed", index=False)
            animal_means.to_excel(w, sheet_name="Ratio_By_Animal", index=False)
            group_summary.to_excel(w, sheet_name="Ratio_Summary", index=False)
            table.to_excel(w, sheet_name="Ratio_Table_By_Group", index=True)
            pd.DataFrame([tests]).to_excel(w, sheet_name="Group_Comparisons", index=False)
            pairwise_df.to_excel(w, sheet_name="Pairwise_MannWhitney", index=False)
else:
    print("No ratio-like numeric columns found; nothing to summarize.")