"""Headless Qt smoke; no LLM output is simulated or scored."""
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from finsec.domain.cases import ViewFilters
from finsec.gui import Window
from finsec.synthetic.generator import GeneratorSpec


@pytest.fixture
def window(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    win = Window()
    win.show()
    yield app, win
    if win.job:
        win.job.cancel.set()
        win.job.wait(15000)
        app.processEvents()
    win.close()


def sync(app, win):
    deadline = time.monotonic() + 15
    while win.job and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    assert win.job is None


def test_demo_through_actions(window, tmp_path):
    app, win = window
    win.buttons["Демо FIN-001"].click()
    sync(app, win)
    assert win.case.case_id == "FIN-001"
    assert win.timeline.rowCount() == 1000
    win.buttons["Анализ"].click()
    assert not win.buttons["Демо FIN-001"].isEnabled()
    sync(app, win)
    assert win.findings.rowCount() > 0
    win.show_finding(win.findings.index(0, 0))
    assert "Операции:" in win.fact_detail.toPlainText()
    win.buttons["Предложить материалы"].click()
    sync(app, win)
    assert win.materials.toPlainText().strip()
    win.buttons["Подтвердить материалы"].click()
    sync(app, win)
    assert win.case.selection.status == "confirmed"
    win.buttons["Запросить LLM"].click()
    sync(app, win)
    assert "MODEL_UNAVAILABLE" in win.llm.toPlainText()
    assert win.case.analysis.summary.finding_count > 0
    case, report = tmp_path / "demo.json", tmp_path / "demo.html"
    win.step(lambda _: win.service.save_case(case), preserve_materials=True)
    sync(app, win)
    win.step(lambda _: win.service.export_html(report), preserve_materials=True)
    sync(app, win)
    assert case.stat().st_size > 1000 and "<html" in report.read_text(encoding="utf-8").lower()
    win.step(lambda _: win.service.open_case(case))
    sync(app, win)
    assert win.case.case_id == "FIN-001" and win.timeline.rowCount() == 1000


def test_table_10k_and_selectable_graph(window):
    app, win = window
    win.step(lambda _: win.service.new_case("Smoke"))
    sync(app, win)
    win.step(lambda _: win.service.generate_dataset(GeneratorSpec(10000, 920)))
    sync(app, win)
    assert win.timeline.rowCount() == 10000
    assert win.timeline.data(win.timeline.index(9999, 0), Qt.ItemDataRole.DisplayRole)
    id = win.case.dataset.transactions[0].sender_id
    win.step(lambda _: win.service.get_views("dataset", ViewFilters(participant_id=id)), win.show_views, preserve_materials=True)
    sync(app, win)
    assert win.views.visible_transaction_count > 0
    assert any(item.data(0) == id for item in win.graph.scene().items())
    assert any(item.toolTip() for item in win.graph.scene().items())
    win.graph.participant.emit(id)
    assert "Участник: " + id in win.card.toPlainText()
