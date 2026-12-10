import { describe, expect, it } from "vitest";

import {
    allCheckState,
    documentChecked,
    selectedCount,
    sendBlocked,
    toggleAll,
    toggleOne,
} from "./selection";

const IDS = ["syn-d1", "syn-d2", "syn-d4"];

describe("выбор документов", () => {
    it("помечает все документы смешанным состоянием", () => {
        const partial = {
            mode: "documents" as const,
            documentIds: ["syn-d1", "syn-d2"],
        };
        expect(allCheckState(partial, IDS)).toBe("mixed");
        expect(documentChecked(partial, "syn-d1")).toBe(true);
        expect(documentChecked(partial, "syn-d4")).toBe(false);
    });

    it("снимает все документы и блокирует отправку", () => {
        const all = { mode: "all_available" as const, documentIds: [] };
        const empty = toggleAll(all, IDS);
        expect(empty).toEqual({ mode: "documents", documentIds: [] });
        expect(sendBlocked(empty, IDS, false)).toBe(true);
        expect(selectedCount(all, IDS)).toBe(3);
    });

    it("перевод из всех документов в явный набор", () => {
        const all = { mode: "all_available" as const, documentIds: [] };
        const next = toggleOne(all, IDS, "syn-d2");
        expect(next.mode).toBe("documents");
        expect(next.documentIds).toEqual(["syn-d1", "syn-d4"]);
    });
});
