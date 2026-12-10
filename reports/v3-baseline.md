# Отчёт базового уровня v3

- corpus_snapshot_id: `CS-SYN-V3`
- snapshot_id: `84532300-158f-4522-8abe-f944f75f5ce9, cb91b02b-04e3-46eb-8f40-f59f9897e14a, 3fce8efe-24a9-49b7-a9fc-7f88838cda22, 554e750f-10a3-47ae-b3d5-ef0abfbe97cd, 10fc35d5-3cdd-49ef-973b-71e604a4aeef, 53305e06-bc71-4da6-bf0f-9e2f9088ba7b`
- retrieval: `RC-V3-INITIAL` ревизия `v3-initial`
- embedding: `EC-LEXICAL-V1` / `lexical-v1:256`
- vector_store: `memory`
- user_id: `user-a`
- стоимость запроса: 0 (локальный провайдер, без OpenAI)
- потери фильтрации, событий: 0

## Метрики

- Recall@10: 1.000
- Precision@10: 0.232
- MRR точных адресов: 1.000
- nDCG@10: 0.826
- Document Coverage: 1.000
- Clause Coverage: 1.000
- точность цитат: 1.000
- Faithfulness: 1.000
- precision и recall отказа: 1.000 / 0.500
- доля чужой редакции: 0.000
- Unsupported Claims Rate до проверки: 0.000
- Unsupported Claims Rate после проверки: 0.000
- p50, мс: 11.1
- p95, мс: 70.9

## Категории S001 §11

| Вопрос | Категория выборки | Категория S001 | Статус | Ожидание |
|---|---|---|---|---|
| GQ-01 | multi_document | междокументные | partial | partial |
| GQ-02 | exact_address | нормативные | complete | complete |
| GQ-03 | deep_numbering | нормативные | complete | complete |
| GQ-04 | edition | версионные | complete | complete |
| GQ-05 | applicability_date | версионные | partial | complete |
| GQ-06 | table | табличные | complete | complete |
| GQ-07 | status_conflict | версионные | partial | partial |
| GQ-08 | insufficient_evidence | нормативные | abstained | abstained |
| GQ-09 | outside_selection | междокументные | partial | abstained |
| GQ-10 | unresolved_reference | нормативные | complete | partial |
| GQ-11 | english | нормативные | complete | complete |
| GQ-12 | annex_clause | нормативные | complete | complete |
| GQ-13 | clarification | комплексные | complete | complete |
| GQ-14 | appendix_clause | нормативные | complete | complete |
| GQ-15 | history | комплексные | complete | complete |
| GQ-16 | parameters | комплексные | complete | complete |
| GQ-17 | topic_change | комплексные | complete | complete |

## Инварианты

- инварианты v3 на синтетике выполнены

## Приёмка корпуса

Реальная часть V3-T03 не выполнялась. В data/documents нет файлов. Для приёмки на корпусе нужны PDF 116-ФЗ, вторая редакция и второй документ другого семейства (ОР-06). Разметка эксперта RQ-01…RQ-06 в fixtures/golden/real_116fz.yaml остаётся pending. Ответ по таблице RQ-06 в v3 оценивается как текст с пометкой производного файла.

Чек-лист v1 на синтетике SYN-D2 закрыт контрактными
тестами структуры. Сверка выбранных страниц MD с PDF
116-ФЗ, включая таблицу приложения 2, ждёт файлы ОР-06.
