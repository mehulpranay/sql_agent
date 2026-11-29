"""Compare runs on the 50 convention questions (all 50 failed in full_v2a on the dev db).

    python compare_conv.py --run runs_eval/conv_1 [--control runs_eval/ctrl_1]

Each run must already be scored with score_per_question.py (needs official_per_question.csv).
Reports dev-db passes (original_db_only) and Official: Variant dbs passes per group.
"Targeted" = groups the new rules address. "Not targeted" = groups the rules do NOT address, which act
as a placebo: they should stay failing, and any that flip show the size of run-to-run noise.
"""
import argparse, csv, os

GROUPS = {
    "targeted: extra columns":      [80,133,227,228,255,396,447,463,465,466,467,468,494,522,530,566,580,581,651,743,768,769,867],
    "targeted: LEFT JOIN":          [309,369,375,525,883,884,885],
    "targeted: COUNT(DISTINCT)":    [537,687,942,943],
    "targeted: name instead of id": [121,122,997],
    "not targeted: DISTINCT":       [37,38,645,998,999],
    "not targeted: group by name":  [469,471,472],
    "not targeted: EXCEPT":         [635,636],
    "not targeted: LIKE/NOT NULL":  [724,725,797],
}

def load(run):
    p = os.path.join(run, "official_per_question.csv")
    with open(p, encoding="utf-8-sig") as f:
        return {int(r["idx"]): r for r in csv.DictReader(f)}

def row(d, ids):
    dev = sum(int(d[i]["original_db_only"]) for i in ids if i in d)
    var = sum(int(d[i]["official_keep_distinct"]) for i in ids if i in d)
    return dev, var

ap = argparse.ArgumentParser()
ap.add_argument("--run", required=True)
ap.add_argument("--control", default=None)
a = ap.parse_args()
runs = [("new prompt", load(a.run))]
if a.control:
    runs.append(("control", load(a.control)))

head = f"{'group':32s} {'n':>3s}"
for name, _ in runs:
    head += f" | {name + ' dev':>15s} {name + ' variant':>18s}"
print(head)
tot = {n: [0, 0] for n, _ in runs}
for g, ids in GROUPS.items():
    line = f"{g:32s} {len(ids):3d}"
    for name, d in runs:
        dev, var = row(d, ids)
        tot[name][0] += dev; tot[name][1] += var
        line += f" | {dev:15d} {var:18d}"
    print(line)
n = sum(len(v) for v in GROUPS.values())
line = f"{'all 50':32s} {n:3d}"
for name, _ in runs:
    line += f" | {tot[name][0]:15d} {tot[name][1]:18d}"
print(line)
