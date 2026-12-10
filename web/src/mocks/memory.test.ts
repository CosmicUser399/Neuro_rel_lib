import { describe, expect, it } from "vitest";

import { ApiClientError } from "../api/client";
import { MemoryStore } from "./memory";

describe("мок сервиса чатов", () => {
    it("повтор операции не создаёт второй вопрос", () => {
        const store = new MemoryStore({ answerDelayMs: 0 });
        const body = {
            client_operation_id: "op-1",
            text: "Какой порог?",
            selection: {
                mode: "all_available" as const,
                revision: 1,
                document_ids: [] as string[],
            },
        };
        const first = store.postMessage("user-a", "chat-all", body);
        const second = store.postMessage("user-a", "chat-all", body);
        expect(second.question.message_id).toBe(first.question.message_id);
        const view = store.workspace("user-a", "chat-all");
        const questions = (view.messages ?? []).filter(
            (item) => item.kind === "question",
        );
        expect(questions).toHaveLength(1);
    });

    it("сбой сохранения повторяется тем же id", () => {
        const store = new MemoryStore({ answerDelayMs: 0 });
        expect(() =>
            store.postMessage("user-a", "chat-empty", {
                client_operation_id: "op-empty",
                text: "вопрос",
                selection: {
                    mode: "documents",
                    revision: 1,
                    document_ids: [],
                },
            }),
        ).toThrow(ApiClientError);
        const body = {
            client_operation_id: "op-fail",
            text: "сбой сохранения",
            selection: {
                mode: "all_available" as const,
                revision: 1,
                document_ids: [] as string[],
            },
        };
        expect(() => store.postMessage("user-a", "chat-all", body)).toThrow(
            ApiClientError,
        );
        const saved = store.postMessage("user-a", "chat-all", body);
        expect(saved.question.text).toBe("сбой сохранения");
    });

    it("чужой чат для пользователя B не открывается", () => {
        const store = new MemoryStore();
        const view = store.workspace("user-b", "chat-vessels");
        expect(view.notice).toBe("Чат не найден");
        expect(view.active_chat).toBeUndefined();
    });
});
