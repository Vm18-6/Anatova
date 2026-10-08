"""The hand-over to a physician: export the material, take the corrections back, refuse the ones that change a number."""

from __future__ import annotations

import csv
import shutil

import pytest

from app.seed import review_pack
from app.services import translate


@pytest.fixture
def bundles(tmp_path, monkeypatch):
    shutil.copytree(translate.BUNDLE_DIR, tmp_path / "bundles")
    monkeypatch.setattr(translate, "BUNDLE_DIR", tmp_path / "bundles")
    return tmp_path


def test_export_writes_every_kind_of_material(bundles):
    files = {p.name: p for p in review_pack.export(bundles / "out")}
    assert {"questions.md", "drugs.md", "cases.md", "osce.md", "translations_ar.csv", "translations_ru.csv", "translations_de.csv"} <= set(files)
    q = files["questions.md"].read_text(encoding="utf-8")
    assert "Which coronary artery is most likely occluded" in q and "<- keyed" in q and "- [ ] Correct" in q
    assert "adrenaline" in files["osce.md"].read_text(encoding="utf-8").lower()
    with files["translations_ar.csv"].open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) > 1000 and set(rows[0]) == {"id", "English", "Shipped translation", "Made by", "Corrected translation", "Notes"}


def test_a_correction_is_applied_and_marked_as_curated(bundles):
    out = review_pack.export(bundles / "out")
    sheet = next(p for p in out if p.name == "translations_ar.csv")
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    target = next(r for r in rows if r["English"] == "Aspirin alone")
    target["Corrected translation"] = "الأسبرين وحده"
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    applied, rejected = review_pack.import_corrections(sheet, "ar")
    assert (applied, rejected) == (1, [])
    entry = next(e for e in translate.read_bundle("ar").values() if e["en"] == "Aspirin alone")
    assert entry["t"] == "الأسبرين وحده" and entry["by"] == "curated"


def test_a_correction_that_changes_a_number_is_refused(bundles):
    out = review_pack.export(bundles / "out")
    sheet = next(p for p in out if p.name == "translations_ru.csv")
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    target = next(r for r in rows if r["English"].startswith("Concurrent sacubitril-valsartan within 36 hours"))
    before = target["Shipped translation"]
    target["Corrected translation"] = before.replace("36", "26")
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    applied, rejected = review_pack.import_corrections(sheet, "ru")
    assert applied == 0 and len(rejected) == 1
    assert next(e for e in translate.read_bundle("ru").values() if e["en"].startswith("Concurrent sacubitril-valsartan within 36 hours"))["t"] == before
