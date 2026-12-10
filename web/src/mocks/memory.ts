import type {
    AcceptedQuery,
    AnswerPayload,
    CatalogEntry,
    Chat,
    Citation,
    ContextCard,
    DeleteChat,
    Evidence,
    Message,
    MessageView,
    PostMessage,
    QueryScope,
    Selection,
    SelectionInput,
    SideAccepted,
    SideRequest,
    SourceView,
    Summary,
    SummaryAccepted,
    SummaryRequest,
    ViewState,
    ViewStateInput,
    Workspace,
} from "@contracts";

import {
    ApiClientError,
    type ChatClient,
} from "../api/client";

const SNAPSHOT = "CS-demo";
const USERS = new Set(["user-a", "user-b"]);

interface Saved {
    kind: "selection" | "main" | "side" | "summary" | "delete";
    value: Selection | AcceptedQuery | SideAccepted | SummaryAccepted | null;
}

interface ChatBag {
    chat: Chat;
    selection: Selection;
    messages: Message[];
    answers: Map<string, AnswerPayload>;
    cards: ContextCard[];
    anchor?: string;
    ops: Map<string, Saved>;
    pages: Map<string, number>;
}

export interface MemoryOptions {
    emptyCatalog?: boolean;
    failCatalogTimes?: number;
    answerDelayMs?: number;
    seed?: boolean;
}

export class MemoryStore {
    readonly snapshot = SNAPSHOT;

    private readonly chats = new Map<string, ChatBag>();

    private readonly created = new Map<string, Chat>();

    private readonly failedOnce = new Set<string>();

    private seq = 100;

    private tick = 0;

    private failCatalogTimes: number;

    private readonly emptyCatalog: boolean;

    private readonly answerDelayMs: number;

    constructor(options: MemoryOptions = {}) {
        this.failCatalogTimes = options.failCatalogTimes ?? 0;
        this.emptyCatalog = options.emptyCatalog ?? false;
        this.answerDelayMs = options.answerDelayMs ?? 0;
        if (options.seed !== false) {
            this.seed();
        }
    }

    workspace(userId: string, chatId?: string): Workspace {
        this.requireUser(userId);
        if (this.failCatalogTimes > 0) {
            this.failCatalogTimes -= 1;
            this.fail(
                503,
                "catalog_unavailable",
                "Не удалось загрузить каталог",
                true,
            );
        }
        const chats = this.listChats(userId);
        const data: Workspace = {
            chats,
            catalog: this.catalog(userId),
            corpus_snapshot_id: this.snapshot,
            messages: [],
        };
        if (!chatId) {
            return copy(data);
        }
        const bag = this.chats.get(chatId);
        const visible =
            bag !== undefined &&
            bag.chat.owner_user_id === userId &&
            bag.chat.deleted_at === undefined;
        if (!visible || bag === undefined) {
            data.notice = "Чат не найден";
            return copy(data);
        }
        data.active_chat = bag.chat;
        data.selection = bag.selection;
        data.messages = bag.messages;
        if (bag.anchor) {
            data.anchor_message_id = bag.anchor;
        }
        return copy(data);
    }

    catalog(userId: string): CatalogEntry[] {
        this.requireUser(userId);
        if (this.emptyCatalog) {
            return [];
        }
        return copy(CATALOG);
    }

    createChat(userId: string, operationId: string): Chat {
        this.requireUser(userId);
        const key = `${userId}:${operationId}`;
        const found = this.created.get(key);
        if (found) {
            return copy(found);
        }
        const now = this.now();
        const chat: Chat = {
            chat_id: this.nextId("chat"),
            owner_user_id: userId,
            title: "Новый чат",
            created_at: now,
            updated_at: now,
            selection_revision: 1,
        };
        const selection: Selection = {
            chat_id: chat.chat_id,
            revision: 1,
            mode: "all_available",
            updated_at: now,
        };
        this.chats.set(chat.chat_id, {
            chat,
            selection,
            messages: [],
            answers: new Map(),
            cards: [],
            ops: new Map(),
            pages: new Map(),
        });
        this.created.set(key, chat);
        return copy(chat);
    }

    putSelection(
        userId: string,
        chatId: string,
        body: SelectionInput,
    ): Selection {
        const bag = this.owned(userId, chatId);
        const saved = this.recall(bag, body.client_operation_id, "selection");
        if (saved) {
            return copy(saved as Selection);
        }
        this.ensureLive(bag);
        if (body.revision !== bag.selection.revision) {
            this.fail(
                409,
                "stale_selection",
                "Ревизия выбора устарела",
            );
        }
        const ids = body.document_ids ?? [];
        if (body.mode === "all_available" && ids.length > 0) {
            this.fail(
                422,
                "invalid_selection",
                "В режиме всех документов список пуст",
            );
        }
        this.ensureKnown(userId, ids);
        const now = this.now();
        const selection: Selection = {
            chat_id: chatId,
            revision: bag.selection.revision + 1,
            mode: body.mode,
            updated_at: now,
        };
        if (body.mode === "documents" && ids.length > 0) {
            selection.document_ids = [...ids];
        }
        bag.selection = selection;
        bag.chat = {
            ...bag.chat,
            selection_revision: selection.revision,
            updated_at: now,
        };
        bag.ops.set(body.client_operation_id, {
            kind: "selection",
            value: selection,
        });
        return copy(selection);
    }

    postMessage(
        userId: string,
        chatId: string,
        body: PostMessage,
    ): AcceptedQuery {
        const bag = this.owned(userId, chatId);
        const saved = this.recall(bag, body.client_operation_id, "main");
        if (saved) {
            return copy(saved as AcceptedQuery);
        }
        this.ensureLive(bag);
        if (
            body.text.includes("сбой сохранения") &&
            !this.failedOnce.has(body.client_operation_id)
        ) {
            this.failedOnce.add(body.client_operation_id);
            this.fail(503, "unavailable", "Не удалось сохранить", true);
        }
        this.requireSameSelection(bag, body);
        if (
            bag.selection.mode === "documents" &&
            (bag.selection.document_ids ?? []).length === 0
        ) {
            this.fail(409, "empty_selection", "Выберите документы");
        }
        const scope = this.scope(userId, bag);
        const asked = this.now();
        const answered = this.now();
        const question: Message = {
            message_id: this.nextId("msg"),
            chat_id: chatId,
            thread: "main",
            role: "user",
            kind: "question",
            text: body.text,
            status: "confirmed",
            client_operation_id: body.client_operation_id,
            created_at: asked,
        };
        const answer: Message = {
            message_id: this.nextId("msg"),
            chat_id: chatId,
            thread: "main",
            role: "assistant",
            kind: "answer",
            text: "Ответ готовится",
            status: "pending",
            client_operation_id: body.client_operation_id,
            created_at: answered,
            reply_to: question.message_id,
            query_scope: scope,
        };
        const accepted: AcceptedQuery = { question, answer };
        const title =
            bag.chat.title === "Новый чат" ? body.text : bag.chat.title;
        bag.chat = { ...bag.chat, title, updated_at: answered };
        bag.messages.push(question, answer);
        bag.ops.set(body.client_operation_id, {
            kind: "main",
            value: accepted,
        });
        const pending = copy(answer);
        this.scheduleAnswer(bag, answer.message_id, body.text);
        return { question: copy(question), answer: pending };
    }

    getMessage(
        userId: string,
        chatId: string,
        messageId: string,
    ): MessageView {
        const bag = this.live(userId, chatId);
        const message = bag.messages.find(
            (item) => item.message_id === messageId,
        );
        if (!message) {
            this.fail(404, "not_found", "Сообщение не найдено");
        }
        const view: MessageView = { message: copy(message) };
        const answer = bag.answers.get(messageId);
        if (answer) {
            view.answer = copy(answer);
        }
        return view;
    }

    postSide(
        userId: string,
        chatId: string,
        body: SideRequest,
    ): SideAccepted {
        const bag = this.owned(userId, chatId);
        const saved = this.recall(bag, body.client_operation_id, "side");
        if (saved) {
            return copy(saved as SideAccepted);
        }
        this.ensureLive(bag);
        const confirmed = bag.messages.filter(isConfirmedMain);
        const known = new Set(confirmed.map((item) => item.message_id));
        if (!known.has(body.seen_boundary_message_id)) {
            const empty = confirmed.length === 0;
            this.fail(
                409,
                empty ? "no_confirmed_messages" : "stale_boundary",
                empty
                    ? "В основном чате ещё нет подтверждённых сообщений"
                    : "Граница бокового чата не подтверждена",
            );
        }
        const now = this.now();
        const suggest = needsSearch(body.text);
        const question: Message = {
            message_id: this.nextId("msg"),
            chat_id: chatId,
            thread: "side",
            role: "user",
            kind: "side_question",
            text: body.text,
            status: "confirmed",
            client_operation_id: body.client_operation_id,
            created_at: now,
            boundary_message_id: body.seen_boundary_message_id,
            message_refs: [body.seen_boundary_message_id],
        };
        const answerText = suggest
            ? "Этот вопрос требует нового поиска. " +
              "Перенесите его в основной чат."
            : "По подтверждённому основному диалогу.";
        const answer: Message = {
            message_id: this.nextId("msg"),
            chat_id: chatId,
            thread: "side",
            role: "assistant",
            kind: "side_answer",
            text: answerText,
            status: "complete",
            client_operation_id: body.client_operation_id,
            created_at: now,
            reply_to: question.message_id,
            boundary_message_id: body.seen_boundary_message_id,
        };
        const accepted: SideAccepted = {
            message: question,
            suggest_main_search: suggest,
            answer,
        };
        bag.messages.push(question, answer);
        bag.chat = { ...bag.chat, updated_at: now };
        bag.ops.set(body.client_operation_id, {
            kind: "side",
            value: accepted,
        });
        return copy(accepted);
    }

    postSummary(
        userId: string,
        chatId: string,
        body: SummaryRequest,
    ): SummaryAccepted {
        const bag = this.owned(userId, chatId);
        const saved = this.recall(bag, body.client_operation_id, "summary");
        if (saved) {
            return copy(saved as SummaryAccepted);
        }
        this.ensureLive(bag);
        const confirmed = bag.messages.filter(isConfirmedMain);
        const questions = confirmed.filter((item) => item.kind === "question");
        if (questions.length === 0 || confirmed.length === 0) {
            this.fail(
                409,
                "no_confirmed_messages",
                "В основном чате ещё нет подтверждённых сообщений",
            );
        }
        const boundary = confirmed[confirmed.length - 1];
        if (!boundary) {
            this.fail(
                409,
                "no_confirmed_messages",
                "В основном чате ещё нет подтверждённых сообщений",
            );
        }
        const now = this.now();
        const lines = questions.map(
            (item) => `- ${item.message_id}: ${item.text}`,
        );
        const text = [
            "Вопросы:",
            ...lines,
            "",
            "Подтверждённые выводы:",
            "- нет",
            "",
            "Ограничения:",
            "- нет",
            "",
            "Открытые вопросы:",
            "- нет",
        ].join("\n");
        const message: Message = {
            message_id: this.nextId("msg"),
            chat_id: chatId,
            thread: "side",
            role: "assistant",
            kind: "summary",
            text,
            status: "confirmed",
            client_operation_id: body.client_operation_id,
            created_at: now,
            boundary_message_id: boundary.message_id,
            message_refs: confirmed.map((item) => item.message_id),
        };
        const summary: Summary = {
            summary_id: this.nextId("sum"),
            chat_id: chatId,
            message_id: message.message_id,
            boundary_message_id: boundary.message_id,
            text,
            created_at: now,
        };
        const accepted: SummaryAccepted = { summary, message };
        bag.messages.push(message);
        bag.chat = { ...bag.chat, updated_at: now };
        bag.ops.set(body.client_operation_id, {
            kind: "summary",
            value: accepted,
        });
        return copy(accepted);
    }

    deleteChat(userId: string, chatId: string, body: DeleteChat): void {
        const bag = this.owned(userId, chatId);
        const saved = bag.ops.get(body.client_operation_id);
        if (saved) {
            if (saved.kind !== "delete") {
                this.fail(
                    409,
                    "operation_conflict",
                    "Идентификатор операции уже использован",
                );
            }
            return;
        }
        this.ensureLive(bag);
        const now = this.now();
        bag.messages = bag.messages.map((item) =>
            item.kind === "answer" && item.status === "pending"
                ? { ...item, status: "cancelled" }
                : item,
        );
        bag.chat = { ...bag.chat, deleted_at: now, updated_at: now };
        bag.cards = [];
        delete bag.anchor;
        bag.ops.set(body.client_operation_id, {
            kind: "delete",
            value: null,
        });
    }

    getCitation(
        userId: string,
        chatId: string,
        citationId: string,
    ): SourceView {
        const bag = this.live(userId, chatId);
        for (const payload of bag.answers.values()) {
            const citation = payload.citations?.find(
                (item) => item.citation_id === citationId,
            );
            if (!citation) {
                continue;
            }
            const evidence = payload.evidence?.find(
                (item) => item.evidence_id === citation.evidence_id,
            );
            if (!evidence) {
                continue;
            }
            const entry = this.catalog(userId).find(
                (item) => item.document_id === evidence.document_id,
            );
            if (!entry) {
                this.fail(404, "not_found", "Источник не найден");
            }
            const view: SourceView = {
                citation: copy(citation),
                snapshot_id: evidence.snapshot_id,
                show_fragment: entry.show_fragment,
            };
            if (!entry.show_fragment) {
                return view;
            }
            view.quote = evidence.quote;
            view.parent_context = "Раздел, в котором находится фрагмент.";
            const page = bag.pages.get(citationId);
            if (page !== undefined) {
                view.pdf_page = page;
            }
            return view;
        }
        this.fail(404, "not_found", "Источник не найден");
    }

    getContextCard(userId: string, chatId: string): ContextCard {
        const bag = this.live(userId, chatId);
        if (bag.cards.length === 0) {
            this.fail(404, "not_found", "Карточка контекста не найдена");
        }
        const latest = [...bag.cards].sort(
            (left, right) => right.revision - left.revision,
        )[0];
        if (!latest) {
            this.fail(404, "not_found", "Карточка контекста не найдена");
        }
        return copy(latest);
    }

    putViewState(
        userId: string,
        chatId: string,
        body: ViewStateInput,
    ): ViewState {
        const bag = this.live(userId, chatId);
        const known = bag.messages.some(
            (item) => item.message_id === body.anchor_message_id,
        );
        if (!known) {
            this.fail(422, "unknown_anchor", "Сообщение позиции не найдено");
        }
        bag.anchor = body.anchor_message_id;
        return {
            chat_id: chatId,
            anchor_message_id: body.anchor_message_id,
        };
    }

    private scheduleAnswer(
        bag: ChatBag,
        messageId: string,
        question: string,
    ): void {
        const chatId = bag.chat.chat_id;
        const finish = (): void => {
            const live = this.chats.get(chatId);
            if (!live || live.chat.deleted_at) {
                return;
            }
            this.finishAnswer(live, messageId, question);
        };
        if (this.answerDelayMs === 0) {
            finish();
            return;
        }
        setTimeout(finish, this.answerDelayMs);
    }

    private finishAnswer(
        bag: ChatBag,
        messageId: string,
        question: string,
    ): void {
        const message = bag.messages.find(
            (item) => item.message_id === messageId,
        );
        if (!message || message.status !== "pending") {
            return;
        }
        const scope = message.query_scope;
        if (!scope) {
            return;
        }
        const failed = question.includes("сбой ответа");
        const payload = runtimePayload(
            messageId,
            question,
            scope,
            failed,
            this.catalog(message.query_scope?.user_id ?? ""),
            (prefix) => this.nextId(prefix),
        );
        const text = failed
            ? "Не удалось получить ответ"
            : "Положение найдено в выбранной области.";
        const next: Message = {
            ...message,
            status: payload.status === "failed" ? "failed" : "complete",
            text,
            answer_id: payload.answer_id,
        };
        bag.messages = bag.messages.map((item) =>
            item.message_id === messageId ? next : item,
        );
        bag.answers.set(messageId, payload);
    }

    private scope(userId: string, bag: ChatBag): QueryScope {
        const visible = this.catalog(userId).map((item) => item.document_id);
        const allowed = new Set(visible);
        const requested =
            bag.selection.mode === "documents"
                ? [...(bag.selection.document_ids ?? [])]
                : [];
        const admitted =
            bag.selection.mode === "documents"
                ? requested.filter((id) => allowed.has(id))
                : visible;
        if (admitted.length === 0) {
            this.fail(
                422,
                "no_admitted_documents",
                "Нет допущенных документов",
            );
        }
        return {
            mode: bag.selection.mode,
            requested_document_ids: requested,
            admitted_document_ids: admitted,
            corpus_snapshot_id: this.snapshot,
            user_id: userId,
        };
    }

    private requireSameSelection(bag: ChatBag, body: PostMessage): void {
        const currentIds = bag.selection.document_ids ?? [];
        const incomingIds = body.selection.document_ids ?? [];
        const same =
            bag.selection.mode === body.selection.mode &&
            bag.selection.revision === body.selection.revision &&
            currentIds.join("\n") === incomingIds.join("\n");
        if (!same) {
            this.fail(409, "stale_selection", "Выбор документов устарел");
        }
    }

    private listChats(userId: string): Chat[] {
        const chats = [...this.chats.values()]
            .map((bag) => bag.chat)
            .filter(
                (chat) =>
                    chat.owner_user_id === userId &&
                    chat.deleted_at === undefined,
            );
        chats.sort((left, right) => {
            if (left.updated_at === right.updated_at) {
                return left.chat_id < right.chat_id ? 1 : -1;
            }
            return left.updated_at < right.updated_at ? 1 : -1;
        });
        return chats;
    }

    private owned(userId: string, chatId: string): ChatBag {
        this.requireUser(userId);
        const bag = this.chats.get(chatId);
        if (!bag || bag.chat.owner_user_id !== userId) {
            this.fail(404, "not_found", "Чат не найден");
        }
        return bag;
    }

    private live(userId: string, chatId: string): ChatBag {
        const bag = this.owned(userId, chatId);
        this.ensureLive(bag);
        return bag;
    }

    private ensureLive(bag: ChatBag): void {
        if (bag.chat.deleted_at) {
            this.fail(404, "not_found", "Чат не найден");
        }
    }

    private ensureKnown(userId: string, ids: readonly string[]): void {
        const known = new Set(
            this.catalog(userId).map((item) => item.document_id),
        );
        if (ids.some((id) => !known.has(id))) {
            this.fail(422, "unknown_document", "Документ не допущен");
        }
    }

    private recall(
        bag: ChatBag,
        operationId: string,
        kind: Saved["kind"],
    ): Saved["value"] | undefined {
        const saved = bag.ops.get(operationId);
        if (!saved) {
            return undefined;
        }
        if (saved.kind !== kind) {
            this.fail(
                409,
                "operation_conflict",
                "Идентификатор операции уже использован",
            );
        }
        return saved.value;
    }

    private requireUser(userId: string): void {
        if (!USERS.has(userId)) {
            this.fail(401, "unauthenticated", "Пользователь не опознан");
        }
    }

    private fail(
        status: number,
        code: string,
        message: string,
        retryable = false,
    ): never {
        throw new ApiClientError(status, code, message, retryable);
    }

    private now(): string {
        this.tick += 1;
        const minute = Math.floor(this.tick / 60);
        const second = this.tick % 60;
        const mm = String(minute).padStart(2, "0");
        const ss = String(second).padStart(2, "0");
        return `2026-12-10T15:${mm}:${ss}Z`;
    }

    private nextId(prefix: string): string {
        this.seq += 1;
        return `${prefix}-${this.seq}`;
    }

    private seed(): void {
        const vessels = this.bag(
            "chat-vessels",
            "Требования к сосудам",
            "12:00:30Z",
        );
        vessels.selection = {
            chat_id: vessels.chat.chat_id,
            revision: 2,
            mode: "documents",
            document_ids: ["syn-d1", "syn-d2"],
            updated_at: "2026-12-10T12:00:30Z",
        };
        vessels.chat.selection_revision = 2;
        const q1 = seedQuestion(
            "msg-q1",
            vessels.chat.chat_id,
            "Какие требования к сосуду и что делать при аварии?",
            "2026-12-10T12:00:31Z",
        );
        const a1 = seedAnswerShell(
            "msg-a1",
            vessels.chat.chat_id,
            q1.message_id,
            "2026-12-10T12:00:32Z",
            "partial",
            vesselAnswerText(),
            scopeOf(["syn-d1", "syn-d2"], "documents"),
        );
        const q2 = seedQuestion(
            "msg-q2",
            vessels.chat.chat_id,
            "а если редакция V0?",
            "2026-12-10T12:00:33Z",
        );
        const a2 = seedAnswerShell(
            "msg-a2",
            vessels.chat.chat_id,
            q2.message_id,
            "2026-12-10T12:00:34Z",
            "complete",
            "В редакции V0 порог другой. Сравнение ниже.",
            scopeOf(["syn-d1", "syn-d2"], "documents"),
        );
        vessels.messages.push(q1, a1, q2, a2);
        vessels.answers.set("msg-a1", vesselPayload());
        vessels.answers.set("msg-a2", editionPayload());
        vessels.pages.set("cit-v1", 3);
        vessels.cards.push(seedCard(vessels.chat.chat_id));
        vessels.anchor = "msg-q1";
        const sideQuestion: Message = {
            message_id: "msg-sq1",
            chat_id: vessels.chat.chat_id,
            thread: "side",
            role: "user",
            kind: "side_question",
            text: "Какие требования к классу опасности?",
            status: "confirmed",
            client_operation_id: "op-side-seed",
            created_at: "2026-12-10T12:00:35Z",
            boundary_message_id: "msg-a2",
            message_refs: ["msg-a2"],
        };
        const sideAnswer: Message = {
            message_id: "msg-sa1",
            chat_id: vessels.chat.chat_id,
            thread: "side",
            role: "assistant",
            kind: "side_answer",
            text:
                "Этот вопрос требует нового поиска. " +
                "Перенесите его в основной чат.",
            status: "complete",
            client_operation_id: "op-side-seed",
            created_at: "2026-12-10T12:00:36Z",
            reply_to: "msg-sq1",
            boundary_message_id: "msg-a2",
        };
        const summary = seedSummary(vessels.chat.chat_id);
        vessels.messages.push(sideQuestion, sideAnswer, summary);
        const all = this.bag("chat-all", "Сравнение редакций", "12:00:20Z");
        all.selection.mode = "all_available";
        const empty = this.bag("chat-empty", "Пустой выбор", "12:00:10Z");
        empty.selection = {
            chat_id: empty.chat.chat_id,
            revision: 1,
            mode: "documents",
            updated_at: "2026-12-10T12:00:10Z",
        };
    }

    private bag(chatId: string, title: string, clock: string): ChatBag {
        const stamp = `2026-12-10T${clock}`;
        const chat: Chat = {
            chat_id: chatId,
            owner_user_id: "user-a",
            title,
            created_at: stamp,
            updated_at: stamp,
            selection_revision: 1,
        };
        const bag: ChatBag = {
            chat,
            selection: {
                chat_id: chatId,
                revision: 1,
                mode: "all_available",
                updated_at: stamp,
            },
            messages: [],
            answers: new Map(),
            cards: [],
            ops: new Map(),
            pages: new Map(),
        };
        this.chats.set(chatId, bag);
        return bag;
    }
}

export function bindClient(store: MemoryStore, userId: string): ChatClient {
    const call = <T>(fn: () => T): Promise<T> => Promise.resolve().then(fn);
    return {
        workspace: (chatId) => call(() => store.workspace(userId, chatId)),
        catalog: () => call(() => store.catalog(userId)),
        createChat: (body) =>
            call(() => store.createChat(userId, body.client_operation_id)),
        putSelection: (chatId, body) =>
            call(() => store.putSelection(userId, chatId, body)),
        postMessage: (chatId, body) =>
            call(() => store.postMessage(userId, chatId, body)),
        getMessage: (chatId, messageId) =>
            call(() => store.getMessage(userId, chatId, messageId)),
        postSide: (chatId, body) =>
            call(() => store.postSide(userId, chatId, body)),
        postSummary: (chatId, body) =>
            call(() => store.postSummary(userId, chatId, body)),
        deleteChat: (chatId, body) =>
            call(() => {
                store.deleteChat(userId, chatId, body);
            }),
        getCitation: (chatId, citationId) =>
            call(() => store.getCitation(userId, chatId, citationId)),
        getContextCard: (chatId) =>
            call(() => store.getContextCard(userId, chatId)),
        putViewState: (chatId, body) =>
            call(() => store.putViewState(userId, chatId, body)),
    };
}

const CATALOG: CatalogEntry[] = [
    {
        document_id: "syn-d1",
        designation: "СИНТ-D1",
        title: "Стандарт А",
        document_type: "GOST_R",
        languages: ["ru"],
        editions: [
            { version_id: "d1-v0", edition_label: "Редакция V0" },
            { version_id: "d1-v1", edition_label: "Редакция V1" },
        ],
        restricted: false,
        show_fragment: true,
    },
    {
        document_id: "syn-d2",
        designation: "СИНТ-D2",
        title: "Стандарт Б",
        document_type: "FNP",
        languages: ["ru"],
        editions: [
            { version_id: "d2-v1", edition_label: "Редакция 2018" },
        ],
        restricted: false,
        show_fragment: true,
    },
    {
        document_id: "syn-d4",
        designation: "СИНТ-D4",
        title: "Стандарт В",
        document_type: "OTHER",
        languages: ["ru"],
        editions: [{ version_id: "d4-v1" }],
        restricted: true,
        show_fragment: false,
    },
];

function vesselAnswerText(): string {
    return [
        "Кратко: для сосуда есть требование по массе.",
        "",
        "- держать массу в пределе",
        "- исключение в выбранных документах не найдено",
        "",
        "| Класс | Условие |",
        "| --- | --- |",
        "| III | до 30 т |",
        "",
        "Формула: $m \\le 30$.",
    ].join("\n");
}

function vesselPayload(): AnswerPayload {
    return {
        answer_id: "ans-a1",
        status: "partial",
        condensed_query: {
            condensed_question:
                "Требования к сосуду и действия при аварии " +
                "по СИНТ-D1 и СИНТ-D2",
            subqueries: [
                {
                    subquery_id: "sq-1",
                    order_index: 0,
                    aspect: "Требование к массе",
                    semantic_query: "допустимая масса сосуда",
                    lexical_terms: ["масса", "сосуд"],
                },
                {
                    subquery_id: "sq-2",
                    order_index: 1,
                    aspect: "Действия при аварии",
                    semantic_query: "исключение при аварии",
                    lexical_terms: ["авария"],
                },
            ],
        },
        version_scope: {
            scope_id: "vs-a1",
            groups: [
                {
                    group_id: "g-v1",
                    label: "Редакция V1",
                    basis: "explicit_edition",
                    members: [
                        { document_id: "syn-d1", version_id: "d1-v1" },
                    ],
                },
            ],
        },
        corpus_snapshot_id: SNAPSHOT,
        evidence: [
            evidence("ev-d1", "sq-1", "syn-d1", "d1-v1"),
            evidence("ev-d4", "sq-2", "syn-d4", "d4-v1"),
        ],
        citations: [
            citation(
                "cit-d1",
                "ev-d1",
                "СИНТ-D1",
                "п. 4.2",
                "MD, символы [12,48)",
                "Редакция V1",
            ),
            citation(
                "cit-d4",
                "ev-d4",
                "СИНТ-D4",
                "п. 1",
                "реквизиты без фрагмента",
            ),
        ],
        gaps: [
            {
                gap_id: "gap-1",
                reason: "no_evidence",
                description:
                    "По действиям при аварии в выбранных " +
                    "документах нет доказательства.",
                subquery_id: "sq-2",
            },
        ],
    };
}

function editionPayload(): AnswerPayload {
    return {
        answer_id: "ans-a2",
        status: "complete",
        condensed_query: {
            condensed_question: "Требования СИНТ-D1 в редакции V0",
            subqueries: [
                {
                    subquery_id: "sq-v0",
                    order_index: 0,
                    aspect: "Редакция V0",
                    semantic_query: "порог массы в редакции V0",
                },
            ],
            answered_in_history: "msg-a1",
        },
        version_scope: {
            scope_id: "vs-a2",
            groups: [
                {
                    group_id: "g-v1b",
                    label: "Редакция V1",
                    basis: "historical_comparison",
                    members: [
                        { document_id: "syn-d1", version_id: "d1-v1" },
                    ],
                },
                {
                    group_id: "g-v0",
                    label: "Редакция V0",
                    basis: "historical_comparison",
                    members: [
                        { document_id: "syn-d1", version_id: "d1-v0" },
                    ],
                },
            ],
        },
        corpus_snapshot_id: SNAPSHOT,
        evidence: [
            evidence("ev-v1", "sq-v0", "syn-d1", "d1-v1"),
            evidence("ev-v0", "sq-v0", "syn-d1", "d1-v0"),
        ],
        citations: [
            citation(
                "cit-v1",
                "ev-v1",
                "СИНТ-D1",
                "п. 4.2",
                "PDF, страница 3",
                "Редакция V1",
            ),
            citation(
                "cit-v0",
                "ev-v0",
                "СИНТ-D1",
                "п. 4.1",
                "MD, символы [10,40)",
                "Редакция V0",
            ),
        ],
    };
}

function seedCard(chatId: string): ContextCard {
    return {
        chat_id: chatId,
        revision: 1,
        boundary_message_id: "msg-a1",
        schema_version: "0.1.0",
        norms: [
            {
                designation: "СИНТ-D1",
                source_message_id: "msg-a1",
                document_id: "syn-d1",
                version_id: "d1-v1",
                printed_path: "п. 4.2",
            },
        ],
        parameters: [
            {
                name: "вещество",
                value: "аммиак",
                source_message_id: "msg-q1",
            },
            {
                name: "масса",
                value: "30",
                source_message_id: "msg-q1",
                unit: "т",
            },
        ],
        open_questions: [
            {
                description: "Нет доказательства по аварии",
                source_message_id: "msg-a1",
            },
        ],
        extractor_version: "context_card_extract_v1",
        created_at: "2026-12-10T12:00:37Z",
    };
}

function seedSummary(chatId: string): Message {
    return {
        message_id: "msg-sum",
        chat_id: chatId,
        thread: "side",
        role: "assistant",
        kind: "summary",
        text: [
            "Вопросы:",
            "- msg-q1: Какие требования к сосуду и что делать при аварии?",
            "- msg-q2: а если редакция V0?",
            "",
            "Подтверждённые выводы:",
            "- msg-a2: порог зависит от редакции",
            "",
            "Ограничения:",
            "- нет",
            "",
            "Открытые вопросы:",
            "- msg-a1: нет доказательства по аварии",
        ].join("\n"),
        status: "confirmed",
        client_operation_id: "op-sum-seed",
        created_at: "2026-12-10T12:00:38Z",
        boundary_message_id: "msg-a2",
        message_refs: ["msg-q1", "msg-a1", "msg-q2", "msg-a2"],
    };
}

function seedQuestion(
    messageId: string,
    chatId: string,
    text: string,
    createdAt: string,
): Message {
    return {
        message_id: messageId,
        chat_id: chatId,
        thread: "main",
        role: "user",
        kind: "question",
        text,
        status: "confirmed",
        client_operation_id: `op-${messageId}`,
        created_at: createdAt,
    };
}

function seedAnswerShell(
    messageId: string,
    chatId: string,
    replyTo: string,
    createdAt: string,
    status: Message["status"],
    text: string,
    scope: QueryScope,
): Message {
    return {
        message_id: messageId,
        chat_id: chatId,
        thread: "main",
        role: "assistant",
        kind: "answer",
        text,
        status,
        client_operation_id: `op-${replyTo}`,
        created_at: createdAt,
        reply_to: replyTo,
        query_scope: scope,
        answer_id: `ans-${messageId}`,
    };
}

function scopeOf(
    ids: string[],
    mode: QueryScope["mode"],
): QueryScope {
    return {
        mode,
        requested_document_ids: mode === "documents" ? ids : [],
        admitted_document_ids: ids,
        corpus_snapshot_id: SNAPSHOT,
        user_id: "user-a",
    };
}

function evidence(
    evidenceId: string,
    subqueryId: string,
    documentId: string,
    versionId: string,
): Evidence {
    return {
        evidence_id: evidenceId,
        subquery_id: subqueryId,
        document_id: documentId,
        version_id: versionId,
        snapshot_id: "snap-demo",
        language: "ru",
        element_id: `el-${evidenceId}`,
        source_locations: [`loc-${evidenceId}`],
        quote: "Нормативное положение о массе сосуда.",
        spans: [{ segment_index: 0, start: 0, end: 24 }],
        role: "primary_requirement",
    };
}

function citation(
    citationId: string,
    evidenceId: string,
    designation: string,
    printedPath: string,
    locator: string,
    edition?: string,
): Citation {
    const card: Citation = {
        citation_id: citationId,
        evidence_id: evidenceId,
        designation,
        printed_path: printedPath,
        locator_label: locator,
    };
    if (edition) {
        card.edition_label = edition;
    }
    return card;
}

function runtimePayload(
    messageId: string,
    question: string,
    scope: QueryScope,
    failed: boolean,
    catalog: CatalogEntry[],
    nextId: (prefix: string) => string,
): AnswerPayload {
    const documentId = scope.admitted_document_ids[0] ?? "syn-d1";
    const entry = catalog.find((item) => item.document_id === documentId);
    const edition = entry?.editions[0];
    const versionId = edition?.version_id ?? "v-unknown";
    const payload: AnswerPayload = {
        answer_id: nextId("ans"),
        status: failed ? "failed" : "complete",
        condensed_query: {
            condensed_question: question,
            subqueries: [
                {
                    subquery_id: "sq-run",
                    order_index: 0,
                    aspect: "Формулировка вопроса",
                    semantic_query: question,
                },
            ],
        },
        version_scope: {
            scope_id: nextId("vs"),
            groups: [
                {
                    group_id: nextId("vg"),
                    label: edition?.edition_label ?? "редакция не установлена",
                    basis: "unknown",
                    members: [
                        {
                            document_id: documentId,
                            version_id: versionId,
                        },
                    ],
                },
            ],
        },
        corpus_snapshot_id: scope.corpus_snapshot_id,
    };
    if (failed) {
        payload.gaps = [
            {
                gap_id: nextId("gap"),
                reason: "no_evidence",
                description: "Не удалось получить ответ",
            },
        ];
        return payload;
    }
    const evidenceId = nextId("ev");
    payload.evidence = [
        evidence(evidenceId, "sq-run", documentId, versionId),
    ];
    if (entry) {
        payload.citations = [
            citation(
                nextId("cit"),
                evidenceId,
                entry.designation,
                "п. 1",
                entry.show_fragment
                    ? "MD, символы [0,24)"
                    : "реквизиты без фрагмента",
                edition?.edition_label,
            ),
        ];
    }
    payload.answer_id = payload.answer_id;
    void messageId;
    return payload;
}

function isConfirmedMain(message: Message): boolean {
    if (message.thread !== "main") {
        return false;
    }
    if (message.kind === "question" && message.status === "confirmed") {
        return true;
    }
    return (
        message.kind === "answer" &&
        (message.status === "complete" ||
            message.status === "partial" ||
            message.status === "abstained")
    );
}

function needsSearch(text: string): boolean {
    if (/поясни|что значит|объясни/i.test(text)) {
        return false;
    }
    return /требован|класс|пункт|стать|найди|какие|согласно|редакц/i.test(
        text,
    );
}

function copy<T>(value: T): T {
    return structuredClone(value);
}
