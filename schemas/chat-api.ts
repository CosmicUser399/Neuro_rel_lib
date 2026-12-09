/* Сгенерировано из OpenAPI сервиса чатов.
 * Не редактировать вручную.
 */

export interface AcceptedQuery {
    question: Message;
    answer: Message;
}

export interface AnswerPayload {
    answer_id: string;
    status: "complete" | "partial" | "abstained" | "clarification" | "failed";
    condensed_query: CondensedQuery;
    version_scope: VersionScope;
    corpus_snapshot_id: string;
    evidence?: Evidence[];
    claims?: Claim[];
    citations?: Citation[];
    sections?: AnswerSection[];
    gaps?: Gap[];
}

export interface AnswerSection {
    kind: "summary" | "requirements" | "elaboration" | "methods" | "formulas" | "tables_and_values" | "limitations" | "comparison" | "edition_changes" | "sources";
    text: string;
    claim_ids?: string[];
}

export interface CatalogEdition {
    version_id: string;
    edition_label?: string;
}

export interface CatalogEntry {
    document_id: string;
    designation: string;
    title: string;
    document_type: "GOST" | "GOST_R" | "ISO" | "API" | "FZ" | "FNP" | "MU" | "PB" | "RB" | "SA" | "OTHER" | "UNKNOWN";
    languages: string[];
    editions: CatalogEdition[];
    restricted: boolean;
    show_fragment: boolean;
}

export interface Chat {
    chat_id: string;
    owner_user_id: string;
    title: string;
    created_at: string;
    updated_at: string;
    selection_revision: number;
    deleted_at?: string;
}

export interface Citation {
    citation_id: string;
    evidence_id: string;
    designation: string;
    printed_path: string;
    locator_label: string;
    edition_label?: string;
}

export interface Claim {
    claim_id: string;
    subquery_id: string;
    statement: string;
    claim_kind: "direct_requirement" | "analytical_inference";
    supporting_evidence_ids: string[];
    conflicting_evidence_ids?: string[];
    conditions?: string;
}

export interface CondensedQuery {
    condensed_question: string;
    subqueries: SubQuery[];
    answered_in_history?: string;
}

export interface ContextCard {
    chat_id: string;
    revision: number;
    boundary_message_id: string;
    schema_version: string;
    norms?: ContextNorm[];
    parameters?: ContextParameter[];
    constraints?: ContextConstraint[];
    open_questions?: ContextOpenQuestion[];
    extractor_version: string;
    created_at: string;
}

export interface ContextConstraint {
    text: string;
    source_message_id: string;
}

export interface ContextNorm {
    designation: string;
    source_message_id: string;
    document_id?: string;
    version_id?: string;
    element_id?: string;
    printed_path?: string;
}

export interface ContextOpenQuestion {
    description: string;
    source_message_id: string;
}

export interface ContextParameter {
    name: string;
    value: string;
    source_message_id: string;
    unit?: string;
}

export interface CreateChat {
    client_operation_id: string;
}

export interface DeleteChat {
    client_operation_id: string;
}

export interface ErrorEnvelope {
    code: string;
    message: string;
    retryable: boolean;
}

export interface Evidence {
    evidence_id: string;
    subquery_id: string;
    document_id: string;
    version_id: string;
    snapshot_id: string;
    language: string;
    element_id: string;
    source_locations: string[];
    quote: string;
    spans: QuoteSpan[];
    role: "primary_requirement" | "method" | "definition" | "limitation" | "exclusion" | "normative_reference" | "explanatory_material";
    object_id?: string;
    term_id?: string;
}

export interface Gap {
    gap_id: string;
    reason: "no_evidence" | "outside_selection" | "version_uncertain" | "access_denied" | "invalid_citation" | "object_unverified";
    description: string;
    subquery_id?: string;
}

export interface Message {
    message_id: string;
    chat_id: string;
    thread: "main" | "side";
    role: "user" | "assistant";
    kind: "question" | "answer" | "side_question" | "side_answer" | "summary";
    text: string;
    status: "confirmed" | "pending" | "complete" | "partial" | "abstained" | "failed" | "cancelled";
    client_operation_id: string;
    created_at: string;
    message_refs?: string[];
    reply_to?: string;
    boundary_message_id?: string;
    query_scope?: QueryScope;
    answer_id?: string;
}

export interface MessageView {
    message: Message;
    answer?: AnswerPayload;
}

export interface OperationRecord {
    client_operation_id: string;
    chat_id: string;
    operation: "main_query" | "side_query" | "summary" | "delete";
    status: "accepted" | "pending" | "complete" | "failed" | "cancelled";
    created_at: string;
}

export interface PostMessage {
    client_operation_id: string;
    text: string;
    selection: SelectionSnapshot;
}

export interface QueryRequest {
    request_id: string;
    question: string;
    query_scope: QueryScope;
    recent_pairs?: RecentPair[];
    context_card?: ContextCard;
}

export interface QueryScope {
    mode: "documents" | "all_available";
    requested_document_ids: string[];
    admitted_document_ids: string[];
    corpus_snapshot_id: string;
    user_id: string;
    recent_pair_message_ids?: string[];
    context_card_revision?: number;
}

export interface QuoteSpan {
    segment_index: number;
    start: number;
    end: number;
}

export interface RecentPair {
    question_message_id: string;
    answer_message_id: string;
    question_text: string;
    answer_text: string;
}

export interface Selection {
    chat_id: string;
    revision: number;
    mode: "documents" | "all_available";
    updated_at: string;
    document_ids?: string[];
}

export interface SelectionInput {
    mode: "documents" | "all_available";
    revision: number;
    client_operation_id: string;
    document_ids?: string[];
}

export interface SelectionSnapshot {
    mode: "documents" | "all_available";
    revision: number;
    document_ids?: string[];
}

export interface SideAccepted {
    message: Message;
    suggest_main_search: boolean;
    answer?: Message;
}

export interface SideRequest {
    client_operation_id: string;
    text: string;
    seen_boundary_message_id: string;
}

export interface SourceView {
    citation: Citation;
    snapshot_id: string;
    show_fragment: boolean;
    quote?: string;
    parent_context?: string;
    pdf_page?: number;
}

export interface SubQuery {
    subquery_id: string;
    order_index: number;
    aspect: string;
    semantic_query: string;
    lexical_terms?: string[];
}

export interface Summary {
    summary_id: string;
    chat_id: string;
    message_id: string;
    boundary_message_id: string;
    text: string;
    created_at: string;
    citation_ids?: string[];
}

export interface SummaryAccepted {
    summary: Summary;
    message: Message;
}

export interface SummaryRequest {
    client_operation_id: string;
}

export interface VersionGroup {
    group_id: string;
    label: string;
    basis: "explicit_edition" | "explicit_date" | "ambiguous" | "unknown" | "historical_comparison";
    members: VersionMember[];
}

export interface VersionMember {
    document_id: string;
    version_id: string;
}

export interface VersionScope {
    scope_id: string;
    groups: VersionGroup[];
    warnings?: string[];
}

export interface ViewState {
    chat_id: string;
    anchor_message_id: string;
}

export interface ViewStateInput {
    anchor_message_id: string;
}

export interface Workspace {
    chats: Chat[];
    catalog: CatalogEntry[];
    corpus_snapshot_id: string;
    messages?: Message[];
    active_chat?: Chat;
    selection?: Selection;
    anchor_message_id?: string;
    notice?: string;
}
