# Словарь данных UNDM

Каждая таблица описывает JSON-объект. Типы: ID — непрозрачная непустая строка, Ref<T> — ID записи типа T, Str — непустая строка, Int — целое JSON, Num — конечное число, Bool — JSON true или false, Instant — RFC 3339 в UTC с суффиксом Z, URI — абсолютный URI, Language — языковая метка, Enum — перечисление из ограничения. [] в типе означает массив. «—» означает отсутствие default. Неуказанные поля запрещены. Литералы в примерах показаны компактно, строки в JSON требуют кавычек. Примеры отдельных полей независимы. D1, V1, A1 и подобные значения иллюстрируют ID; S1 и F1 внутри массивов обозначают вложенные объекты соответствующих таблиц, а не строковые ссылки.

Document, DocumentVersion, DocumentMetadata, SourceArtifact, SourceLocation и Organization — записи. PartialDate, LocalizedText, ClassificationCode, OrganizationRole, StatusAssertion, FieldEvidence и Selector — вложенные значения. VersionArtifact — запись связи. ExtractionRun и ParsingRun — минимальные записи сквозной прослеживаемости. SnapshotManifest, CorpusSnapshot и AccessGrant — записи публикации и допуска. TextSegment вложен в StructuralElement. Сущности прикладных слоёв запроса и чатов в пакет UNDM не входят.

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
| `derivation_role` | `Enum` | Условно | — | Отсутствует у original. У extraction_output обязательна: primary (вход парсера) или cross_check (сверка текста и чисел). У опубликованной редакции ровно один primary | `primary` |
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
| `extractor` | `Str` | Да | — | Имя объявленного конвертера. LlamaParse — один из допустимых инструментов, не единственный | `LlamaParse` |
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

Буквы комплекта сохраняются: проверки B01–E07 и ADR 0006 ссылаются на них. S006 §13 и S008 §3 группируют те же сущности иначе. При чтении диалогов «блок C» означает ссылки и изменения.

| Сущности | Буква комплекта | Буква S006 §13 и S008 §3 |
|---|---|---|
| Document, DocumentVersion, DocumentMetadata, SourceArtifact, SourceLocation | A | A |
| StructuralElement | B | B |
| DocumentObject, TermDefinition, ObjectRepresentation | C | B |
| Annotation | D | B |
| DocumentReference, DocumentAmendment, AmendmentOperation | D | C |
| ParserProfile, ParsingRun, ValidationReport, ValidationIssue | E | D |
| RetrievalChunk, IndexManifest, EmbeddingConfiguration, RetrievalConfiguration, RetrievalHit, RetrievalTrace, GraphProjection | E | E |

SnapshotManifest, CorpusSnapshot, AccessGrant, TextSegment и прикладные слои запроса и чатов добавлены контрактами v3. Они не входят в исходные 14 основных и 14 вспомогательных типов и не меняют буквы таблицы.

Для всех кандидатов с validation_status предлагаются значения pending, verified, rejected, needs_review. Подтверждение извлечения и применимость нормы оцениваются отдельно.

## StructuralElement

| Поля | Тип | Смысл и синтетический пример |
|---|---|---|
| element_id, version_id, parsing_run_id | ID, Ref<DocumentVersion>, Ref<ParsingRun> | E1, V1, P1. Запуск и элемент относятся к одной редакции |
| parent_id | Ref<StructuralElement>? | Отсутствует у корня дерева редакции в снимке; E0 |
| element_type, original_type | Enum, Str? | article, «СТАТЬЯ». Допустимые типы приведены ниже |
| number, title, subtitle, text | Str? каждое | «16_1», «Контроль», «Перед пуском», дословный собственный текст без повторения дочерних блоков. В text сохраняются разметка `<u>…</u>` и экранирование `\` производного файла. Отображение и поисковый текст чанка снимают эту разметку. `<u>` — сигнал-кандидат ссылки, не доказательство цели |
| level, order_index | Int | От 0. У ребёнка уровень родителя + 1; уникальный порядок среди соседей |
| hierarchy_path | Ref<StructuralElement>[] | Вычисляемый путь от корня, включая узел; [E0,E1] |
| language, content_role | Language?, Enum | ru; normative, informative, editorial, commentary, administrative, unknown |
| source_locations, validation_status | Ref<SourceLocation>[], Enum | Непустой массив для исходного узла, [] только для виртуального корня; [L1], verified. При непустых segments список совпадает с локаторами сегментов по порядку |
| segments | TextSegment[] | Упорядоченные сегменты собственного текста. Обязателен и непуст, когда text задан; пуст, когда text отсутствует. Склейка сегментов равна text |
| annotation_ids | Ref<Annotation>[] | Вычисляется по обратной ссылке; [AN1] |

Типы: document_root, title_page, abstract, foreword, preface, introduction, table_of_contents, scope, general_provisions, normative_references, amendment_history, amendment_entry, terms_and_definitions, definition, abbreviations_and_symbols, part, chapter, section, subsection, article, clause, subclause, paragraph, list_item, note, example, warning, appendix, annex, bibliography, alphabetical_index, index_entry, keywords_section, editorial_note, commentary, unknown. Окончательное объединение annex/appendix открыто. RU/EN-указатели представлены отдельными alphabetical_index с language и дочерними index_entry; номер печатается без изменений, переход к определению хранится как DocumentReference.

Служебные строки выгрузки (колонтитул, подвал портала, строка о подготовке текста, комментарий портала и отсылка к сравнительному анализу) не входят в `text`, не становятся сегментами и не хранятся. Профиль BASE отбрасывает их по общему списку игнорируемых строк. В покрытии текста они учитываются только счётчиком. Если такая строка разрывает элемент, узел хранит несколько сегментов. Непрерывный элемент — это один сегмент, у которого `text` элемента равен `text` сегмента.

## TextSegment

Вложенное значение StructuralElement. Один сегмент — один непрерывный срез производного файла.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `order_index` | `Int` | Да | — | С 0 без пропусков внутри элемента | `0` |
| `text` | `Str` | Да | — | Дословный кусок файла, без отброшенных служебных строк | `…- См.` |
| `source_location_id` | `Ref<SourceLocation>` | Да | — | Ровно один локатор `kind=text` на весь кусок сегмента | `L10` |
| `joiner_after` | `Str` | Нет | — | Дословные символы между этим сегментом и следующим. Нет у последнего сегмента. Служебная строка в joiner не входит | `\n` |

`StructuralElement.text` равен склейке `text` и `joiner_after` по возрастанию `order_index`. Отсутствующий joiner в склейку не добавляет символов. Пример разрыва: сегмент 0 — `…- См.` и joiner `\n`, сегмент 1 — `предыдущую редакцию)` без joiner. Текст элемента — `…- См.\nпредыдущую редакцию)`. Подвал между этими кусками в строку не входит.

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
| amendment_type | Enum | Объединение перечней комплекта и S006 §7.2: addition, modification, replacement, deletion, repeal, correction, renumbering, applicability_change, effective_date_change, mixed, unknown. deletion — исключение элемента; correction — исправление без смены состава нормы; applicability_change и effective_date_change — смена условий применения и даты вступления; mixed допустим только у записи истории, которая содержит несколько операций |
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
| operation_id, order_index, operation_type | ID, Int, Enum | OP1, 0, addition; тип из перечня DocumentAmendment кроме mixed |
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
| status, provenance | Enum, Str | draft, validated, approved, retired и основание изменения. draft — создан или изменён и не утверждён; validated — прошёл автоматические проверки; approved — утверждён для разбора; retired — снят |

См. [правила профилей](parser_profiles.md). Контракт DSL открыт.

Изменение общего семейного профиля проходит регрессионную проверку на примерах семейства. Для публикационного разбора выбирается только статус `approved`. Профили `draft`, `validated` и `retired` автоматически не выбираются. Исправленный профиль регистрируется новой версией.

## UNDM Schema Version

Версия логической схемы независима от релиза приложения, версии ядра парсера, профиля и chunking. Предлагаемый формат — `MAJOR.MINOR.PATCH`; `0.1.0` является проектным placeholder, а не утверждённой версией реализации.

| Поле | Тип | Смысл и пример |
|---|---|---|
| schema_version | Str | Номер логической модели, `0.1.0` |
| schema_checksum | Str | SHA-256 точных байтов применённых JSON Schema |
| migration_status | Enum | not_required, required, complete, blocked |
| migration_reference | Str? | Идентификатор плана преобразования старого снимка |

Версия и хеш схемы хранятся в SnapshotManifest. Одинаковый snapshot_id указывает на одну schema_version. MAJOR означает несовместимое изменение, MINOR — обратно совместимое расширение, PATCH — исправление спецификации без изменения смысла записей. История схем и миграций сохраняется вместе со снимками. Подмножество v3 для моделей B–E меняет схему как MINOR и помечается в JSON Schema значением `provisional`.

## SnapshotManifest

Неизменяемый снимок одной опубликованной редакции. Поле `snapshot_id` у RetrievalChunk, IndexManifest и Evidence ссылается на эту запись.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `snapshot_id` | `ID` | Да | — | Неизменяемый идентификатор снимка | `S1` |
| `version_id` | `Ref<DocumentVersion>` | Да | — | Редакция, которую фиксирует снимок | `V1` |
| `schema_version` | `Str` | Да | — | Совпадает с версией схемы пакета | `0.1.0` |
| `schema_checksum` | `Str` | Да | — | SHA-256 точных байтов применённых JSON Schema | `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad` |
| `parsing_run_id` | `Ref<ParsingRun>` | Да | — | Запуск, давший дерево этого снимка | `P1` |
| `chunking_version` | `Str` | Нет | — | Присутствует, если в снимок входят чанки | `1.0.0` |
| `collection_checksums` | map `Str` → `Str` | Да | — | SHA-256 канонических байтов каждой коллекции пакета | `{structural_elements: ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad}` |
| `published_at` | `Instant` | Да | — | UTC публикации снимка | `2026-12-08T09:04:00Z` |
| `parent_snapshot_id` | `Ref<SnapshotManifest>` | Нет | — | Предыдущий снимок той же редакции; граф без циклов | `S0` |

Повторный разбор той же редакции создаёт новый snapshot_id. Идентификаторы элементов внутри нового снимка не обязаны совпадать с предыдущим разбором.

## CorpusSnapshot

Набор опубликованных снимков редакций, с которым работает один запрос, и указатель на поколение поисковых проекций.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `corpus_snapshot_id` | `ID` | Да | — | Неизменяемый идентификатор набора | `CS1` |
| `snapshot_ids` | `Ref<SnapshotManifest>[]` | Да | — | Непустой список без повторов | `[S1, S2]` |
| `generation_id` | `ID` | Нет | — | Поколение индекса, опубликованное для этого набора. Отсутствует, пока индекс не готов | `GEN1` |
| `published_at` | `Instant` | Да | — | UTC публикации набора | `2026-12-08T09:05:00Z` |
| `parent_corpus_snapshot_id` | `Ref<CorpusSnapshot>` | Нет | — | Предыдущий набор; граф без циклов | `CS0` |

Если `generation_id` задан, у каждого снимка из `snapshot_ids` есть IndexManifest с тем же `generation_id` и состоянием `ready`. Поколение в состоянии `building` в набор не входит.

## AccessGrant

Реестр допуска экземпляра. Ограничения наследуют производные артефакты, чанки, Evidence и цитаты. Действующее разрешение экземпляра — единственная запись со статусом `confirmed`. Новая проверка переводит прежнюю подтверждённую запись в `revoked`. Экземпляр без подтверждённой записи остаётся в карантине соответствующего пути. Выход extraction_output без собственной записи наследует допуск входного original и может только сузить его.

Для текущего корпуса из открытых источников манифест записывает `send_to_provider=true`. Это значение оператора, а не подстановка отсутствующего поля.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `grant_id` | `ID` | Да | — | Идентификатор записи проверки | `G1` |
| `artifact_id` | `Ref<SourceArtifact>` | Да | — | Экземпляр, для которого подтверждён допуск | `A1` |
| `basis` | `Str` | Да | — | Основание доступа без секретов и без текста нормы | `открытый источник, манифест SYN-D1` |
| `allow_storage` | `Bool` | Да | — | Разрешение хранить байты | `true` |
| `allow_extraction` | `Bool` | Да | — | Разрешение извлекать производный текст | `true` |
| `send_to_provider` | `Bool` | Да | — | Разрешение отправить текст внешнему провайдеру моделей | `true` |
| `allow_indexing` | `Bool` | Да | — | Разрешение строить поисковую проекцию | `true` |
| `show_fragment` | `Bool` | Да | — | Разрешение показать дословный фрагмент пользователю | `true` |
| `audience_keys` | `Str[]` | Да | — | Непустой круг пользователей или групп | `[engineer]` |
| `status` | `Enum` | Да | — | confirmed, unconfirmed, revoked | `confirmed` |
| `reviewed_at` | `Instant` | Да | — | UTC проверки допуска | `2026-12-08T09:00:00Z` |

Чтение цитаты проверяет допуск заново. Ответ в чате хранит идентификаторы и `snapshot_id`, а не копию прав.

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
| snapshot_id, content_sha256 | Ref<SnapshotManifest>, Str | Снимок редакции и SHA-256 точных байтов поискового текста |

Размер и границы чанка определяет chunking_strategy. Поисковое обогащение, включая заголовок и родительский контекст, хранится только в RetrievalChunk.text. Цитата повторно извлекается из StructuralElement.text или соответствующего DocumentObject и SourceLocation. Ссылка каждого чанка должна сохранять document_id, version_id, parsing_run_id, иерархический путь и исходные элементы/объекты. Chunking и parsing — независимо версионируемые операции.

Полезная нагрузка точки Qdrant хранит `document_id`, `version_id`, `element_id`, `document_type`, печатный `number`, `language`, `parsing_run_id`, `snapshot_id`, `chunk_type` и `access_tags`. Статус документа в эту нагрузку не входит и не используется как фильтр: применимость определяет VersionScope.

## IndexManifest

| Поля | Тип | Смысл и пример |
|---|---|---|
| manifest_id, snapshot_id, generation_id | ID, Ref<SnapshotManifest>, ID | IM1, S1, GEN1. snapshot_id — снимок редакции, из которого собрана проекция |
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

У редакции, подготовленной к разбору, среди связанных `extraction_output` ровно один артефакт с `derivation_role=primary` и ноль или более `cross_check`. Парсер читает primary. Файл `cross_check` сверяет текст и числовые токены и в дерево не подаётся.

## Прикладной слой запроса

Контракт предварительный и в пакет UNDM не входит. Его фиксирует [ADR 0009](decisions/0009-v3-subset-and-contracts.md). Сервис запросов не читает хранилище чатов: сервис чатов передаёт карточку и пары реплик в QueryRequest. Сервер закрепляет `corpus_snapshot_id` и конфигурацию до завершения запроса.

Карточка контекста не является доказательством. Нормативное утверждение опирается только на Evidence этого запроса. Параметр среды из карточки используется как исходное условие пользователя.

### QueryScope

Область, которую сервер зафиксировал для одного запроса.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `mode` | `Enum` | Да | — | documents или all_available | `documents` |
| `requested_document_ids` | `Ref<Document>[]` | Да | — | Выбор пользователя. При all_available пуст: сервер раскрывает каталог | `[D1]` |
| `admitted_document_ids` | `Ref<Document>[]` | Да | — | Пересечение выбора с допуском пользователя. Пустой список запрос не исполняет | `[D1]` |
| `corpus_snapshot_id` | `Ref<CorpusSnapshot>` | Да | — | Набор снимков, закреплённый сервером | `CS1` |
| `user_id` | `Str` | Да | — | Пользователь конфигурации v3 | `user-a` |
| `context_card_revision` | `Int` | Нет | — | Номер переданной ревизии карточки. Нет у первого вопроса | `3` |
| `recent_pair_message_ids` | `ID[]` | Да | [] | Идентификаторы сообщений переданных пар, не больше четырёх | `[M1, M2]` |

### RecentPair

Одна подтверждённая пара основного чата. В запрос входят не больше двух пар.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `question_message_id` | `ID` | Да | — | Сообщение основного чата с kind=question | `M1` |
| `answer_message_id` | `ID` | Да | — | Ответ на этот вопрос со статусом complete или partial | `M2` |
| `question_text` | `Str` | Да | — | Текст вопроса | `Какой класс для аммиака 30 т?` |
| `answer_text` | `Str` | Да | — | Текст подтверждённого ответа | `При массе 30 т см. таблицу 2.` |

### QueryRequest

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `request_id` | `ID` | Да | — | Идентификатор запроса | `QR1` |
| `question` | `Str` | Да | — | Новый вопрос пользователя дословно | `А для второго класса?` |
| `query_scope` | `QueryScope` | Да | — | Зафиксированная область | `{mode: documents, admitted_document_ids: [D1]}` |
| `context_card` | `ContextCard` | Нет | — | Последняя готовая ревизия. Нет, если карточки ещё не было | `{revision: 3}` |
| `recent_pairs` | `RecentPair[]` | Да | [] | Не больше двух пар основного чата до текущего вопроса | `[P1]` |

Боковые сообщения и резюме в `recent_pairs` и в карточку запроса не входят. Пары со статусом ответа `failed` не передаются.

### SubQuery

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `subquery_id` | `ID` | Да | — | Стабилен внутри CondensedQuery | `SQ1` |
| `order_index` | `Int` | Да | — | С 0, уникален среди подвопросов | `0` |
| `aspect` | `Str` | Да | — | Самостоятельный информационный аспект | `класс опасности аммиака` |
| `semantic_query` | `Str` | Да | — | Смысловая формулировка для dense-поиска | `класс опасности аммиака при массе 30 т` |
| `lexical_terms` | `Str[]` | Да | [] | Обозначения, номера и термины для BM25. В v3 пишутся в трассу, в поиск идут с v4 | `[аммиак, 30 т]` |

### CondensedQuery

Результат конденсатора. Хранится в ответе и позволяет повторить поиск.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `condensed_question` | `Str` | Да | — | Самостоятельная формулировка нового вопроса | `Какой класс ОПО для аммиака массой 30 т?` |
| `subqueries` | `SubQuery[]` | Да | — | От 1 до 5 аспектов | `[SQ1]` |
| `answered_in_history` | `ID` | Нет | — | message_id прежнего ответа, если вопрос уже разбирался | `M2` |

Конденсатор получает карточку, не больше двух последних пар и новый вопрос. В финальную генерацию переписка не передаётся: туда входят системная инструкция, карточка, Evidence и `condensed_question`.

### VersionMember

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `document_id` | `Ref<Document>` | Да | — | Документ группы | `D1` |
| `version_id` | `Ref<DocumentVersion>` | Да | — | Редакция этого документа | `V1` |

### VersionGroup

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `group_id` | `ID` | Да | — | Идентификатор группы применимости | `VG1` |
| `label` | `Str` | Да | — | Видимая метка группы | `на июнь 2032` |
| `basis` | `Enum` | Да | — | explicit_edition, explicit_date, ambiguous, unknown, historical_comparison | `explicit_date` |
| `members` | `VersionMember[]` | Да | — | В одной группе у документа не больше одной редакции | `[{document_id: D1, version_id: V1}]` |

### VersionScope

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `scope_id` | `ID` | Да | — | Идентификатор области редакций ответа | `VS1` |
| `groups` | `VersionGroup[]` | Да | — | Непустой список групп. Историческое сравнение — отдельные группы | `[VG1]` |
| `warnings` | `Str[]` | Да | [] | Неустранимая неопределённость редакции или статуса | `[редакция не названа]` |

«Последняя загруженная» редакция группой не выбирается. Явно названная историческая редакция не заменяется более новой.

### QuoteSpan

Срез цитаты внутри одного сегмента.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `segment_index` | `Int` | Да | — | `order_index` существующего сегмента элемента | `0` |
| `start` | `Int` | Да | — | 0 ≤ start < end ≤ длина `text` сегмента | `0` |
| `end` | `Int` | Да | — | Полуоткрытый конец среза в тексте сегмента | `4` |

### Evidence

Роль `role` берётся из категорий S001, раздел о сохранении результатов поиска: основное требование, методика, определение, ограничение, исключение, нормативная ссылка, поясняющий материал.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `evidence_id` | `ID` | Да | — | Идентификатор доказательства внутри ответа | `EV1` |
| `subquery_id` | `ID` | Да | — | Подвопрос, для которого собрано доказательство | `SQ1` |
| `document_id` | `Ref<Document>` | Да | — | Входит в admitted_document_ids | `D1` |
| `version_id` | `Ref<DocumentVersion>` | Да | — | Входит в VersionScope ответа | `V1` |
| `snapshot_id` | `Ref<SnapshotManifest>` | Да | — | Снимок этой редакции внутри corpus_snapshot_id запроса | `S1` |
| `language` | `Language` | Да | — | Язык цитируемого текста | `ru` |
| `element_id` | `Ref<StructuralElement>` | Да | — | Элемент того же снимка | `E1` |
| `object_id` | `Ref<DocumentObject>` | Нет | — | Заполняется, когда опора — объект | `OB1` |
| `term_id` | `Ref<TermDefinition>` | Нет | — | Заполняется, когда опора — определение | `T1` |
| `source_locations` | `Ref<SourceLocation>[]` | Да | — | Непустой список, каждый локатор входит в локаторы элемента | `[L10]` |
| `quote` | `Str` | Да | — | Дословный фрагмент, подстрока `element.text` | `…- См.` |
| `spans` | `QuoteSpan[]` | Да | — | Непустое покрытие quote по сегментам | `[{segment_index: 0, start: 0, end: 6}]` |
| `role` | `Enum` | Да | — | primary_requirement, method, definition, limitation, exclusion, normative_reference, explanatory_material | `limitation` |

Склейка срезов `spans` с joiner между соседними сегментами, когда срезы доходят до границы сегмента, равна `quote`. Символы отброшенной служебной строки в `quote` не входят.

### Claim

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `claim_id` | `ID` | Да | — | Идентификатор утверждения | `CL1` |
| `subquery_id` | `ID` | Да | — | Подвопрос матрицы покрытия | `SQ1` |
| `statement` | `Str` | Да | — | Проверяемая формулировка | `При массе 30 т применяется порог таблицы 2.` |
| `claim_kind` | `Enum` | Да | — | direct_requirement — прямое нормативное требование; analytical_inference — аналитический вывод | `direct_requirement` |
| `conditions` | `Str` | Нет | — | Условие, включая параметр карточки как данное пользователя | `при массе аммиака 30 т` |
| `supporting_evidence_ids` | `Ref<Evidence>[]` | Да | — | Непустой список для утверждения, которое остаётся в ответе | `[EV1]` |
| `conflicting_evidence_ids` | `Ref<Evidence>[]` | Да | [] | Доказательства, которые утверждение не снимает | `[]` |

Утверждение без Evidence этого запроса в ответ не входит, даже если тот же текст есть в карточке контекста.

### Citation

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `citation_id` | `ID` | Да | — | Идентификатор карточки источника | `CIT1` |
| `evidence_id` | `Ref<Evidence>` | Да | — | Evidence того же ответа | `EV1` |
| `designation` | `Str` | Да | — | Обозначение документа из паспорта или исходной записи | `ГОСТ Р СИНТ-01` |
| `edition_label` | `Str` | Нет | — | Метка редакции. Нет, если редакция не установлена: показ говорит «не установлена» | `Редакция 2` |
| `printed_path` | `Str` | Да | — | Печатный путь элемента | `статья 16_1, пункт 2_1` |
| `locator_label` | `Str` | Да | — | Подпись локатора для пользователя | `производный текст, символы [0,6)` |

### Gap

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `gap_id` | `ID` | Да | — | Идентификатор пробела | `GP1` |
| `subquery_id` | `ID` | Нет | — | Подвопрос без опоры. Нет у пробела всей области | `SQ2` |
| `reason` | `Enum` | Да | — | no_evidence, outside_selection, version_uncertain, access_denied, invalid_citation, object_unverified | `no_evidence` |
| `description` | `Str` | Да | — | Что отсутствует, без достроенной нормы | `Порог для второго класса в выбранных документах не найден.` |

### AnswerSection

Разделы шаблона S001, агент синтеза ответа. Пустой раздел в массив не включается.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `kind` | `Enum` | Да | — | summary, requirements, elaboration, methods, formulas, tables_and_values, limitations, comparison, edition_changes, sources | `summary` |
| `text` | `Str` | Да | — | Текст раздела. Нормативные предложения ссылаются на claim_id | `Кратко: порог берётся из таблицы 2.` |
| `claim_ids` | `Ref<Claim>[]` | Да | [] | Утверждения раздела. У summary допустим пустой список, если резюме только называет пробел | `[CL1]` |

Порядок показа: краткое резюме, нормативные требования, раскрытие, методы, формулы, таблицы и значения, ограничения и условия, сопоставление документов, изменения редакций, первоисточники. В v3 разделы formulas и tables_and_values содержат производный текст MD с пометкой «производный текст, объект не проверен».

### AnswerPayload

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `answer_id` | `ID` | Да | — | Идентификатор ответа | `AN1` |
| `status` | `Enum` | Да | — | complete, partial, abstained, clarification, failed. clarification зарезервирован до v9 | `partial` |
| `condensed_query` | `CondensedQuery` | Да | — | Формулировка, по которой шёл поиск | `{condensed_question: Какой класс…}` |
| `version_scope` | `VersionScope` | Да | — | Группы редакций ответа | `{scope_id: VS1}` |
| `evidence` | `Evidence[]` | Да | [] | Доказательства этого запроса | `[EV1]` |
| `claims` | `Claim[]` | Да | [] | Проверенные утверждения | `[CL1]` |
| `citations` | `Citation[]` | Да | [] | Карточки, прошедшие цепочку цитаты | `[CIT1]` |
| `sections` | `AnswerSection[]` | Да | [] | Непустые разделы шаблона по порядку | `[{kind: summary}]` |
| `gaps` | `Gap[]` | Да | [] | Явные пробелы | `[GP1]` |
| `corpus_snapshot_id` | `Ref<CorpusSnapshot>` | Да | — | Тот же набор, что в QueryScope. Снимок редакции хранится в Evidence.snapshot_id | `CS1` |

## Прикладной слой чатов

Записи диалога хранятся отдельно от UNDM по [ADR 0008](decisions/0008-chat-history-store.md). Системные Instant этого слоя не являются нормативными датами.

### Chat

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `chat_id` | `ID` | Да | — | Идентификатор чата | `CH1` |
| `owner_user_id` | `Str` | Да | — | Владелец; чужой чат для чтения недоступен | `user-a` |
| `title` | `Str` | Да | — | Заголовок из первого вопроса, далее сохраняется | `Класс для аммиака` |
| `created_at` | `Instant` | Да | — | UTC создания | `2026-12-08T10:00:00Z` |
| `updated_at` | `Instant` | Да | — | UTC последнего изменения, не раньше created_at | `2026-12-08T10:05:00Z` |
| `deleted_at` | `Instant` | Нет | — | Мягкое удаление. Пока поле есть, новые ответы не записываются | `2026-12-08T11:00:00Z` |
| `selection_revision` | `Int` | Да | — | Номер действующего Selection, с 1 | `1` |

### Selection

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `chat_id` | `Ref<Chat>` | Да | — | Чат-владелец | `CH1` |
| `revision` | `Int` | Да | — | Уникальна в чате, с 1 | `1` |
| `mode` | `Enum` | Да | — | documents или all_available | `documents` |
| `document_ids` | `Ref<Document>[]` | Да | [] | При documents — выбранные документы. При all_available пуст | `[D1, D2]` |
| `updated_at` | `Instant` | Да | — | UTC этой ревизии | `2026-12-08T10:00:00Z` |

### Message

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `message_id` | `ID` | Да | — | Идентификатор сообщения | `M1` |
| `chat_id` | `Ref<Chat>` | Да | — | Чат-владелец | `CH1` |
| `thread` | `Enum` | Да | — | main или side | `main` |
| `role` | `Enum` | Да | — | user или assistant | `user` |
| `kind` | `Enum` | Да | — | question, answer, side_question, side_answer, summary | `question` |
| `text` | `Str` | Да | — | Текст сообщения | `Какой класс для аммиака 30 т?` |
| `status` | `Enum` | Да | — | confirmed, pending, complete, partial, abstained, failed, cancelled | `confirmed` |
| `client_operation_id` | `Str` | Да | — | Уникален среди операций чата | `op-1` |
| `reply_to` | `ID` | Нет | — | message_id вопроса для ответа | `M1` |
| `boundary_message_id` | `ID` | Нет | — | Для бокового сообщения и резюме: последнее учтённое основное сообщение | `M2` |
| `message_refs` | `ID[]` | Да | [] | Ссылки на сообщения основного чата | `[M2]` |
| `created_at` | `Instant` | Да | — | UTC записи | `2026-12-08T10:01:00Z` |
| `query_scope` | `QueryScope` | Нет | — | Обязателен у основного ответа | `{corpus_snapshot_id: CS1}` |
| `answer_id` | `ID` | Нет | — | Ссылка на AnswerPayload основного ответа. В чате хранятся идентификаторы доказательств и снимок | `AN1` |

Вопрос принимается со статусом `confirmed`. Ответ создаётся со статусом `pending` и завершается одним из статусов AnswerPayload либо `failed`.

### Summary

Неизменяемая запись. Текст резюме совпадает с текстом сообщения `kind=summary` и после записи не меняется.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `summary_id` | `ID` | Да | — | Идентификатор резюме | `SUM1` |
| `chat_id` | `Ref<Chat>` | Да | — | Чат | `CH1` |
| `message_id` | `ID` | Да | — | Сообщение side с kind=summary | `M9` |
| `boundary_message_id` | `ID` | Да | — | Последнее подтверждённое основное сообщение, вошедшее в итог | `M2` |
| `text` | `Str` | Да | — | Вопросы, выводы, ограничения и открытые вопросы | `Вопрос о классе аммиака.` |
| `citation_ids` | `ID[]` | Да | [] | Citation ответов на границе и раньше | `[CIT1]` |
| `created_at` | `Instant` | Да | — | UTC создания. Повторная кнопка создаёт новое резюме | `2026-12-08T10:20:00Z` |

Резюме без подтверждённых основных сообщений не создаётся. Поздние основные сообщения байты резюме не меняют.

### OperationRecord

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `client_operation_id` | `Str` | Да | — | Ключ идемпотентности, уникален в чате | `op-1` |
| `chat_id` | `Ref<Chat>` | Да | — | Чат операции | `CH1` |
| `operation` | `Enum` | Да | — | main_query, side_query, summary, delete | `main_query` |
| `status` | `Enum` | Да | — | accepted, pending, complete, failed, cancelled | `complete` |
| `created_at` | `Instant` | Да | — | UTC приёма операции | `2026-12-08T10:01:00Z` |

Повтор с тем же `client_operation_id` возвращает прежний результат и вторую запись не создаёт.

### ContextNorm

Норматив карточки. Строится из AnswerPayload без вызова модели.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `designation` | `Str` | Да | — | Обозначение, как его увидел ответ | `ГОСТ Р СИНТ-01` |
| `document_id` | `Ref<Document>` | Нет | — | Если документ разрешён в Evidence | `D1` |
| `version_id` | `Ref<DocumentVersion>` | Нет | — | Редакция из Evidence | `V1` |
| `element_id` | `Ref<StructuralElement>` | Нет | — | Элемент из Evidence | `E1` |
| `printed_path` | `Str` | Нет | — | Печатный путь | `статья 4, пункт 3` |
| `source_message_id` | `ID` | Да | — | Сообщение, из которого взят норматив | `M2` |

### ContextParameter

Параметр среды. Извлекается из текста вопроса пользователя. Значение без `source_message_id` отбрасывается.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `name` | `Str` | Да | — | Имя параметра | `вещество` |
| `value` | `Str` | Да | — | Значение, как его назвал пользователь | `аммиак` |
| `unit` | `Str` | Нет | — | Единица, если названа | `т` |
| `source_message_id` | `ID` | Да | — | Вопрос пользователя | `M1` |

Более поздний вопрос заменяет параметр с тем же именем.

### ContextConstraint

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `text` | `Str` | Да | — | Ограничение словами пользователя | `только для ОПО III класса` |
| `source_message_id` | `ID` | Да | — | Вопрос, в котором оно сказано | `M1` |

### ContextOpenQuestion

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `description` | `Str` | Да | — | Пробел прежнего ответа | `Порог для второго класса не найден.` |
| `source_message_id` | `ID` | Да | — | Ответ, в котором зафиксирован Gap | `M2` |

### ContextCard

Неизменяемая ревизия. Следующий вопрос читает последнюю готовую ревизию. Свежая пара приходит через `recent_pairs`, поэтому незавершённый экстрактор контекст не теряет.

| Поле | Тип | Обязательно | Default | Ограничение | Синтетический пример |
|---|---|---|---|---|---|
| `chat_id` | `Ref<Chat>` | Да | — | Чат | `CH1` |
| `revision` | `Int` | Да | — | С 1, уникальна в чате, без перезаписи | `1` |
| `boundary_message_id` | `ID` | Да | — | Последнее подтверждённое основное сообщение, вошедшее в ревизию | `M2` |
| `schema_version` | `Str` | Да | — | Версия схемы карточки | `context-card-1` |
| `norms` | `ContextNorm[]` | Да | [] | Нормативы из Evidence и Citation | `[{designation: ГОСТ Р СИНТ-01}]` |
| `parameters` | `ContextParameter[]` | Да | [] | Параметры из вопросов пользователя | `[{name: вещество, value: аммиак}]` |
| `constraints` | `ContextConstraint[]` | Да | [] | Ограничения пользователя | `[{text: только для ОПО III класса}]` |
| `open_questions` | `ContextOpenQuestion[]` | Да | [] | Gap прошлых ответов | `[{description: порог не найден}]` |
| `extractor_version` | `Str` | Да | — | Версия экстрактора | `context_card_extract_v1` |
| `created_at` | `Instant` | Да | — | UTC создания ревизии | `2026-12-08T10:02:00Z` |

Ревизия строится только из подтверждённых основных сообщений на границе и раньше. `norms` и `open_questions` берутся из AnswerPayload. `parameters` и `constraints` извлекает модель только из текста вопросов пользователя. Удаление чата удаляет все ревизии. Элемент карточки, документ которого больше недоступен, в запрос не переносится.


