# Диагностическая калибровка

Комплект синтетических сценариев, независимой реализации формул и точного сопоставления событий. Метки генератора предварительные: независимая экспертная разметка не завершена. Диагностические TP/FP/FN и F1 не являются подтверждённой точностью продукта.

Из корня основного проекта:

```bash
PYTHONPATH=src python evaluation/run_calibration.py
```

Из каталога `evaluation/calibration_candidate1`:

```bash
python -m pytest -q
python -m calibration_workbench generate --size 1000 --seed 8001 --csv scratch/calibration/transactions.csv --evaluation-dir scratch/evaluation
python -m calibration_workbench reference --csv scratch/calibration/transactions.csv --out scratch/predictions.json
python -m calibration_workbench compare --csv scratch/calibration/transactions.csv --truth scratch/evaluation/ground_truth.json --review scratch/evaluation/review_queue.json --prediction scratch/predictions.json --out scratch/diagnostic.json
```

Метки хранятся отдельно от операций. Используйте новые пути для результатов. `reference` — независимая проверочная реализация для синтетических наборов до 3500 операций. Для итоговой оценки сначала требуется независимая разметка, затем фиксация параметров и отдельный контрольный набор. Протоколы сохранены в `results/`, общие ограничения — `../../docs/RESULTS.md`.
