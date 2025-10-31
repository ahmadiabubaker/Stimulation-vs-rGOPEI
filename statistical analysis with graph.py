import os
import pandas as pd
import numpy as np
from scipy.stats import shapiro, levene, f_oneway, kruskal, mannwhitneyu
import scikit_posthocs as sp
from statsmodels.stats.multicomp import pairwise_tukeyhsd
import matplotlib.pyplot as plt
from pathlib import Path

# --- Ask user for source file and export folder ---
from tkinter import Tk, filedialog
from pathlib import Path

root = Tk()
root.withdraw()  # Hide main window

# Select source Excel file
source_file = Path(filedialog.askopenfilename(title="Select source Excel file",
                                              filetypes=[("Excel files", "*.xlsx *.xls")]))

# Select export folder
export_dir = Path(filedialog.askdirectory(title="Select export folder"))

# Create output folder for graphs
out_folder = export_dir / "statistic_graph"
out_folder.mkdir(exist_ok=True)


# --- Load data ---
df = pd.read_excel(source_file, sheet_name="Raw_data")

# --- Assign group based on animal ---
def extract_animal(filename):
    import re
    m = re.search(r"(sm\d+)", filename.lower())
    return m.group(1) if m else None

def assign_group(animal):
    if animal is None:
        return None
    num = int(animal[2:])  # smXX -> XX
    if 51 <= num <= 58:
        return "Control"
    elif 59 <= num <= 65:
        return "rGOPEI"
    elif 66 <= num <= 72:
        return "Stimulation"
    elif 73 <= num <= 78:
        return "rGOPEI Stimulation"
    return None

df['animal'] = df['filename'].apply(extract_animal)
df['group'] = df['animal'].apply(assign_group)

# --- Step 1: Calculate Red/B and Green/B ratios ---
df['R_B_ratio'] = df['R_area_%'] / df['B_area_%']
df['G_B_ratio'] = df['G_area_%'] / df['B_area_%']

with pd.ExcelWriter(source_file, mode="a", engine="openpyxl",if_sheet_exists="replace") as writer:
    df[['animal','group','R_B_ratio','G_B_ratio']].to_excel(writer, sheet_name="Ratios", index=False)
print("✅ Ratios tab created")

# --- Step 2: Detect outliers within each group using Mann-Whitney per animal repeat ---
outlier_results = []
group_order = ["Control", "rGOPEI", "Stimulation", "rGOPEI Stimulation"]

for ratio_col in ['R_B_ratio','G_B_ratio']:
    for group in group_order:
        group_df = df.loc[df['group'] == group, ['animal', ratio_col]].dropna()
        values = group_df[ratio_col].values
        if len(values) >= 3:
            # Simple Shapiro for normality
            stat, p = shapiro(values)
            p = round(p, 2)  # Keep only 2 decimal points
            # Outlier detection: mean ± 2*std
            mean_val = np.mean(values)
            std_val = np.std(values)
            for idx, row in group_df.iterrows():
                val = row[ratio_col]
                is_outlier = (val < mean_val - 2*std_val) or (val > mean_val + 2*std_val)
                outlier_results.append({
                    'animal': row['animal'],       # Add animal ID
                    'group': group,
                    'ratio': ratio_col,
                    'value': val,
                    'is_outlier': bool(is_outlier),
                    'p_value': p
                })

outlier_df = pd.DataFrame(outlier_results)

# --- Save to Excel ---
with pd.ExcelWriter(source_file, mode="a", engine="openpyxl",if_sheet_exists="replace") as writer:
    outlier_df.to_excel(writer, sheet_name="Outliers", index=False)

print("✅ Outliers tab created")

# --- Step 3: Average ratio per animal ---
per_animal = df.groupby(['animal','group'], as_index=False)[['R_B_ratio','G_B_ratio']].mean()

def build_avg_table(col_name):
    table_dict = {}
    max_len = 0
    for g in group_order:
        vals = per_animal.loc[per_animal['group']==g, col_name].tolist()
        table_dict[g] = vals
        max_len = max(max_len, len(vals))
    for g in group_order:
        vals = table_dict[g]
        if len(vals) < max_len:
            vals = vals + [np.nan]*(max_len-len(vals))
        table_dict[g] = vals
    table = pd.DataFrame(table_dict)
    # Add SD row
    sd_row = pd.DataFrame([table.std(skipna=True)], index=["SD"])
    final_table = pd.concat([table, sd_row], axis=0)
    return final_table

R_table = build_avg_table('R_B_ratio')
G_table = build_avg_table('G_B_ratio')
with pd.ExcelWriter(source_file, mode="a", engine="openpyxl",if_sheet_exists="replace") as writer:
    R_table.to_excel(writer, sheet_name="Avg_R_B", index=True, index_label="")
    G_table.to_excel(writer, sheet_name="Avg_G_B", index=True, index_label="")
print("✅ Avg tables created")

# --- Step 4: Statistics (ANOVA/Kruskal + posthoc) ---
def round_val(x):
    return round(x, 2) if not pd.isna(x) else np.nan

def compute_stats(df_table, col_order):
    groups_list = [df_table[g].dropna().values for g in col_order]
    # Normality & homogeneity
    normality = [shapiro(vals)[1] if len(vals) >= 3 else np.nan for vals in groups_list]
    lev_stat, lev_p = levene(*groups_list)
    assumptions_ok = all([p > 0.05 for p in normality if not np.isnan(p)]) and lev_p > 0.05

    if assumptions_ok:
        stat, p = f_oneway(*groups_list)
        stat, p = round_val(stat), round_val(p)
        test_name = "ANOVA"

        # Tukey HSD posthoc
        tidy_data = pd.DataFrame(columns=['ratio', 'group'])
        for g, vals in zip(col_order, groups_list):
            tidy_data = pd.concat([tidy_data, pd.DataFrame({'ratio': vals, 'group': [g]*len(vals)})], ignore_index=True)
        tukey = pairwise_tukeyhsd(endog=tidy_data['ratio'], groups=tidy_data['group'], alpha=0.05)
        posthoc_df = pd.DataFrame(tukey.summary().data[1:], columns=tukey.summary().data[0])
        posthoc_df = posthoc_df.applymap(lambda x: round_val(x) if isinstance(x, (float,int)) else x)
    else:
        stat, p = kruskal(*groups_list)
        stat, p = round_val(stat), round_val(p)
        test_name = "Kruskal-Wallis"

        tidy_data = pd.DataFrame(columns=['ratio', 'group'])
        for g, vals in zip(col_order, groups_list):
            tidy_data = pd.concat([tidy_data, pd.DataFrame({'ratio': vals, 'group': [g]*len(vals)})], ignore_index=True)

        posthoc_matrix = sp.posthoc_dunn(tidy_data, val_col='ratio', group_col='group', p_adjust='bonferroni')
        posthoc_rows = []
        for i, g1 in enumerate(col_order):
            for j, g2 in enumerate(col_order):
                if j > i:
                    posthoc_rows.append({'Group1': g1, 'Group2': g2, 'p_adj': round_val(posthoc_matrix.loc[g1, g2])})
        posthoc_df = pd.DataFrame(posthoc_rows)

    return test_name, stat, p, posthoc_df

R_test_name, R_stat, R_p, R_posthoc = compute_stats(R_table, group_order)
G_test_name, G_stat, G_p, G_posthoc = compute_stats(G_table, group_order)

with pd.ExcelWriter(source_file, mode="a", engine="openpyxl",if_sheet_exists="replace") as writer:
    pd.DataFrame({"Test": [R_test_name], "Statistic": [R_stat], "p-value": [R_p]}).to_excel(writer, sheet_name="R_Stats", index=False)
    R_posthoc.to_excel(writer, sheet_name="R_Posthoc", index=False)
    pd.DataFrame({"Test": [G_test_name], "Statistic": [G_stat], "p-value": [G_p]}).to_excel(writer, sheet_name="G_Stats", index=False)
    G_posthoc.to_excel(writer, sheet_name="G_Posthoc", index=False)
print("✅ Statistics tabs created")

# --- Step 5: Mann-Whitney U ---
def compute_mwu(df_table, col_order):
    results = []
    groups_list = [df_table[g].dropna().values for g in col_order]
    for i in range(len(col_order)):
        for j in range(i + 1, len(col_order)):
            g1, g2 = col_order[i], col_order[j]
            if len(groups_list[i]) > 0 and len(groups_list[j]) > 0:
                stat, p = mannwhitneyu(groups_list[i], groups_list[j], alternative='two-sided')
                results.append({'group1': g1, 'group2': g2, 'U_stat': round_val(stat), 'p_value': round_val(p)})
            else:
                results.append({'group1': g1, 'group2': g2, 'U_stat': np.nan, 'p_value': np.nan})
    return pd.DataFrame(results)

R_mwu = compute_mwu(R_table, group_order)
G_mwu = compute_mwu(G_table, group_order)

with pd.ExcelWriter(source_file, mode="a", engine="openpyxl",if_sheet_exists="replace") as writer:
    R_mwu.to_excel(writer, sheet_name="R_MWU", index=False)
    G_mwu.to_excel(writer, sheet_name="G_MWU", index=False)
print("✅ Mann-Whitney tabs created")

# --- Step 6: Plot histogram and boxplot with significance ---
def add_significance_bar(ax, x1, x2, y, pval):
    """Draws a significance bar between two groups."""
    ax.plot([x1, x1, x2, x2], [y, y+0.02*y, y+0.02*y, y], lw=1.5, c='k')
    ax.text((x1+x2)*0.5, y+0.03*y, f"p={pval:.2f}", ha='center', va='bottom', fontsize=12, color='red')

for df_mwu, ratio_name in zip([R_mwu, G_mwu], ['R_B_ratio', 'G_B_ratio']):
    df_group_plot = {g: R_table[g] if ratio_name == 'R_B_ratio' else G_table[g] for g in group_order}
    for _, row in df_mwu.iterrows():
        g1 = row['group1']
        g2 = row['group2']
        pval = row['p_value']
        pair_groups = [g1, g2]
        pair_data = [df_group_plot[g].dropna().values for g in pair_groups]
        pair_means = [np.nanmean(d) for d in pair_data]
        pair_sds = [np.nanstd(d, ddof=1) for d in pair_data]

        # Histogram
        fig, ax = plt.subplots(figsize=(6, 5))
        bars = ax.bar(pair_groups, pair_means, yerr=pair_sds, capsize=8,
                      color=['#4C72B0', '#55A868'], alpha=0.8)
        ax.set_ylabel(f"Area ratio {ratio_name}")
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)

        if pval <= 0.05:
            y_pos = max(pair_means) + max(pair_sds) * 1.3
            add_significance_bar(ax, 0, 1, y_pos, pval)

        hist_path = out_folder / f"hist_{ratio_name}_{g1}_vs_{g2}.png"
        fig.savefig(hist_path)
        plt.close(fig)

        # Boxplot
        fig, ax = plt.subplots(figsize=(6, 5))
        bp = ax.boxplot(pair_data, labels=pair_groups, patch_artist=True,
                        boxprops=dict(facecolor='#B0C4DE', color='k'),
                        medianprops=dict(color='red'))
        ax.set_ylabel(f"Area ratio {ratio_name}")
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)

        if pval <= 0.05:
            y_pos = max([max(d) for d in pair_data]) * 1.1
            add_significance_bar(ax, 1, 2, y_pos, pval)

        box_path = out_folder / f"box_{ratio_name}_{g1}_vs_{g2}.png"
        fig.savefig(box_path)
        plt.close(fig)

print("✅ All plots saved in", out_folder)
