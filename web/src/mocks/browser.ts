import { setupWorker } from "msw/browser";

import { mockFlags } from "./flags";
import { buildHandlers } from "./handlers";
import { MemoryStore } from "./memory";

let started = false;

export async function startMocks(): Promise<void> {
    if (started) {
        return;
    }
    started = true;
    const store = new MemoryStore({
        emptyCatalog: mockFlags.emptyCatalog,
        failCatalogTimes: mockFlags.failCatalogTimes,
        answerDelayMs: 700,
    });
    const worker = setupWorker(...buildHandlers(store));
    await worker.start({ onUnhandledRequest: "bypass" });
}
