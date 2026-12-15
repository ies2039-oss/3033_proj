"""Fetch supplementary examples from publishers, outside the benchmark index."""

import csv
import io
import json
import re
from pathlib import Path
import sys
from urllib.request import urlopen
from zipfile import ZipFile

PDFS = {
    "AmesHousing-reference": "https://cran.r-project.org/web/packages/AmesHousing/AmesHousing.pdf",
    "XGBoost": "https://arxiv.org/pdf/1603.02754",
    "CatBoost": "https://arxiv.org/pdf/1706.09516",
    "ISLP-python": "https://hastie.su.domains/ISLP/ISLP_website.pdf.download.html",
    "Bike-Forecasting-Feature-Engineering": "https://cs229.stanford.edu/proj2014/"
        "Jimmy%20Du%2C%20Rolland%20He%2C%20Zhivko%20Zhechev%2C%20Forecasting%20Bike%20Rental%20Demand.pdf",
}


def fetch(url):
    with urlopen(url, timeout=45) as response:
        return response.read(40_000_000)


def housing_csv(raw):
    """OpenML 42165 is dense ARFF with '?' denoting missing entries."""
    header = []
    lines = iter(raw.decode().splitlines())
    for line in lines:
        if line.lower().startswith("@attribute "):
            header.append(line.split()[1].strip("'"))
        if line.lower() == "@data":
            break
    rows = [row for row in csv.reader(lines, quotechar="'") if row]
    if len(rows) != 1460 or len(header) != 81 or any(len(row) != 81 for row in rows):
        raise ValueError("unexpected OpenML dataset shape")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if v == "?" else v for v in row])
    return out.getvalue().encode()


def download(name):
    if name == "bike_demand.csv":
        raw = fetch("https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip")
        return ZipFile(io.BytesIO(raw)).read("hour.csv")
    if name.endswith(".csv"):
        meta = json.loads(fetch("https://www.openml.org/api/v1/json/data/42165"))
        file_id = int(meta["data_set_description"]["file_id"])
        return housing_csv(fetch(f"https://www.openml.org/data/v1/download/{file_id}"))
    data = fetch(PDFS[name[:-4]])
    if name == "ISLP-python.pdf" and not data.startswith(b"%PDF-"):
        # The publisher uses an HTML meta refresh instead of an HTTP redirect.
        link = re.search(rb"https://drive[.]google[.]com/uc[?]export=download&id=[A-Za-z0-9_-]+", data)
        if not link:
            raise ValueError("ISLP publisher link changed")
        data = fetch(link[0].decode("ascii"))
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        raise ValueError("publisher did not return a complete PDF")
    return data


def stage(base):
    for name in ["bike_demand.csv", "house_prices_openml_train.csv", *(n+".pdf" for n in PDFS)]:
        target = base / ("pdf" if name.endswith(".pdf") else "analysis-inputs") / name
        target.parent.mkdir(exist_ok=True)
        if target.exists():
            continue
        try:
            temp = target.with_suffix(".part")
            temp.write_bytes(download(name))
            temp.replace(target)
        except Exception as exc:
            print(f"Optional {name} unavailable ({exc}). Rerun to retry.", file=sys.stderr)


if __name__ == "__main__":
    stage(Path(sys.argv[1]))
