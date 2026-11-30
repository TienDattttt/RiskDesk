"""Read-only evidence audit; no model training or derived labels written."""
import csv
import hashlib
import io
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

SOURCE = Path('F:/FinGuard/data/american_bankruptcy.csv')
OUT = Path(__file__).parent / 'event-evidence-audit.json'
CACHE = Path(os.environ['TEMP']) / 'riskdesk-bankruptcy-evidence'
CACHE.mkdir(exist_ok=True)

def fetch(url):
    return urlopen(Request(url, headers={'User-Agent': 'RiskDesk-evidence-audit'}), timeout=60).read()

with SOURCE.open(encoding='utf-8-sig', newline='') as f:
    rows = list(csv.DictReader(f))
companies = defaultdict(list)
for row in rows:
    companies[row['company_name']].append(row)
failed = {k: v for k, v in companies.items() if v[0]['status_label'] == 'failed'}
alive = {k: v for k, v in companies.items() if v[0]['status_label'] == 'alive'}
year_counts = Counter(int(r['year']) for r in rows)
failed_last = Counter(max(int(r['year']) for r in v) for v in failed.values())
# Table 1 of DOI 10.3390/fi14080244, all twenty years, not fitted to the CSV.
paper_totals = [5308,5226,4897,4651,4417,4348,4205,4128,4009,3857,
                3743,3625,3513,3485,3484,3504,3354,3191,3014,2723]
paper_failures = [3,7,10,17,29,46,40,51,59,58,23,35,25,26,28,33,33,29,21,36]
table = [dict(paper_event_year=y+1, csv_feature_year=y,
              paper_total=paper_totals[y-1999], csv_total=year_counts[y],
              paper_failures=paper_failures[y-1999], failed_last_year_count=failed_last[y])
         for y in range(1999,2019)]

commit = '7f56a80b73c2f32582fcc01d28acb6adc665ae40'
original_url = f'https://raw.githubusercontent.com/sowide/bankruptcy_dataset/{commit}/american_bankruptcy_dataset.csv'
original_bytes = fetch(original_url)
(CACHE / 'original-2022.csv').write_bytes(original_bytes)
original = list(csv.DictReader(io.StringIO(original_bytes.decode('utf-8-sig'))))
orig_map = {(r['company_name'],int(float(r['year']))):r for r in original}
local_map = {(r['company_name'],int(float(r['year']))):r for r in rows}
common = orig_map.keys() & local_map.keys()
label_diff = sum(orig_map[k]['status_label'] != local_map[k]['status_label'] for k in common)
max_abs_diff = 0.0
over_tolerance = 0
for key in common:
    for col in (f'X{i}' for i in range(1,19)):
        diff = abs(float(orig_map[key][col]) - float(local_map[key][col]))
        max_abs_diff = max(max_abs_diff,diff)
        over_tolerance += diff > 0.00050001

zip_stats = []
zip_commit = '8bcd8db3b432b1fa6d65e26753b5c9fc6567438d'
zip_url = f'https://raw.githubusercontent.com/sowide/bankruptcy_dataset/{zip_commit}/dataset_paper.zip'
zip_path = CACHE / 'dataset_paper.zip'
expected_zip_hash = '86d6ec8c34f1cb17e4acb5429fc02ca62988abfb621149a4ce0c4122a4f6983c'
if not zip_path.exists():
    zip_path.write_bytes(fetch(zip_url))
if hashlib.sha256(zip_path.read_bytes()).hexdigest() != expected_zip_hash:
    raise ValueError('Author ZIP differs from audited release')
with ZipFile(CACHE / 'dataset_paper.zip') as z:
    for name in z.namelist():
        if name.split('/')[-1].startswith('financial_') and name.endswith('.csv'):
            with z.open(name) as f:
                zr = list(csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig')))
            zip_stats.append(dict(file=name, rows=len(zr), labels=dict(Counter(r['status_label'] for r in zr)),
                                  year_min=min(int(float(r['fyear'])) for r in zr),
                                  year_max=max(int(float(r['fyear'])) for r in zr),
                                  identifier_examples=[r['cik'] for r in zr[:2]],
                                  fields=list(zr[0])))

result = dict(
    source=str(SOURCE),sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
    rows=len(rows),companies=len(companies),failed_companies=len(failed),
    row_labels=dict(Counter(r['status_label'] for r in rows)),
    mixed_label_companies=sum(len({r['status_label'] for r in v})>1 for v in companies.values()),
    duplicate_keys=len(rows)-len(local_map),fields=list(rows[0]),
    missing_calendar_year_companies=sum(len(v)!=max(int(r['year']) for r in v)-min(int(r['year']) for r in v)+1 for v in companies.values()),
    failed_last_year_2018=failed_last[2018],
    alive_last_year_before_2018=sum(max(int(r['year']) for r in v)<2018 for v in alive.values()),
    paper_table_all_totals_match=all(r['paper_total']==r['csv_total'] for r in table),
    paper_table_all_failures_match=all(r['paper_failures']==r['failed_last_year_count'] for r in table),
    paper_table=table,
    original_comparison=dict(url=original_url,commit=commit,
        sha256=hashlib.sha256(original_bytes).hexdigest(),rows=len(original),
        key_sets_equal=orig_map.keys()==local_map.keys(),label_differences=label_diff,
        numeric_max_abs_difference=max_abs_diff,numeric_cells_over_0_0005=over_tolerance),
    authors_zip_sha256=hashlib.sha256((CACHE/'dataset_paper.zip').read_bytes()).hexdigest(),
    authors_zip_url=zip_url,
    authors_zip_financial_files=zip_stats,
    assessment='Aggregate consistency supports inferred event-year benchmark. No independent company-level legal-event dates or publication timestamps verified.'
)
OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k not in {'paper_table','authors_zip_financial_files'}},ensure_ascii=False,indent=2))
print(json.dumps([{k:v for k,v in s.items() if k!='fields'} for s in zip_stats],indent=2))
