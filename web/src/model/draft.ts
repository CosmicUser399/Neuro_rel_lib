export interface DraftRecord {
    text: string;
    operationId: string | null;
}

export function draftKey(
    userId: string,
    chatId: string,
    thread: "main" | "side",
): string {
    return `nsi.draft.${userId}.${chatId}.${thread}`;
}

export function anchorKey(userId: string, chatId: string): string {
    return `nsi.anchor.${userId}.${chatId}`;
}

export function readDraft(key: string): DraftRecord {
    if (!key) {
        return { text: "", operationId: null };
    }
    const raw = sessionStorage.getItem(key);
    if (!raw) {
        return { text: "", operationId: null };
    }
    try {
        const parsed: unknown = JSON.parse(raw);
        if (!parsed || typeof parsed !== "object") {
            return { text: "", operationId: null };
        }
        const record = parsed as {
            text?: unknown;
            operationId?: unknown;
        };
        return {
            text: typeof record.text === "string" ? record.text : "",
            operationId:
                typeof record.operationId === "string"
                    ? record.operationId
                    : null,
        };
    } catch {
        return { text: "", operationId: null };
    }
}

export function writeDraft(key: string, record: DraftRecord): void {
    if (!key) {
        return;
    }
    if (!record.text && !record.operationId) {
        sessionStorage.removeItem(key);
        return;
    }
    sessionStorage.setItem(key, JSON.stringify(record));
}
