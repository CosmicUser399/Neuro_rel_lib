import type {
    AcceptedQuery,
    ContextCard,
    CreateChat,
    DeleteChat,
    ErrorEnvelope,
    MessageView,
    PostMessage,
    Selection,
    SelectionInput,
    SideAccepted,
    SideRequest,
    SourceView,
    SummaryAccepted,
    SummaryRequest,
    ViewState,
    ViewStateInput,
    Workspace,
    Chat,
    CatalogEntry,
} from "@contracts";

export class ApiClientError extends Error {
    readonly status: number;

    readonly code: string;

    readonly retryable: boolean;

    constructor(
        status: number,
        code: string,
        message: string,
        retryable: boolean,
    ) {
        super(message);
        this.name = "ApiClientError";
        this.status = status;
        this.code = code;
        this.retryable = retryable;
    }
}

export interface ChatClient {
    workspace(chatId?: string): Promise<Workspace>;
    catalog(): Promise<CatalogEntry[]>;
    createChat(body: CreateChat): Promise<Chat>;
    putSelection(
        chatId: string,
        body: SelectionInput,
    ): Promise<Selection>;
    postMessage(
        chatId: string,
        body: PostMessage,
    ): Promise<AcceptedQuery>;
    getMessage(
        chatId: string,
        messageId: string,
    ): Promise<MessageView>;
    postSide(
        chatId: string,
        body: SideRequest,
    ): Promise<SideAccepted>;
    postSummary(
        chatId: string,
        body: SummaryRequest,
    ): Promise<SummaryAccepted>;
    deleteChat(chatId: string, body: DeleteChat): Promise<void>;
    getCitation(
        chatId: string,
        citationId: string,
    ): Promise<SourceView>;
    getContextCard(chatId: string): Promise<ContextCard>;
    putViewState(
        chatId: string,
        body: ViewStateInput,
    ): Promise<ViewState>;
}

export function createHttpClient(userId: string): ChatClient {
    return {
        workspace: (chatId) => {
            const query = chatId
                ? `?chat_id=${encodeURIComponent(chatId)}`
                : "";
            return request<Workspace>(
                userId,
                `/api/workspace${query}`,
                { method: "GET" },
            );
        },
        catalog: () =>
            request<CatalogEntry[]>(userId, "/api/catalog", {
                method: "GET",
            }),
        createChat: (body) =>
            request<Chat>(userId, "/api/chats", {
                method: "POST",
                body: JSON.stringify(body),
            }),
        putSelection: (chatId, body) =>
            request<Selection>(
                userId,
                `/api/chats/${encodeURIComponent(chatId)}/selection`,
                {
                    method: "PUT",
                    body: JSON.stringify(body),
                },
            ),
        postMessage: (chatId, body) =>
            request<AcceptedQuery>(
                userId,
                `/api/chats/${encodeURIComponent(chatId)}/messages`,
                {
                    method: "POST",
                    body: JSON.stringify(body),
                },
            ),
        getMessage: (chatId, messageId) =>
            request<MessageView>(
                userId,
                pathOf(chatId, "messages", messageId),
                { method: "GET" },
            ),
        postSide: (chatId, body) =>
            request<SideAccepted>(
                userId,
                `/api/chats/${encodeURIComponent(chatId)}/side-messages`,
                {
                    method: "POST",
                    body: JSON.stringify(body),
                },
            ),
        postSummary: (chatId, body) =>
            request<SummaryAccepted>(
                userId,
                `/api/chats/${encodeURIComponent(chatId)}/summaries`,
                {
                    method: "POST",
                    body: JSON.stringify(body),
                },
            ),
        deleteChat: async (chatId, body) => {
            await request<void>(
                userId,
                `/api/chats/${encodeURIComponent(chatId)}`,
                {
                    method: "DELETE",
                    body: JSON.stringify(body),
                },
                true,
            );
        },
        getCitation: (chatId, citationId) =>
            request<SourceView>(
                userId,
                pathOf(chatId, "citations", citationId),
                { method: "GET" },
            ),
        getContextCard: (chatId) =>
            request<ContextCard>(
                userId,
                `/api/chats/${encodeURIComponent(chatId)}/context-card`,
                { method: "GET" },
            ),
        putViewState: (chatId, body) =>
            request<ViewState>(
                userId,
                `/api/chats/${encodeURIComponent(chatId)}/view-state`,
                {
                    method: "PUT",
                    body: JSON.stringify(body),
                },
            ),
    };
}

export function isApiError(error: unknown): error is ApiClientError {
    return error instanceof ApiClientError;
}

export function errorText(error: unknown): string {
    if (error instanceof ApiClientError) {
        return error.message;
    }
    return "Не удалось сохранить";
}

function pathOf(
    chatId: string,
    kind: string,
    id: string,
): string {
    return (
        `/api/chats/${encodeURIComponent(chatId)}` +
        `/${kind}/${encodeURIComponent(id)}`
    );
}

async function request<T>(
    userId: string,
    path: string,
    init: RequestInit,
    empty = false,
): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json");
    headers.set("X-User-Id", userId);
    if (init.body) {
        headers.set("Content-Type", "application/json");
    }
    const response = await fetch(path, { ...init, headers });
    if (!response.ok) {
        throw await toError(response);
    }
    if (empty || response.status === 204) {
        return undefined as T;
    }
    return (await response.json()) as T;
}

async function toError(response: Response): Promise<ApiClientError> {
    try {
        const body = (await response.json()) as Partial<ErrorEnvelope>;
        if (
            typeof body.message === "string" &&
            typeof body.code === "string"
        ) {
            return new ApiClientError(
                response.status,
                body.code,
                body.message,
                Boolean(body.retryable),
            );
        }
    } catch {
        /* тело не конверт */
    }
    return new ApiClientError(
        response.status,
        "http_error",
        "Не удалось сохранить",
        response.status >= 500,
    );
}
