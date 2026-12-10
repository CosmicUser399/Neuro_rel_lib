import { http, HttpResponse } from "msw";

import { ApiClientError } from "../api/client";
import type { MemoryStore } from "./memory";

export function buildHandlers(store: MemoryStore) {
    return [
        http.get("/api/workspace", ({ request }) =>
            run(() => {
                const url = new URL(request.url);
                const chatId = url.searchParams.get("chat_id") ?? undefined;
                return store.workspace(userId(request), chatId);
            }),
        ),
        http.get("/api/catalog", ({ request }) =>
            run(() => store.catalog(userId(request))),
        ),
        http.post("/api/chats", async ({ request }) => {
            const body = await request.json();
            return run(
                () =>
                    store.createChat(
                        userId(request),
                        field(body, "client_operation_id"),
                    ),
                201,
            );
        }),
        http.put(
            "/api/chats/:chatId/selection",
            async ({ request, params }) => {
                const body = await request.json();
                return run(() =>
                    store.putSelection(
                        userId(request),
                        param(params, "chatId"),
                        body as never,
                    ),
                );
            },
        ),
        http.post(
            "/api/chats/:chatId/messages",
            async ({ request, params }) => {
                const body = await request.json();
                return run(
                    () =>
                        store.postMessage(
                            userId(request),
                            param(params, "chatId"),
                            body as never,
                        ),
                    202,
                );
            },
        ),
        http.get(
            "/api/chats/:chatId/messages/:messageId",
            ({ request, params }) =>
                run(() =>
                    store.getMessage(
                        userId(request),
                        param(params, "chatId"),
                        param(params, "messageId"),
                    ),
                ),
        ),
        http.post(
            "/api/chats/:chatId/side-messages",
            async ({ request, params }) => {
                const body = await request.json();
                return run(
                    () =>
                        store.postSide(
                            userId(request),
                            param(params, "chatId"),
                            body as never,
                        ),
                    201,
                );
            },
        ),
        http.post(
            "/api/chats/:chatId/summaries",
            async ({ request, params }) => {
                const body = await request.json();
                return run(
                    () =>
                        store.postSummary(
                            userId(request),
                            param(params, "chatId"),
                            body as never,
                        ),
                    201,
                );
            },
        ),
        http.delete(
            "/api/chats/:chatId",
            async ({ request, params }) => {
                const body = await request.json();
                return run(() => {
                    store.deleteChat(
                        userId(request),
                        param(params, "chatId"),
                        body as never,
                    );
                    return null;
                }, 204);
            },
        ),
        http.get(
            "/api/chats/:chatId/citations/:citationId",
            ({ request, params }) =>
                run(() =>
                    store.getCitation(
                        userId(request),
                        param(params, "chatId"),
                        param(params, "citationId"),
                    ),
                ),
        ),
        http.get(
            "/api/chats/:chatId/context-card",
            ({ request, params }) =>
                run(() =>
                    store.getContextCard(
                        userId(request),
                        param(params, "chatId"),
                    ),
                ),
        ),
        http.put(
            "/api/chats/:chatId/view-state",
            async ({ request, params }) => {
                const body = await request.json();
                return run(() =>
                    store.putViewState(
                        userId(request),
                        param(params, "chatId"),
                        body as never,
                    ),
                );
            },
        ),
    ];
}

function userId(request: Request): string {
    return request.headers.get("X-User-Id") ?? "";
}

function param(
    params: Record<string, string | readonly string[] | undefined>,
    name: string,
): string {
    const value = params[name];
    if (typeof value === "string") {
        return value;
    }
    if (value === undefined) {
        return "";
    }
    return value[0] ?? "";
}

function field(body: unknown, name: string): string {
    if (!body || typeof body !== "object") {
        return "";
    }
    const value = (body as Record<string, unknown>)[name];
    return typeof value === "string" ? value : "";
}

function run(fn: () => unknown, status = 200): Response {
    try {
        const payload = fn();
        if (status === 204) {
            return new HttpResponse(null, { status: 204 });
        }
        return HttpResponse.json(payload as object, { status });
    } catch (error) {
        if (error instanceof ApiClientError) {
            return HttpResponse.json(
                {
                    code: error.code,
                    message: error.message,
                    retryable: error.retryable,
                },
                { status: error.status },
            );
        }
        return HttpResponse.json(
            {
                code: "http_error",
                message: "Не удалось сохранить",
                retryable: true,
            },
            { status: 500 },
        );
    }
}
