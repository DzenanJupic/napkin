"""The command line: rendering a document's figures for print and apps, and the catalog."""

import json
import shutil
import subprocess

import pytest

from napkin import cli

DOC = """# RC low-pass

Prose that only the whole document keeps.

```circuit
id: lowpass
netlist: |
  V1 1 0_1 5; down
  R1 1 2 1k; right
  C1 2 0 100n; down
  W 0_1 0; right
```

```math
id: tau
tex: \\tau = RC
```
"""


@pytest.fixture
def doc(tmp_path):
    path = tmp_path / "rc.md"
    path.write_text(DOC)
    return path


def test_figures_leave_the_prose_out(doc, tmp_path):
    whole, figures = tmp_path / "whole.json", tmp_path / "figures.json"
    assert cli.main(["render", str(doc), "-o", str(whole)]) == 0
    assert cli.main(["render", str(doc), "-o", str(figures), "--figures"]) == 0
    assert [i["kind"] for i in json.loads(whole.read_text())["items"]] == ["prose", "circuit", "math"]
    assert [i["id"] for i in json.loads(figures.read_text())["items"]] == ["lowpass", "tau"]


@pytest.mark.skipif(not shutil.which("pdfinfo"), reason="needs poppler's pdfinfo")
def test_figures_as_pdf_are_one_cropped_page_each(doc, tmp_path):
    pdf = tmp_path / "rc.pdf"
    assert cli.main(["render", str(doc), "-o", str(pdf), "--figures"]) == 0
    info = subprocess.run(["pdfinfo", "-f", "1", "-l", "2", str(pdf)], capture_output=True,
                          text=True, check=True).stdout
    assert "Pages:           2" in info
    # Cropped to the figure, not an A4 page (595 x 842 pt).
    width = float(info.split("Page    1 size:")[1].split()[0])
    assert width < 400


def test_catalog(capsys):
    assert cli.main(["catalog"]) == 0
    listing = capsys.readouterr().out.splitlines()
    assert listing[0].startswith("math: ") and listing[-1].startswith("document: ")
    assert cli.main(["catalog", "pinout"]) == 0
    assert "Parts: " in capsys.readouterr().out
    assert cli.main(["catalog", "nope"]) == 1
    assert capsys.readouterr().out.startswith("error: unknown kind `nope`")
