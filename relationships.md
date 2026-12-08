# Связи и ограничения целостности

```mermaid
erDiagram
    DOCUMENT ||--o{ DOCUMENT_VERSION : contains
    DOCUMENT_VERSION o|--o{ DOCUMENT_VERSION : precedes
    DOCUMENT_VERSION ||--o| DOCUMENT_METADATA : has
    DOCUMENT_VERSION ||--o{ VERSION_ARTIFACT : associates
    SOURCE_ARTIFACT ||--o{ VERSION_ARTIFACT : associates
    SOURCE_ARTIFACT ||--o{ SOURCE_LOCATION : locates
    SOURCE_LOCATION }o--o{ SOURCE_LOCATION : maps_upstream
    SOURCE_ARTIFACT ||--o{ EXTRACTION_RUN : supplies
    EXTRACTION_RUN o|--|{ SOURCE_ARTIFACT : produces
    DOCUMENT_VERSION ||--o{ PARSING_RUN : parsed_by
    PARSING_RUN }o--|{ SOURCE_ARTIFACT : consumes
    DOCUMENT_METADATA ||--o{ ORGANIZATION_ROLE : assigns
    ORGANIZATION ||--o{ ORGANIZATION_ROLE : participates
    DOCUMENT_VERSION ||--o{ STATUS_ASSERTION : records
    STATUS_ASSERTION }o--|{ SOURCE_LOCATION : supported_by
    FIELD_EVIDENCE }o--|{ SOURCE_LOCATION : supported_by
    PARSING_RUN o|--o{ FIELD_EVIDENCE : produced
```

| Связь | Кардинальность и владелец |
|---|---|
| Document ↔ DocumentVersion | 1 → 0..*. Каждая версия имеет одного владельца. |
| DocumentVersion ↔ predecessor | У версии 0..1 предшественник. Последующих версий 0..*. Документ общий, граф ацикличен. |
| DocumentVersion ↔ DocumentMetadata | 1 → 0..1. Паспорт идентифицируется ключом редакции. |
| DocumentVersion ↔ SourceArtifact | 0..* ↔ 0..* через VersionArtifact. Ключ (version_id, artifact_id, language без учёта регистра, role). Связываются оригиналы, а выходы достижимы через ExtractionRun. association_evidence имеет 1..* позиции в оригинале или подтверждающем артефакте. |
| SourceArtifact ↔ SourceLocation | 1 → 0..*. Обратное отображение 0..* → 0..* через upstream_location_ids, из выхода к входу одного ExtractionRun. |
| ExtractionRun ↔ SourceArtifact | У запуска ровно один вход original и 1..* выходов extraction_output. Оригинал участвует в 0..* запусках. Выход имеет ровно один породивший запуск. |
| ParsingRun ↔ SourceArtifact | Каждый запуск читает 1..* входов. Артефакт читают 0..* запусков. |
| ParsingRun ↔ DocumentVersion | Запуск принадлежит ровно одной редакции. Редакция имеет 0..* запусков. |
| Passport ↔ Organization | 0..* ↔ 0..* через вложенный OrganizationRole. |
| Document, DocumentVersion, DocumentMetadata, Organization ↔ FieldEvidence | У владельца 0..* записей доказательства, при заполненных полях действуют условия словаря. У доказательства 1..* позиций и 0..1 запуск. |
| DocumentVersion ↔ StatusAssertion | У версии 0..* утверждений. У утверждения 1..* позиций. |
| DocumentMetadata ↔ ClassificationCode | У паспорта 0..* классификаций. У классификации 1..* исходных позиций. |
| DocumentVersion ↔ edition_evidence | 0..* ссылок, как минимум одна для заявленного ключа или связи с предыдущей редакцией. |

В пределах пакета ссылки разрешаются внутри согласованного набора записей. Подтверждённый ключ редакции уникален в пределах Document, авторитетный ключ документа уникален в своём пространстве выдачи. Связанные артефакты, места и запуски не могут исчезать из пакета, пока существуют входящие ссылки. Отдельная проекция индекса может пересоздаваться независимо.

## Предварительные связи B–E

```mermaid
erDiagram
    DocumentVersion ||--o{ StructuralElement : contains
    ParsingRun ||--o{ StructuralElement : produces
    StructuralElement o|--o{ StructuralElement : parents
    StructuralElement ||--o{ DocumentObject : contains
    DocumentObject ||--|{ ObjectRepresentation : presents
    StructuralElement ||--o{ TermDefinition : defines
    DocumentVersion ||--o{ Annotation : contextualizes
    StructuralElement o|--o{ Annotation : anchors_element
    DocumentObject o|--o{ Annotation : anchors_object
    TermDefinition o|--o{ Annotation : anchors_term
    DocumentVersion ||--o{ DocumentReference : scopes
    Document ||--o{ DocumentAmendment : target
    Document o|--o{ DocumentAmendment : amending
    DocumentVersion o|--o{ DocumentAmendment : associated_edition
    DocumentAmendment ||--o{ AmendmentOperation : enumerates
    DocumentAmendment }o--o{ Annotation : correlates
    DocumentAmendment }o--o{ StructuralElement : cites_history
    ParserProfile ||--o{ ParsingRun : configures
    ParsingRun ||--o{ ValidationReport : validates
    ValidationReport ||--o{ ValidationIssue : enumerates
    ParsingRun ||--o{ RetrievalChunk : anchors
    RetrievalChunk }o--o{ StructuralElement : indexes
    EmbeddingConfiguration o|--o{ IndexManifest : configures
    IndexManifest ||--o| GraphProjection : describes
    RetrievalConfiguration ||--o{ RetrievalTrace : configures
    RetrievalTrace ||--o{ RetrievalHit : records
    UNDM_SCHEMA_VERSION ||--o{ IndexManifest : versions_snapshot
```

| Связь | Ключ и кардинальность |
|---|---|
| Редакция и дерево | 0..* элементов на редакцию в истории запусков. В опубликованном дереве для редакции один виртуальный корень и у каждого прочего узла ровно один родитель в этом дереве. Порядок уникален среди соседей. Повторяющиеся номера в разных ветвях допустимы |
| Элемент и объекты/термины | 0..* у владельца; один родитель/исходный элемент у записи в той же редакции. Объект имеет 1..* представлений при публикации |
| Аннотация | Одна версия контекста, 0..1 разрешённая цель из объединения version/element/paragraph/object/term; на цели 0..* комментариев. Обратный список вычисляется |
| Ссылка | Ровно один исходный узел из допустимых типов; у resolved одна цель с согласованным типом и редакцией. У unresolved и ambiguous отсутствует подтверждённое ребро. Ссылочные циклы допустимы, обход ограничен |
| Изменение | Один target Document; 0..1 amending Document и 0..1 target_version. Записи истории, затронутые элементы и аннотации — 0..*; каждая ссылка проверена по роли. Источник истории может находиться в другой редакции того же изменяемого документа |
| Операция | 0..* операций у одного изменения; ключ внутри изменения, порядок уникален. До/после — 0..1 редакции каждая, обе принадлежат target_document_id |
| Профиль, запуск и отчёт | 0..1 родительская ревизия профиля, наследование ациклично. Один применённый профиль на запуск, 0..* отчётов на запуск и 0..* нарушений на отчёт |
| Проекции | У чанка один запуск и минимум один якорь. У графового поколения один манифест. Поисковые попадания идентифицируются в трассе; переходы хранят причину и начальный hit |
| UNDM schema version | Один опубликованный снимок использует ровно одну версию и checksum схемы. Миграция создаёт новую версию снимка и оставляет старый доступным |
| Все локаторы | Модель B–E использует SourceLocation из A. При наличии разных представлений цепочка отображения проверяется до опубликованного оригинала или заканчивается честным локатором производного файла |

## Версионность и изменения

```mermaid
flowchart LR
  D["Document D1"] --> V0["Редакция V0"]
  D --> V1["Редакция V1"]
  V1 -->|Подтверждённый predecessor| V0
  X["Изменяющий Document D2"] --> A["DocumentAmendment"]
  A --> D
  A -->|Связанная редакция| V1
  A --> O["AmendmentOperation с отдельными датами"]
  O -->|Проверенные цели до и после| V0
  O -->|Проверенные цели до и после| V1
  V1 --> H["amendment_history и Annotation"]
  H -->|Локаторы и ссылки| A
  V1 --> P1["ParsingRun P1"]
  V1 --> P2["ParsingRun P2 после смены профиля"]
```

Нормативные связи «предшествует» и «изменяет» имеют разные смыслы. Несколько событий изменения могут относиться к одной редакции. Публикация уточнённого разбора создаёт новый снимок без автоматического появления новой редакции. Для перехода между редакциями требуется отдельное подтверждение соответствия элементов, например при перенумерации.

