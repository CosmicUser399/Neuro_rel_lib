import { describe, expect, it } from "vitest";

import { contrastRatio } from "./contrast";

describe("контраст палитры", () => {
    it("обычный текст и подписи проходят AA", () => {
        expect(contrastRatio("#E8EDF4", "#10141B")).toBeGreaterThanOrEqual(
            4.5,
        );
        expect(contrastRatio("#E8EDF4", "#181E27")).toBeGreaterThanOrEqual(
            4.5,
        );
        expect(contrastRatio("#ABB7C7", "#181E27")).toBeGreaterThanOrEqual(
            4.5,
        );
        expect(contrastRatio("#10141B", "#8CB9F4")).toBeGreaterThanOrEqual(
            4.5,
        );
        expect(contrastRatio("#F0B4B4", "#181E27")).toBeGreaterThanOrEqual(
            4.5,
        );
    });
});
