# Словарь данных UNDM

Каждая таблица описывает JSON-объект. Типы: ID — непрозрачная непустая строка, Ref<T> — ID записи типа T, Str — непустая строка, Int — целое JSON, Num — конечное число, Instant — RFC 3339 в UTC с суффиксом Z, URI — абсолютный URI, Language — языковая метка, Enum — перечисление из ограничения. [] в типе означает массив. «—» означает отсутствие default. Неуказанные поля запрещены. Литералы в примерах показаны компактно, строки в JSON требуют кавычек. Примеры отдельных полей независимы. D1, V1, A1 и подобные значения иллюстрируют ID; S1 и F1 внутри массивов обозначают вложенные объекты соответствующих таблиц, а не строковые ссылки.

Document, DocumentVersion, DocumentMetadata, SourceArtifact, SourceLocation и Organization — записи. PartialDate, LocalizedText, ClassificationCode, OrganizationRole, StatusAssertion, FieldEvidence и Selector — вложенные значения. VersionArtifact — запись связи. ExtractionRun и ParsingRun — минимальные записи сквозной прослеживаемости.

## Document

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `document_id` | `ID` | Да | — | Стабильный, глобально уникальный | `D1` |
| `document_type` | `Enum` | Да | — | GOST, GOST_R, ISO, API, FZ, FNP, MU, PB, RB, SA, OTHER, UNKNOWN | `GOST_R` |
| `original_designation` | `Str` | Нет | — | Точная запись обозначения; без подстановок | `ГОСТ Р СИНТ-01` |
| `identity_authority` | `Str` | Нет | — | Пространство выдачи обозначения; стабильный ключ реестра или органа | `synthetic.registry` |
| `registry_identifier` | `Str` | Условно | — | Требует identity_authority; уникален внутри подтверждённого пространства выдачи | `reg-01` |
| `created_at` | `Instant` | Да | — | Момент создания записи в UTC | `2026-12-08T09:00:00Z` |
| `updated_at` | `Instant` | Да | — | UTC; не ранее created_at | `2026-12-08T09:30:00Z` |
| `provenance` | `FieldEvidence[]` | Нет | [] | Доказательства для типа и идентификационных реквизитов; UNKNOWN освобождает от доказательства типа | `[F1]` |

## DocumentVersion

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `version_id` | `ID` | Да | — | Стабилен при смене файла, языка или запуска | `V1` |
| `document_id` | `Ref<Document>` | Да | — | Документ-владелец | `D1` |
| `edition_label` | `Str` | Нет | — | Обозначение редакции из источника | `Редакция 2` |
| `edition_key` | `Str` | Нет | — | Установленный ключ редакции в пределах документа | `rev-2` |
| `edition_evidence` | `Ref<SourceLocation>[]` | Да | — | Непустой список для edition_key или predecessor_version_id | `[L1]` |
| `predecessor_version_id` | `Ref<DocumentVersion>` | Нет | — | Тот же документ; без циклов | `V0` |
| `creation_date` | `PartialDate` | Нет | — | Нормативная дата составления, если прямо указана | `{year: 2031}` |
| `revision_date` | `PartialDate` | Нет | — | Дата редакции по источнику | `{year: 2032}` |
| `adoption_date` | `PartialDate` | Нет | — | Дата принятия или утверждения | `{year: 2032, month: 4}` |
| `publication_date` | `PartialDate` | Нет | — | Дата публикации этой редакции | `{year: 2032, month: 5}` |
| `effective_date` | `PartialDate` | Нет | — | Общая дата вступления в силу при наличии | `{year: 2032, month: 6}` |
| `termination_date` | `PartialDate` | Нет | — | Дата прекращения действия при наличии | `{year: 2035}` |
| `status_assertions` | `StatusAssertion[]` | Нет | [] | Утверждения по юрисдикциям и датам; допускаются противоречия | `[S1]` |
| `provenance` | `FieldEvidence[]` | Нет | [] | Для edition_label и всех заполненных нормативных дат | `[F1]` |

## DocumentMetadata

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `version_id` | `Ref<DocumentVersion>` | Да | — | Одновременно первичный ключ паспорта | `V1` |
| `titles` | `LocalizedText[]` | Нет | [] | Один принятый заголовок на языковую метку | `[{language: ru, text: Синтетический стандарт}]` |
| `abstracts` | `LocalizedText[]` | Нет | [] | Один принятый реферат на языковую метку | `[{language: ru, text: Пример области документа}]` |
| `scope` | `LocalizedText[]` | Нет | [] | Одна принятая область на языковую метку | `[{language: ru, text: Испытания образцов}]` |
| `classification_codes` | `ClassificationCode[]` | Нет | [] | Уникальная тройка система, название OTHER, код | `[{classification_system: OKSTU, code: '0027', source_locations: [L1]}]` |
| `organizations` | `OrganizationRole[]` | Нет | [] | Уникальная пара организация, роль | `[{organization_id: O1, role: issuer}]` |
| `publication_reference` | `Str` | Нет | — | Исходные библиографические сведения | `Синтетический бюллетень № 2` |
| `provenance` | `FieldEvidence[]` | Нет | [] | На каждое значение, включая элементы массивов | `[F1]` |

## SourceArtifact

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `artifact_id` | `ID` | Да | — | Характеризует конкретную регистрацию и происхождение | `A1` |
| `kind` | `Enum` | Да | — | original или extraction_output | `original` |
| `format` | `Enum` | Да | — | pdf, md, txt, html, xlsx, image, other | `pdf` |
| `media_type` | `Str` | Да | — | MIME без параметров | `application/pdf` |
| `storage_key` | `Str` | Да | — | Переносимый относительный ключ; без выхода из корня | `blobs/a1.pdf` |
| `source_uri` | `URI` | Нет | — | Постоянный адрес получения оригинала; без секретов | `https://example.invalid/a1.pdf` |
| `sha256` | `Str` | Да | — | 64 строчные hex-цифры; хеш сырых байтов | `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad` |
| `byte_size` | `Int` | Да | — | Целое ≥ 0 | `3` |
| `encoding` | `Enum` | Условно | — | Для md/txt/html обязательно; utf-8, utf-8-sig или windows-1251; для иных форматов отсутствует | `utf-8` |
| `registered_at` | `Instant` | Да | — | UTC; регистрация артефакта | `2026-12-08T09:00:00Z` |
| `extraction_run_id` | `Ref<ExtractionRun>` | Условно | — | Ровно для extraction_output | `E1` |

## SourceLocation

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `location_id` | `ID` | Да | — | Уникален, координаты записи неизменяемы | `L1` |
| `artifact_id` | `Ref<SourceArtifact>` | Да | — | Артефакт, на котором измерены координаты | `A1` |
| `selector` | `Selector` | Да | — | Размеченное объединение по kind; совместимо с format | `{kind: pdf, page_index: 0}` |
| `upstream_location_ids` | `Ref<SourceLocation>[]` | Нет | [] | Только подтверждённое отображение в артефакт-вход ExtractionRun; без циклов | `[L0]` |

## PartialDate

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `year` | `Int` | Да | — | 1–9999, пролептический григорианский календарь | `2032` |
| `month` | `Int` | Нет | — | 1–12 | `4` |
| `day` | `Int` | Условно | — | Требует month; допустимый день месяца и года | `30` |

## LocalizedText

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `language` | `Language` | Да | — | BCP 47, und для неизвестного языка; ключи сравниваются без учёта регистра | `ru` |
| `text` | `Str` | Да | — | Непустой текст; исходное написание для дословного значения | `Синтетический стандарт` |

## ClassificationCode

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `classification_system` | `Enum` | Да | — | UDC, OKS, ICS, OKSTU, GROUP, OTHER | `OKSTU` |
| `code` | `Str` | Да | — | Строка; ведущие нули и буквы сохраняются | `0027` |
| `original_label` | `Str` | Условно | — | Точная метка; обязательна при OTHER | `ОКСТУ` |
| `description` | `LocalizedText[]` | Нет | [] | Одна расшифровка на языковую метку, со своим доказательством в provenance паспорта | `[{language: ru, text: Синтетическая группа}]` |
| `source_locations` | `Ref<SourceLocation>[]` | Да | — | Непустой список для наблюдаемого классификационного кода | `[L1]` |

## Organization

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `organization_id` | `ID` | Да | — | Стабильный глобально уникальный идентификатор | `O1` |
| `names` | `LocalizedText[]` | Да | — | Непустой список; одно принятое имя на язык | `[{language: ru, text: Испытательный союз}]` |
| `registry_namespace` | `Str` | Условно | — | Присутствует вместе с registry_identifier | `synthetic.org` |
| `registry_identifier` | `Str` | Условно | — | Пара с registry_namespace уникальна при подтверждении | `ORG-01` |
| `provenance` | `FieldEvidence[]` | Да | — | Доказательства для имён и заполненных реквизитов | `[F1]` |

## OrganizationRole

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `organization_id` | `Ref<Organization>` | Да | — | Существующая организация | `O1` |
| `role` | `Enum` | Да | — | issuer, approving_body, developer, publisher, other | `issuer` |

## StatusAssertion

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `status` | `Enum` | Да | — | draft, adopted, not_yet_effective, in_force, suspended, withdrawn, superseded, expired, unknown | `in_force` |
| `jurisdiction` | `Str` | Да | — | Ключ управляемого справочника; UNKNOWN при неустановленной области | `SYNTH-J1` |
| `as_of_date` | `PartialDate` | Да | — | Дата, на которую источник утверждает статус | `{year: 2032, month: 6}` |
| `observed_at` | `Instant` | Да | — | Момент регистрации утверждения в UTC | `2026-12-08T09:15:00Z` |
| `source_locations` | `Ref<SourceLocation>[]` | Да | — | Минимум одно доказательство; отдельный реестровый снимок допустим | `[L2]` |

## FieldEvidence

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `path` | `Str` | Да | — | JSON Pointer от корня конкретного объекта; адресует существующее непустое значение | `/publication_date` |
| `source_locations` | `Ref<SourceLocation>[]` | Да | — | Непустой список подтверждающих позиций | `[L1]` |
| `method` | `Enum` | Да | — | verbatim, normalized, derived, manual_transcription | `normalized` |
| `parsing_run_id` | `Ref<ParsingRun>` | Нет | — | Обязательно для вывода автоматического парсинга | `P1` |

## VersionArtifact

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `version_id` | `Ref<DocumentVersion>` | Да | — | Часть составного ключа связи | `V1` |
| `artifact_id` | `Ref<SourceArtifact>` | Да | — | Часть составного ключа; только original | `A1` |
| `language` | `Language` | Да | — | Часть ключа; для многоязычного файла отдельная связь по каждому языку | `ru` |
| `role` | `Enum` | Да | — | official_text, translation, edition_copy, supporting_evidence | `official_text` |
| `association_evidence` | `Ref<SourceLocation>[]` | Да | — | Непустое подтверждение принадлежности и роли | `[L1]` |

## ExtractionRun

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `extraction_run_id` | `ID` | Да | — | Уникальный идентификатор выполнения | `E1` |
| `input_artifact_id` | `Ref<SourceArtifact>` | Да | — | Ровно один original | `A1` |
| `extractor` | `Str` | Да | — | Имя инструмента; для согласованного потока LlamaParse | `LlamaParse` |
| `extractor_version` | `Str` | Да | — | Идентификатор версии/режима; unknown при отсутствии сведений провайдера | `synthetic-build` |
| `configuration_sha256` | `Str` | Да | — | SHA-256 точных сохранённых байтов снимка настроек без секретов | `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad` |
| `completed_at` | `Instant` | Да | — | UTC; успешное завершение с зарегистрированным выводом | `2026-12-08T09:01:00Z` |

## ParsingRun

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `parsing_run_id` | `ID` | Да | — | Уникальный идентификатор выполнения | `P1` |
| `version_id` | `Ref<DocumentVersion>` | Да | — | Контекст одной редакции | `V1` |
| `input_artifact_ids` | `Ref<SourceArtifact>[]` | Да | — | Непустой уникальный список; входы связаны с редакцией прямо или через ExtractionRun | `[A2]` |
| `parser_version` | `Str` | Да | — | Зафиксированная версия ядра | `synthetic-build` |
| `profile_id` | `Str` | Да | — | Стабильное имя применённого профиля | `GOST` |
| `profile_version` | `Str` | Да | — | Неизменяемая ревизия профиля | `1` |
| `profile_sha256` | `Str` | Да | — | SHA-256 точных сохранённых байтов разрешённого профиля | `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad` |
| `completed_at` | `Instant` | Да | — | UTC; окончание запуска, выдавшего результат | `2026-12-08T09:02:00Z` |

## Selector

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `kind` | `Enum` | Да | — | whole, text, pdf, html, xlsx, image | `pdf` |
| `start`, `end` | `Int` | Условно | — | Для text обязательны; для html парные и необязательные; 0 ≤ start < end ≤ длина | `0, 12` |
| `page_index` | `Int` | Условно | — | Только pdf, обязательно; 0 ≤ индекс < число страниц | `0` |
| `printed_label` | `Str` | Нет | — | Только pdf; дословная видимая метка, если установлена | `iv` |
| `box` | `Num[4]` | Нет | — | Только pdf или image; x0,y0,x1,y1; положительная площадь в границах | `[10, 20, 100, 60]` |
| `node_path` | `Int[]` | Условно | — | Только html, обязательно; индексы от 0 от корня дерева | `[1, 0]` |
| `html_parser_id` | `Str` | Условно | — | Только html, обязательно; версия и режим построения дерева | `synthetic-parser@1/document` |
| `sheet_index` | `Int` | Условно | — | Только xlsx, обязательно; от 0 по порядку книги | `0` |
| `sheet_name` | `Str` | Условно | — | Только xlsx, обязательно; точное имя листа по индексу | `Данные` |
| `row_start`, `row_end`, `col_start`, `col_end` | `Int` | Условно | — | Только xlsx, обязательны; полуоткрытая область от 0 в границах листа | `0, 2, 1, 3` |

## Каталог сущностей и статус B–E

Блок A описан выше. В следующих разделах B–E приведены предварительные контракты. Обязательность полей отражает предлагаемый контракт соответствующего блока. Обозначение «?» допускает отсутствие поля, массивы с «?» по умолчанию пусты, кроме явно указанных исключений. Уточнение применяется только к разделам B–E. Типы и значения A сохраняются.

| Блок | Основные сущности | Вспомогательные типы |
|---|---|---|
| A | Document, DocumentVersion, DocumentMetadata, SourceArtifact | SourceLocation, ClassificationCode, LocalizedText, PartialDate, Organization; также OrganizationRole, StatusAssertion, FieldEvidence, VersionArtifact, ExtractionRun, Selector |
| B | StructuralElement | — |
| C | DocumentObject, TermDefinition | ObjectRepresentation |
| D | Annotation, DocumentReference, DocumentAmendment | AmendmentOperation |
| E | ParserProfile, ParsingRun, ValidationReport, RetrievalChunk | ValidationIssue, IndexManifest, EmbeddingConfiguration, RetrievalConfiguration, RetrievalHit, RetrievalTrace, GraphProjection |

Для всех кандидатов с validation_status предлагаются значения pending, verified, rejected, needs_review. Подтверждение извлечения и применимость нормы оцениваются отдельно.

## StructuralElement

| Поля | Тип | Смысл и синтетический пример |
|---|---|---|
| element_id, version_id, parsing_run_id | ID, Ref<DocumentVersion>, Ref<ParsingRun> | E1, V1, P1. Запуск и элемент относятся к одной редакции |
| parent_id | Ref<StructuralElement>? | Отсутствует у корня дерева редакции в снимке; E0 |
| element_type, original_type | Enum, Str? | article, «СТАТЬЯ». Допустимые типы приведены ниже |
| number, title, subtitle, text | Str? каждое | «16_1», «Контроль», «Перед пуском», дословный собственный текст без повторения дочерних блоков |
| level, order_index | Int | От 0. У ребёнка уровень родителя + 1; уникальный порядок среди соседей |
| hierarchy_path | Ref<StructuralElement>[] | Вычисляемый путь от корня, включая узел; [E0,E1] |
| language, content_role | Language?, Enum | ru; normative, informative, editorial, commentary, administrative, unknown |
| source_locations, validation_status | Ref<SourceLocation>[], Enum | Непустой массив для исходного узла, [] только для виртуального корня; [L1], verified |
| annotation_ids | Ref<Annotation>[] | Вычисляется по обратной ссылке; [AN1] |

Типы: document_root, title_page, abstract, foreword, preface, introduction, table_of_contents, scope, general_provisions, normative_references, amendment_history, amendment_entry, terms_and_definitions, definition, abbreviations_and_symbols, part, chapter, section, subsection, article, clause, subclause, paragraph, list_item, note, example, warning, appendix, annex, bibliography, alphabetical_index, index_entry, keywords_section, editorial_note, commentary, unknown. Окончательное объединение annex/appendix открыто. RU/EN-указатели представлены отдельными alphabetical_index с language и дочерними index_entry; номер печатается без изменений, переход к определению хранится как DocumentReference.

## DocumentObject

| Поля | Тип | Смысл и синтетический пример |
|---|---|---|
| object_id, version_id, parent_id | ID, Ref<DocumentVersion>, Ref<StructuralElement> | OB1, V1, E1; владелец в той же редакции |
| object_type | Enum | table, formula, figure, plot, drawing, diagram |
| number, title, caption | Str? каждое | «4», «Параметры», «Таблица 4 — Параметры»; внутренний ID не становится номером |
| original_description, ai_description | LocalizedText[]? | Дословное описание и отдельное машинное описание с явным происхождением |
| representations | ObjectRepresentation[] | Непустой перечень при публикации объекта, минимум локатор исходного представления |
| notes | LocalizedText[]? | Примечания объекта из источника; внешняя аннотация хранится отдельно |
| source_locations, order_index, validation_status | Ref<SourceLocation>[], Int, Enum | [L7], 0, verified; позиции обязательны, порядок неотрицательный |

## ObjectRepresentation

| Поля | Тип | Смысл и пример |
|---|---|---|
| format, role | Enum, Enum | html/xlsx/json/image/text/latex/mathml/native; source/primary/alternative |
| artifact_id, inline_text | Ref<SourceArtifact>?, Str? | Ровно один носитель: A7 либо текст формулы |
| source_locations, generated_by | Ref<SourceLocation>[], Str? | [L7] — связь оригинала/вывода; для производного представления указать инструмент или запуск |
| validation_status | Enum | needs_review для машинной транскрипции |

HTML — основное структурное представление таблицы, с объединёнными ячейками и заголовками. XLSX, JSON, изображение и текст — дополнительные. Для формул предусматриваются LaTeX, MathML, изображение и текст. Для рисунков используется изображение, для графиков также оцифрованные данные, для чертежей исходный файл при наличии, для схем — подтверждённые связи. Например, значение ячейки HTML сопоставляется изображению таблицы или физической странице; подпись и единицы берутся из источника.

## TermDefinition

| Поля | Тип | Смысл и пример |
|---|---|---|
| term_id, version_id, source_element_id | ID, Ref<DocumentVersion>, Ref<StructuralElement> | T1, V1, E7 |
| definition_number | Str? | «3.1.2» из источника |
| terms, definitions | LocalizedText[] | Оба списка непустые для опубликованного определения; «Отказ» / Failure и определения с происхождением |
| abbreviations, synonyms, notes, examples | LocalizedText[]? | Опциональные сокращения, варианты, примечания и примеры |
| related_terms | Ref<TermDefinition>[]? | Проверенные связи; для междокументного перехода нужен DocumentReference |
| source_locations | Ref<SourceLocation>[] | Непустой список; [L4] |

Одинаково названные понятия разных документов или редакций сохраняются раздельно. Concept остаётся возможным расширением вне перечня 14 сущностей.

## Annotation

| Поля | Тип | Смысл и пример |
|---|---|---|
| annotation_id, version_id | ID, Ref<DocumentVersion> | AN1, V1 |
| target_entity_type, target_entity_id | Enum, ID? | version/element/paragraph/object/term; например paragraph, E17. Paragraph — элемент с element_type=paragraph |
| target_locator, resolution_status | Str?, Enum | «абз. 2 п. 2_1» при отсутствии ID; resolved/unresolved/ambiguous |
| annotation_type, annotation_tags | Enum, Str[]? | amendment_note, [effective_date, previous_revision] |
| original_text, annotation_origin | Str, Enum | Полный текст; official/editorial/publisher/expert/ai/unknown |
| effective_date, applicability_date | PartialDate? каждое | Дата вступления изменения и отдельная дата начала применения |
| applicability_conditions | Str? | Условия для указанной категории объектов или режима |
| related_reference_ids | Ref<DocumentReference>[]? | [R1] |
| source_locations, order_index, validation_status | Ref<SourceLocation>[], Int, Enum | [L5], 0, verified. Для внешнего/ИИ комментария фиксируется место в его сохранённом артефакте, источник явно маркируется |

Типы: editorial_note, amendment_note, addition_note, repeal_note, effective_date_note, applicability_note, previous_revision_note, clarification, publisher_commentary, expert_commentary, ai_commentary, unknown. Цель в одной редакции с аннотацией. Примеры из диалога: примечание об изменении абзаца с 30.03.2023, о добавлении статьи с 01.01.2012, о специальном применении к указанным категориям объектов с 01.01.2013. Последний пример иллюстрирует различие applicability_date и effective_date; юридическая достоверность примеров отдельно не устанавливалась.

## DocumentReference

| Поля | Тип | Смысл и пример |
|---|---|---|
| reference_id, version_id, source_entity_id, source_entity_type | ID, Ref<DocumentVersion>, ID, Enum | R1, V1, E17, element; источник version/element/object/term/annotation/amendment |
| target_entity_type, target_entity_id | Enum?, ID? | document/version/element/object/term; element, E22, когда подтверждено |
| target_version_id | Ref<DocumentVersion>? | Для ссылки на определённую редакцию; цели уровня элемента/объекта/термина наследуют её от записи |
| reference_type | Enum | normative_reference, bibliographic_reference, internal_reference, references_object, defines, replaces, amends, supersedes, related_to |
| original_reference_text, target_designation, target_number | Str, Str?, Str? | «см. п. 2_1», «СИНТ-01», «2_1» |
| resolution_status, source_locations | Enum, Ref<SourceLocation>[] | unresolved/ambiguous/resolved; [L5] |

Неоднозначные кандидаты допустимы в отчёте, а подтверждённый target обязателен только в resolved. Для ссылки на пункт без указанного года границы редакции определяются условиями источника и контекстом запроса. Переход на другую редакцию маркируется.

## DocumentAmendment

| Поле | Тип | Смысл и синтетический пример |
|---|---|---|
| amendment_id | ID | AM1, идентификатор записи об изменении |
| target_document_id | Ref<Document> | D1, изменяемый документ |
| target_version_id | Ref<DocumentVersion>? | V1; подтверждённая связанная редакция D1 |
| amending_document_id | Ref<Document>? | D2, если установлен |
| amending_document_designation | Str? | «СИНТ-ИЗМ-02»; сохранить исходное обозначение даже при отсутствии D2 |
| amending_document_date | PartialDate? | 2032-01-12 |
| amendment_type | Enum | addition, modification, replacement, repeal, correction, renumbering, mixed, unknown |
| publication_source | Str? | «Синтетический бюллетень» |
| publication_date | PartialDate? | 2032-01-15 |
| publication_identifier | Str? | «0000123» |
| publication_url | URI? | https://example.invalid/bulletin/123 |
| effective_date | PartialDate? | 2032-03-01, общая подтверждённая дата |
| effective_date_conditions | Str? | «За исключением операции 2» |
| applicability_date, applicability_conditions | PartialDate?, Str? | 2032-06-01 и применимость к указанной группе; предлагаемые дополнения |
| affected_element_ids | Ref<StructuralElement>[]? | [E17], подтверждённые цели; согласуются с детализацией операций |
| annotation_ids | Ref<Annotation>[]? | [AN1], доказанная связанная аннотация |
| original_text | Str | Дословная запись из истории либо изменяющего источника |
| source_locations | Ref<SourceLocation>[] | [L6], непустой список |
| validation_status | Enum | needs_review до проверки достаточности источника |
| history_entry_ids, related_reference_ids | Ref<StructuralElement>[]?, Ref<DocumentReference>[]? | [HE1], [R1]; HE1 имеет вид amendment_entry, R1 может остаться unresolved |
| operations | AmendmentOperation[]? | Список проверенных или явно помеченных кандидатов на операции |

Запись в amendment_history сохраняет порядок и источник, машиночитаемая запись связывает сведения о публикации и операциях. Например, в синтетическом бюллетене от 15.01.2032 указано общее вступление в силу с 01.03.2032, но добавление абзаца имеет отдельное вступление в силу с 01.04.2032 и применяется к части объектов с 01.06.2032. Эти три даты хранятся раздельно. Упоминание отсутствующего акта или пункта сохраняется дословно. Применять изменения автоматически при импорте истории не предполагается.

## AmendmentOperation

| Поля | Тип | Смысл и пример |
|---|---|---|
| operation_id, order_index, operation_type | ID, Int, Enum | OP1, 0, addition; тип из словаря DocumentAmendment кроме mixed |
| target_entity_type, target_entity_id, target_locator | Enum, ID?, Str? | paragraph, E17, «абзац 2 пункта 2_1»; прочие цели element/object/term/document |
| source_version_id, resulting_version_id | Ref<DocumentVersion>? каждое | V0, V1, если соответствия подтверждены; обе редакции D1 |
| before_text, after_text | Str? каждое | Только известные дословные состояния; отсутствие не трактуется как пустой текст |
| effective_date, effective_date_conditions | PartialDate?, Str? | 2032-04-01 и условие вступления в силу |
| applicability_date, applicability_conditions | PartialDate?, Str? | 2032-06-01 и категория оборудования |
| original_text, source_locations | Str, Ref<SourceLocation>[] | Оригинальная формулировка и минимум один локатор |
| resolution_status, validation_status | Enum, Enum | unresolved и needs_review при отсутствии подтверждённой цели |

## ParserProfile

Логическая сущность предварительная и соответствует `ParserProfile` из основного каталога.

| Поля | Тип | Смысл и пример |
|---|---|---|
| profile_id, profile_version | Str, Str | GOST_R, 1; составной ключ |
| family, parent_profile | Str, пара Str? | GOST; BASE@1, разрешённый родитель; у BASE отсутствует |
| document_types, supported_formats | Enum[], Enum[] | [GOST_R], [md,txt] |
| configuration_key, configuration_sha256 | Str, Str | Снимок декларативных настроек и его SHA-256 |
| resolved_configuration_key, resolved_sha256 | Str, Str | Разрешённый снимок наследования и SHA-256 для ParsingRun.profile_sha256 |
| status, provenance | Enum, Str | draft/approved/retired и основание изменения |

См. [правила профилей](parser_profiles.md). Контракт DSL открыт.

Изменение общего семейного профиля проходит регрессионную проверку на примерах семейства. Профили draft и retired не выбираются автоматически для публикационного разбора. Исправленный профиль регистрируется новой версией.

## UNDM Schema Version

Версия логической схемы независима от релиза приложения, версии ядра парсера, профиля и chunking. Предлагаемый формат — `MAJOR.MINOR.PATCH`; `0.1.0` является проектным placeholder, а не утверждённой версией реализации.

| Поле | Тип | Смысл и пример |
|---|---|---|
| schema_version | Str | Номер логической модели, `0.1.0` |
| schema_checksum | Str | SHA-256 точных байтов применённых JSON Schema |
| migration_status | Enum | not_required, required, complete, blocked |
| migration_reference | Str? | Идентификатор плана преобразования старого снимка |

Версия и хеш схемы хранятся в manifest JSON-пакета. Одинаковый snapshot_id указывает на одну schema_version. MAJOR означает несовместимое изменение, MINOR — обратно совместимое расширение, PATCH — исправление спецификации без изменения смысла записей. История схем и миграций сохраняется вместе со снимками.

## ValidationReport

| Поля | Тип | Смысл и пример |
|---|---|---|
| report_id, parsing_run_id | ID, Ref<ParsingRun> | VR1, P1 |
| ruleset_version, completed_at | Str, Instant | design-2, 2026-12-08T09:03:00Z |
| outcome, issues, metrics | Enum, ValidationIssue[], map Str → Num | pass/review/fail; [VI1]; покрытие исходного текста по формуле набора правил |

## ValidationIssue

| Поля | Тип | Смысл и пример |
|---|---|---|
| issue_id, rule_id, severity | ID, Str, Enum | VI1, D04, error/warning/info |
| entity_id, field_path | ID?, Str? | AM1, /operations/0/effective_date |
| message, source_locations | Str, Ref<SourceLocation>[]? | «Общая дата подставлена в операцию с исключением», [L6] |

## RetrievalChunk

| Поля | Тип | Смысл и пример |
|---|---|---|
| chunk_id, version_id, parsing_run_id | ID, Ref<DocumentVersion>, Ref<ParsingRun> | C1, V1, P1 |
| document_id | Ref<Document> | D1; согласуется с document_id редакции |
| source_element_ids, source_object_ids | Ref соответствующего типа[] | [E1], []; исходные элементы и объекты, минимум один якорь суммарно |
| parent_id | Ref<RetrievalChunk>? | Контекстный родительский чанк той же редакции и того же снимка, C0 |
| chunk_type | Enum | structural_element, parent_context, object, term, compound; перечень предварительный |
| text | Str | Производный поисковый текст, может содержать заголовки/контекст; не использовать как нормативную цитату |
| hierarchy_path | Ref<StructuralElement>[] | Путь E0 → E1 из дерева той же редакции |
| token_count | Int | Число токенов по конкретной версии tokenizer |
| chunking_strategy, chunking_version | Str, Str | parent-child, 1.0.0; отдельная версия от версии парсера и UNDM |
| language, source_locations | Language?, Ref<SourceLocation>[] | ru, [L1]; локаторы якорей обязательны |
| search_text | Str? | Необязательный совместимый alias для text; физическое хранение одновременно с text не требуется |
| snapshot_id, content_sha256 | ID, Str | Снимок UNDM и SHA-256 точных байтов поискового текста |

Размер и границы чанка определяет chunking_strategy. Поисковое обогащение, включая заголовок и родительский контекст, хранится только в RetrievalChunk.text. Цитата повторно извлекается из StructuralElement.text или соответствующего DocumentObject и SourceLocation. Ссылка каждого чанка должна сохранять document_id, version_id, parsing_run_id, иерархический путь и исходные элементы/объекты. Chunking и parsing — независимо версионируемые операции.

## IndexManifest

| Поля | Тип | Смысл и пример |
|---|---|---|
| manifest_id, snapshot_id, generation_id | ID | IM1, S1, GEN1 |
| backend, state | Enum, Enum | qdrant/postgres/neo4j; building/ready/failed/retired |
| settings_revision, embedding_configuration_id | Str, Ref<EmbeddingConfiguration>? | cfg-1, EC1 для dense |
| item_count, created_at | Int, Instant | 120, 2026-12-08T09:00:00Z |
| source_checksum | Str | SHA-256 согласованного входа проекции |

## EmbeddingConfiguration

| Поля | Тип | Смысл и пример |
|---|---|---|
| embedding_configuration_id, provider, model, model_revision | ID, Str, Str, Str | EC1, имя провайдера, идентификатор модели и ревизия |
| dimensions, distance, preprocessing_revision | Int, Enum, Str | Положительная размерность, cosine/dot/euclidean, preprocess-1 |

## RetrievalConfiguration

| Поля | Тип | Смысл и пример |
|---|---|---|
| retrieval_configuration_id, revision, channels | ID, Str, Enum[] | RC1, 1, [dense,bm25]; дополнительно exact/graph по этапам |
| candidate_limits, rrf_k, reranker | map Str → Int, Int?, Str? | dense=40; 60; модель и ревизия после эксперимента |
| lexical_revision, expansion_limits | Str?, map Str → Int | Токенизация и параметры BM25; parent=2, reference=5 |
| deadline_ms, verification_retries | Int, Int | 8000, 2; синтетические значения, не требования к SLA |

## RetrievalHit

| Поля | Тип | Смысл и пример |
|---|---|---|
| hit_id, subquery_id, snapshot_id, version_id | ID, ID, ID, Ref<DocumentVersion> | H1, SQ1, S1, V1 |
| anchor_type, anchor_id, channel | Enum, ID, Enum | chunk/element/object/term, C1, bm25 |
| rank, score, generation_id | Int, Num?, ID | 1, 12.0, GEN1; локальный исходный ранг от 1, сопоставлять в пределах канала |
| expanded_from_hit_id | Ref<RetrievalHit>? | H1 для результата расширения; дробление по редакциям сохраняется |

## RetrievalTrace

| Поля | Тип | Смысл и пример |
|---|---|---|
| trace_id, snapshot_id, configuration_id | ID, ID, Ref<RetrievalConfiguration> | TR1, S1, RC1 |
| subquery_ids, hit_ids, selected_version_ids | ID[], Ref<RetrievalHit>[], Ref<DocumentVersion>[] | [SQ1], [H1], [V1] |
| route_events, outcome | Str[], Enum | «bm25 timeout», complete/partial/abstained/clarification |
| started_at, completed_at | Instant | UTC, завершение не ранее начала, текст запроса хранится по правилам доступа |

## GraphProjection

| Поля | Тип | Смысл и пример |
|---|---|---|
| projection_id, manifest_id, snapshot_id | ID, Ref<IndexManifest>, ID | GP1, IM2, S1 |
| mapping_revision, node_count, edge_count | Str, Int, Int | mapping-1, 123, 456 |
| unresolved_reference_count | Int | 7; unresolved/ambiguous фиксируются в отчёте без ложных рёбер |

Пример связанной цепочки E: профиль GOST@1 и запуск P1 дают VR1 и снимок S1. IM1 описывает проекцию GEN1 по S1, H1 указывает на C1 в V1 и регистрируется в TR1. GP1 строится отдельно по тому же S1, ссылается на его UNDM ID и может быть пересоздан.

### Дополнения к полям A

К действующим таблицам A добавляются следующие поля данной редакции спецификации. Они сохраняют ранее обсуждённые паспортные сведения без копирования фактов редакции между сущностями.

| Сущность и поле | Тип | Обязательно | Default | Ограничение и синтетический пример |
|---|---|---|---|---|
| DocumentVersion.designation | Str | Нет | — | Полное обозначение данной редакции с FieldEvidence, «СИНТ-01, ред. 2» |
| DocumentVersion.edition_number | Str | Нет | — | Оригинальный номер издания с FieldEvidence, «2nd» |
| DocumentMetadata.subtitles | LocalizedText[] | Нет | [] | Один принятый подзаголовок на язык с FieldEvidence |
| DocumentMetadata.alternative_titles | LocalizedText[] | Нет | [] | Варианты с происхождением; уникальная пара язык и текст |
| DocumentMetadata.keywords | LocalizedText[] | Нет | [] | Дословные ключевые слова, «надёжность» |
| DocumentMetadata.subject_areas | LocalizedText[] | Нет | [] | Предметная область, «Диагностирование» |
| DocumentMetadata.jurisdictions, industries | Str[] | Нет | [] | Идентификаторы из принятого справочника или буквальные значения до его утверждения, SYNTH-J1, «насосное оборудование» |
| DocumentMetadata.primary_language | Language | Нет | — | Только при подтверждении источником, ru |
| DocumentMetadata.official_uris | URI[] | Нет | [] | Зафиксированные официальные ссылки без секретов, https://example.invalid/catalog/1 |

Нормативные даты составления/обновления находятся в DocumentVersion.creation_date и revision_date. Доказательства статуса находятся в StatusAssertion, языковые экземпляры в VersionArtifact, инструмент и происхождение производных файлов в ExtractionRun. Дополнительные форматы файлов поддерживаются enum SourceArtifact.format. Для преобразования LlamaParse или локального конвертера, читающего оригинал, действует ExtractionRun. Для многошагового преобразования из производных файлов предполагается расширение связи ExtractionRun в блоке E. До детализации цепочка таких представлений сохраняется как кандидаты ObjectRepresentation с локаторами исходника и артефактами подтверждённого извлечения.

### Дополнения к ParsingRun для блока E

Минимальный контракт A остаётся контрактом завершённого запуска, выдавшего результат. Для E обсуждаются поля input_snapshot_id (ID снимка), adaptation_reference (Str? идентификатор версии предложения), started_at (Instant), result_snapshot_id (ID? для опубликованного результата). Неуспешная попытка отражается в журнале заданий и отчёте обработки; она не образует завершённый ParsingRun без результата.


