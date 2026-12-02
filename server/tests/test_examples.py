"""Every document in examples/ shows without errors and renders to PDF and HTML
(the Phase 2 acceptance test: a lecture chapter rebuilt as a napkin document)."""

from pathlib import Path

import pytest

from napkin import paths

EXAMPLES = sorted((Path(__file__).parents[2] / "examples").glob("*.md"))


@pytest.mark.parametrize("doc", EXAMPLES, ids=lambda p: p.stem)
async def test_document(doc, runtime, tmp_path):
    result = (await runtime.session.show(doc.read_text())).text
    assert not [line for line in result.splitlines() if line.startswith("error")], result
    pdf = tmp_path / f"{doc.stem}.pdf"
    assert (await runtime.exporter.export(runtime.session, "board", "pdf", str(pdf))).startswith(
        "saved")
    assert pdf.read_bytes().startswith(b"%PDF")
    if (paths.renderer_dir() / "napkin-standalone.js").is_file():
        html = tmp_path / f"{doc.stem}.html"
        await runtime.exporter.export(runtime.session, "board", "html", str(html))
        assert "<napkin-view" in html.read_text()


async def test_markdown_round_trip(runtime):
    doc = EXAMPLES[0].read_text()
    await runtime.session.show(doc)
    saved = runtime.session.markdown()
    blocks_before = [b.id for b in runtime.session.blocks]
    await runtime.session.show(saved)
    assert [b.id for b in runtime.session.blocks] == blocks_before
    assert runtime.session.theme.decimal == "comma"
