"""Desktop prototype for the agreed Qt feasibility check."""
from __future__ import annotations

import math
from argparse import ArgumentParser
import sys
from threading import Event

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QGraphicsEllipseItem,
    QGraphicsScene, QGraphicsView, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QPlainTextEdit, QSplitter, QTabWidget, QTableView, QVBoxLayout, QWidget,
)

from finsec.analysis.registry import CONDITIONS, DESCRIPTIONS
from finsec.application.service import CaseService
from finsec.domain.cases import ViewFilters
from finsec.domain.errors import DomainError
from finsec.domain.types import money
from finsec.presentation.names import participant_names
from finsec.synthetic.generator import GeneratorSpec
from finsec.llm.backend import LoopbackBackend
from finsec.llm.context import display

PRIORITIES = {"low": "низкий", "medium": "средний", "high": "высокий"}
STATES = {"complete": "завершён", "partial": "частичный", "error": "ошибка", "disabled": "отключено"}
CONCLUSION = {
    "not_requested": "Заключение не запрашивалось.",
    "failed": "Заключение не сформировано. Результаты Python сохранены.",
    "stale": "Материалы изменились. Прежнее заключение неактуально.",
}


def plain_label(text=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(True)
    return w


class Rows(QAbstractTableModel):
    def __init__(self, names, values=None):
        super().__init__()
        self.names = names
        self.values = values or []

    def replace(self, values):
        self.beginResetModel()
        self.values = values
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.values)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.names)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and role == Qt.ItemDataRole.DisplayRole:
            return str(self.values[index.row()][index.column()])
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.names[section]
        return None


class Job(QThread):
    result = Signal(object)
    failure = Signal(str)

    def __init__(self, action):
        super().__init__()
        self.action = action
        self.cancel = Event()

    def run(self):
        try:
            self.result.emit(self.action(self.cancel))
        except DomainError as exc:
            self.failure.emit(str(exc))
        except Exception:
            self.failure.emit("Операция не выполнена. Проверьте формат и доступность файла.")


class Graph(QGraphicsView):
    participant = Signal(str)
    LIMIT = 90

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        scale = self.transform().m11() * factor
        if 0.12 <= scale <= 8:
            self.scale(factor, factor)
        event.accept()

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item and item.data(0) is not None:
            self.participant.emit(str(item.data(0)))
        super().mousePressEvent(event)

    def redraw(self, graph):
        scene = self.scene()
        scene.clear()
        if not graph or not graph.nodes:
            scene.addSimpleText("Граф пока пуст.")
        elif len(graph.nodes) > self.LIMIT or len(graph.edges) > 400:
            scene.addSimpleText("Граф слишком велик для этого вида. Выберите участника или подтверждённые материалы.")
        else:
            n = len(graph.nodes)
            radius = max(95, 14 * n)
            points = {
                node.participant_id: QPointF(radius * math.cos(2 * math.pi * i / n),
                                            radius * math.sin(2 * math.pi * i / n))
                for i, node in enumerate(graph.nodes)
            }
            pairs = {(e.sender_id, e.receiver_id) for e in graph.edges}
            for edge in graph.edges:
                a, b = points[edge.sender_id], points[edge.receiver_id]
                dx, dy = b.x() - a.x(), b.y() - a.y()
                distance = math.hypot(dx, dy)
                if not distance:
                    continue
                x, y = dx / distance, dy / distance
                offset = 4 if (edge.receiver_id, edge.sender_id) in pairs else 0
                start = a + QPointF(12 * x - offset * y, 12 * y + offset * x)
                end = b + QPointF(-12 * x - offset * y, -12 * y + offset * x)
                color = QColor("#b7332f" if edge.finding_ids else "#72849a")
                line = scene.addLine(start.x(), start.y(), end.x(), end.y(), QPen(color, 1.5))
                line.setToolTip(f"{edge.count} оп. · {money(edge.total_minor)} ₽")
                arrow = QPolygonF([end, end - QPointF(10 * x - 4 * y, 10 * y + 4 * x),
                                   end - QPointF(10 * x + 4 * y, 10 * y - 4 * x)])
                tip = scene.addPolygon(arrow, QPen(color), QBrush(color))
                tip.setToolTip(line.toolTip())
            for node in graph.nodes:
                p = points[node.participant_id]
                item = QGraphicsEllipseItem(-11, -11, 22, 22)
                item.setPos(p)
                item.setBrush(QBrush(QColor("#2452a2")))
                item.setData(0, node.participant_id)
                scene.addItem(item)
                label = scene.addSimpleText(node.participant_id)
                label.setPos(p.x() + 13, p.y() - 11)
                label.setData(0, node.participant_id)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-24, -24, 24, 24))
        self.resetTransform()
        self.fitInView(scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)


class Window(QMainWindow):
    def __init__(self, service=None):
        super().__init__()
        self.service = service or CaseService()
        self.case = None
        self.views = None
        self.job = None
        self.setWindowTitle("Финбез • расследование")
        self.resize(1250, 770)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        bar, run = QHBoxLayout(), QHBoxLayout()
        layout.addLayout(bar)
        layout.addLayout(run)
        self.buttons = {}
        for row, name, action in (
            (bar, "Новое дело", self.new_case), (bar, "Демо FIN-001", self.demo),
            (bar, "Открыть JSON", self.open_json), (bar, "Импорт CSV", self.import_csv),
            (bar, "Синтетика", self.generate), (bar, "Сохранить JSON", self.save_json),
            (bar, "Экспорт HTML", self.export_html), (run, "Анализ", self.analyze),
            (run, "Предложить материалы", self.propose), (run, "Подтвердить материалы", self.confirm),
            (run, "Запросить LLM", self.conclude),
        ):
            button = QPushButton(name)
            button.clicked.connect(action)
            row.addWidget(button)
            self.buttons[name] = button
        self.stop = QPushButton("Отменить задачу")
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self.cancel_analysis)
        run.addWidget(self.stop)

        self.summary = plain_label("Откройте демо, сохранённое дело или создайте новое.")
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        rule_pane = QWidget()
        rule_layout = QVBoxLayout(rule_pane)
        self.rules = {}
        for id, description in DESCRIPTIONS.items():
            w = QCheckBox(f"{id}: {description}")
            self.rules[id] = w
            rule_layout.addWidget(w)
            rule_layout.addWidget(plain_label(CONDITIONS.get(id, "")))
        rule_layout.addStretch()
        self.tabs.addTab(rule_pane, "Правила")

        self.findings, self.finding_table = self.table(("ID", "Правило", "Приоритет", "Операции", "Основание"))
        self.fact_detail = QPlainTextEdit(readOnly=True)
        self.finding_table.clicked.connect(self.show_finding)
        self.tabs.addTab(self.split(self.finding_table, self.fact_detail), "Признаки")
        self.timeline, self.timeline_table = self.table(("ID", "Время UTC", "Отправитель", "Получатель", "₽", "Строки CSV", "Назначение"))
        self.tabs.addTab(self.timeline_table, "Хронология")

        graph_pane = QWidget()
        graph_layout = QVBoxLayout(graph_pane)
        f = QHBoxLayout()
        self.scope = QComboBox()
        self.scope.addItems(["Все операции", "Подтверждённые материалы"])
        self.pid = QLineEdit()
        self.pid.setPlaceholderText("ID участника (точное совпадение)")
        self.filter_button = QPushButton("Показать")
        self.filter_button.clicked.connect(self.apply_filter)
        self.pid.returnPressed.connect(self.apply_filter)
        f.addWidget(self.scope)
        f.addWidget(self.pid)
        f.addWidget(self.filter_button)
        graph_layout.addLayout(f)
        self.graph = Graph()
        self.card = QPlainTextEdit(readOnly=True)
        self.graph.participant.connect(self.show_participant)
        graph_layout.addWidget(self.split(self.graph, self.card))
        self.tabs.addTab(graph_pane, "Граф и участники")
        self.materials = QPlainTextEdit()
        self.materials.setPlaceholderText("ID операций: по одному на строку. Список можно исправить перед подтверждением.")
        self.tabs.addTab(self.materials, "Материалы")
        self.llm = QPlainTextEdit(readOnly=True)
        self.tabs.addTab(self.llm, "Заключение")
        self.enable_actions()

    @staticmethod
    def split(top, bottom):
        box = QSplitter(Qt.Orientation.Vertical)
        box.addWidget(top)
        box.addWidget(bottom)
        box.setStretchFactor(0, 3)
        box.setStretchFactor(1, 1)
        return box

    @staticmethod
    def table(headers):
        view = QTableView()
        model = Rows(headers)
        view.setModel(model)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setAlternatingRowColors(True)
        return model, view

    def enable_actions(self):
        available = self.job is None
        names = {"Новое дело", "Демо FIN-001", "Открыть JSON"}
        if self.case:
            names |= {"Импорт CSV", "Синтетика", "Сохранить JSON", "Экспорт HTML"}
            if self.case.dataset:
                names.add("Анализ")
            if self.case.analysis and self.case.analysis.status != "error":
                names |= {"Предложить материалы", "Подтвердить материалы"}
            if self.case.selection and self.case.selection.status == "confirmed":
                names.add("Запросить LLM")
        for name, button in self.buttons.items():
            button.setEnabled(available and name in names)
        self.filter_button.setEnabled(available and bool(self.case and self.case.dataset))
        for rule in self.rules.values():
            rule.setEnabled(available and self.case is not None)
        self.materials.setReadOnly(not available)

    def step(self, action, callback=None, *, cancellable=False, preserve_materials=False):
        if self.job is not None:
            return

        def work(cancel):
            value = action(cancel)
            case = self.service.snapshot()
            return value, case, self.service.open_notices

        self.job = Job(work)
        self.enable_actions()
        self.stop.setEnabled(cancellable)
        self.statusBar().showMessage("Выполняется…")
        self.job.result.connect(lambda result: self.apply_result(result, callback, preserve_materials))
        self.job.failure.connect(self.show_error)
        self.job.finished.connect(self.finished)
        self.job.start()

    def finished(self):
        job, self.job = self.job, None
        job.deleteLater()
        self.stop.setEnabled(False)
        self.enable_actions()

    def cancel_analysis(self):
        if self.job:
            self.job.cancel.set()
            self.stop.setEnabled(False)

    def show_error(self, message):
        try:
            self.case = self.service.snapshot()
        except DomainError:
            pass
        self.render()
        self.statusBar().showMessage("Операция не завершена.")
        msg = QMessageBox(QMessageBox.Icon.Warning, "Финбез", message, parent=self)
        msg.setTextFormat(Qt.TextFormat.PlainText)
        msg.exec()

    def apply_result(self, result, callback, preserve_materials):
        value, self.case, notices = result
        self.render(preserve_materials)
        self.statusBar().showMessage(" · ".join(notices) or "Готово.")
        if callback:
            callback(value)

    def render(self, preserve_materials=False):
        if not self.case:
            return
        c = self.case
        tx = c.dataset.transactions if c.dataset else ()
        a = c.analysis
        head = f"{c.case_id} · {c.title} · {len(tx):,} операций"
        if tx:
            head += f" · {min(t.timestamp for t in tx)[:10]} — {max(t.timestamp for t in tx)[:10]} UTC"
        if c.description:
            head += f"\n{c.description}"
        if a:
            head += f"\nАнализ: {STATES[a.status]}. Признаков: {a.summary.finding_count}; отмечено операций: {a.summary.flagged_transaction_count}."
            head += "\n" + "; ".join(f"{r.rule_id}: {STATES[r.status]}, недостаточно истории: {r.insufficient_history_count}" for r in a.rule_runs)
            limitations = [x.message for x in a.limitations] + [x.message for r in a.rule_runs for x in r.limitations]
            if limitations:
                head += "\n" + " · ".join(dict.fromkeys(limitations))
        self.summary.setText(head)
        for rule in c.rules:
            self.rules[rule.rule_id].setChecked(rule.enabled)
        self.visible_findings = [f for r in a.rule_runs for f in r.findings] if a else []
        self.findings.replace([(f.finding_id, f.rule_id, PRIORITIES[f.priority], ", ".join(f.transaction_ids), f.priority_reason) for f in self.visible_findings])
        self.fact_detail.clear()
        if not preserve_materials or self.views is None:
            self.show_timeline(sorted(tx, key=lambda x: (x.timestamp, x.transaction_id)))
        if not preserve_materials:
            selection = c.selection
            self.materials.setPlainText("\n".join((selection.confirmed_tx_ids or selection.proposed_tx_ids) if selection else ()))
            self.views = None
            self.card.clear()
            self.graph.redraw(None)
        conclusion = CONCLUSION.get(c.conclusion.status, c.conclusion.status)
        if c.conclusion.error_code == "MODEL_UNAVAILABLE":
            conclusion += "\nЛокальная модель не подключена или сервер недоступен (MODEL_UNAVAILABLE)."
        elif c.conclusion.status == "valid":
            conclusion = display(c)
        elif c.conclusion.error_code:
            conclusion += "\nКод: " + c.conclusion.error_code
        self.llm.setPlainText(conclusion)

    def show_timeline(self, transactions):
        self.timeline.replace([
            (t.transaction_id, t.timestamp, t.sender_id, t.receiver_id, money(t.amount_minor),
             f"{t.source.line_start}–{t.source.line_end}", t.description) for t in transactions
        ])

    def show_finding(self, index):
        f = self.visible_findings[index.row()]
        ids = set(f.fact_ids)
        facts = [fact for fact in self.case.analysis.facts if fact.fact_id in ids]
        text = [f.finding_id, f"{f.rule_id}, версия {f.rule_version}", f.priority_reason,
                f"Операции: {', '.join(f.transaction_ids)}",
                f"Параметры: {f.parameters.model_dump_json()}"]
        from finsec.presentation.facts import label, fact_text
        text += [f"{label(fact)}: {fact_text(fact)} · {', '.join(fact.source_tx_ids)}" for fact in facts]
        self.fact_detail.setPlainText("\n".join(text))

    def show_participant(self, id):
        if not self.views:
            return
        card = next((p for p in self.views.participants if p.participant_id == id), None)
        if card:
            self.card.setPlainText(
                f"Участник: {id}\nНазвания: {', '.join(participant_names(card.name_variants))}\n"
                f"Входящие: {card.in_count}, {money(card.in_minor)} ₽\n"
                f"Исходящие: {card.out_count}, {money(card.out_minor)} ₽\n"
                f"Связи: {', '.join(card.counterparties)}\n"
                f"Операции: {', '.join(card.transaction_ids)}\nПризнаки: {', '.join(card.finding_ids)}"
            )

    def apply_filter(self):
        scope = "selection" if self.scope.currentIndex() else "dataset"
        id = self.pid.text().strip()
        filters = ViewFilters(participant_id=id) if id else ViewFilters()
        self.step(lambda _: self.service.get_views(scope, filters), self.show_views, preserve_materials=True)

    def show_views(self, views):
        self.views = views
        self.graph.redraw(views.graph)
        self.show_timeline(views.timeline)
        self.card.setPlainText(
            f"Показано операций: {views.visible_transaction_count} из {views.scope_transaction_count}.\n"
            f"Признаки: {len(views.full_findings)} полных, {len(views.partial_findings)} частичных."
        )

    def replace_ok(self):
        return not self.case or QMessageBox.question(
            self, "Сменить дело?", "Сохраните текущее дело, если изменения нужны. Сменить дело?"
        ) == QMessageBox.StandardButton.Yes

    def new_case(self):
        if not self.replace_ok():
            return
        name, ok = QInputDialog.getText(self, "Новое дело", "Название:")
        if ok and name.strip():
            description, ok = QInputDialog.getMultiLineText(self, "Новое дело", "Описание:")
            if ok:
                self.step(lambda _: self.service.new_case(name.strip(), description))

    def demo(self):
        if self.replace_ok():
            self.step(lambda _: self.service.open_demo())

    def open_json(self):
        if self.replace_ok():
            path, _ = QFileDialog.getOpenFileName(self, "Открыть дело", filter="JSON (*.json)")
            if path:
                self.step(lambda _: self.service.open_case(path))

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Синтетические операции", filter="CSV (*.csv)")
        if path:
            self.step(lambda _: self.service.import_csv(path))

    def generate(self):
        n, ok = QInputDialog.getInt(self, "Синтетика", "Количество операций:", 1000, 1, 10000)
        if ok:
            seed, ok = QInputDialog.getInt(self, "Синтетика", "Начальное число генератора:", 920)
            if ok:
                self.step(lambda _: self.service.generate_dataset(GeneratorSpec(n, seed)))

    def analyze(self):
        rules = [id for id, control in self.rules.items() if control.isChecked()]

        def run(cancel):
            self.service.set_enabled_rules(rules)
            return self.service.run_analysis(cancel=cancel)

        self.step(run, cancellable=True)

    def propose(self):
        self.step(lambda _: self.service.propose_materials(), lambda _: self.tabs.setCurrentWidget(self.materials))

    def confirm(self):
        ids = self.materials.toPlainText().split()
        self.step(lambda _: self.service.confirm_materials(ids))

    def conclude(self):
        self.step(lambda cancel: self.service.generate_conclusion(cancel), lambda _: self.tabs.setCurrentWidget(self.llm), cancellable=True)

    def save_json(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить дело", "case.json", "JSON (*.json)")
        if path:
            self.step(lambda _: self.service.save_case(path), preserve_materials=True)

    def export_html(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", "report.html", "HTML (*.html)")
        if path:
            self.step(lambda _: self.service.export_html(path), preserve_materials=True)

    def closeEvent(self, event):
        if self.job is not None:
            self.cancel_analysis()
            event.ignore()
        else:
            super().closeEvent(event)


def main():
    parser = ArgumentParser(description="Финбез: графический интерфейс")
    parser.add_argument("--llm-port", type=int, metavar="PORT",
                        help="явно подключить сервер llama.cpp на 127.0.0.1")
    args = parser.parse_args()
    if args.llm_port is not None and not 1 <= args.llm_port <= 65535:
        parser.error("Некорректный локальный порт")
    app = QApplication([sys.argv[0]])
    backend = LoopbackBackend(port=args.llm_port) if args.llm_port else None
    window = Window(CaseService(backend=backend))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
