import { describe, expect, it } from "vitest";

import {
    awayFromBottom,
    hasDerivedMarkup,
    linkMessageRefs,
    mainOrdinals,
    wordingDiffers,
} from "./text";
import type { Message } from "@contracts";

describe("текст ответа", () => {
    it("нумерует только основной чат", () => {
        const ordinals = mainOrdinals([
            message("q", "main", "question", "2026-12-10T12:00:01Z"),
            message("a", "main", "answer", "2026-12-10T12:00:02Z"),
            message("s", "side", "side_question", "2026-12-10T12:00:03Z"),
        ]);
        expect(ordinals.get("q")).toBe(1);
        expect(ordinals.get("a")).toBe(2);
        expect(ordinals.has("s")).toBe(false);
    });

    it("связывает идентификаторы и отличает формулировку", () => {
        const ordinals = new Map([["msg-a1", 2]]);
        expect(linkMessageRefs("см. msg-a1", ordinals)).toContain(
            "[К сообщению 2](#m-msg-a1)",
        );
        expect(wordingDiffers("а если V0?", "Требования V0")).toBe(true);
        expect(wordingDiffers("  один  ", "один")).toBe(false);
    });

    it("замечает таблицу и формулу", () => {
        expect(hasDerivedMarkup("Формула $m$")).toBe(true);
        expect(hasDerivedMarkup("| A |\n| --- |\n| 1 |")).toBe(true);
        expect(hasDerivedMarkup("просто текст")).toBe(false);
        expect(awayFromBottom(0, 100, 200)).toBe(true);
        expect(awayFromBottom(150, 100, 200)).toBe(false);
    });
});

function message(
    id: string,
    thread: Message["thread"],
    kind: Message["kind"],
    createdAt: string,
): Message {
    const user =
        kind === "question" || kind === "side_question";
    return {
        message_id: id,
        chat_id: "c",
        thread,
        role: user ? "user" : "assistant",
        kind,
        text: id,
        status: "confirmed",
        client_operation_id: id,
        created_at: createdAt,
    };
}
