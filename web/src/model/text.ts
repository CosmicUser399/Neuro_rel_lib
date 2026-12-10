import type { Chat, Message } from "@contracts";

export function byTime(messages: readonly Message[]): Message[] {
    return [...messages].sort((left, right) => {
        if (left.created_at === right.created_at) {
            return left.message_id < right.message_id ? -1 : 1;
        }
        return left.created_at < right.created_at ? -1 : 1;
    });
}

export function mainOrdinals(
    messages: readonly Message[],
): Map<string, number> {
    const ordinals = new Map<string, number>();
    let number = 0;
    for (const message of byTime(messages)) {
        if (message.thread !== "main") {
            continue;
        }
        number += 1;
        ordinals.set(message.message_id, number);
    }
    return ordinals;
}

export function wordingDiffers(
    original: string,
    condensed: string,
): boolean {
    return normalize(original) !== normalize(condensed);
}

export function hasDerivedMarkup(text: string): boolean {
    if (text.includes("$$") || /\$[^$\n]+\$/.test(text)) {
        return true;
    }
    const lines = text.split("\n");
    for (let index = 0; index < lines.length - 1; index += 1) {
        if (
            lines[index].includes("|") &&
            isSeparator(lines[index + 1] ?? "")
        ) {
            return true;
        }
    }
    return false;
}

export function linkMessageRefs(
    text: string,
    ordinals: ReadonlyMap<string, number>,
): string {
    const ids = [...ordinals.keys()].sort(
        (left, right) => right.length - left.length,
    );
    let linked = text;
    for (const id of ids) {
        const number = ordinals.get(id);
        if (number === undefined || !linked.includes(id)) {
            continue;
        }
        const label = `К сообщению ${number}`;
        linked = linked.split(id).join(`[${label}](#m-${id})`);
    }
    return linked;
}

export function awayFromBottom(
    scrollTop: number,
    clientHeight: number,
    scrollHeight: number,
    slack = 48,
): boolean {
    return scrollHeight - (scrollTop + clientHeight) > slack;
}

export function suggestsMainSearch(text: string): boolean {
    return text.includes("Перенесите его в основной чат");
}

export function isConfirmedMain(message: Message): boolean {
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

export function lastBoundary(messages: readonly Message[]): string | null {
    let found: string | null = null;
    for (const message of byTime(messages)) {
        if (isConfirmedMain(message)) {
            found = message.message_id;
        }
    }
    return found;
}

export function sortChats(chats: readonly Chat[]): Chat[] {
    return [...chats].sort((left, right) => {
        if (left.updated_at === right.updated_at) {
            return left.chat_id < right.chat_id ? 1 : -1;
        }
        return left.updated_at < right.updated_at ? 1 : -1;
    });
}

function normalize(value: string): string {
    return value.trim().replace(/\s+/g, " ");
}

function isSeparator(line: string): boolean {
    const trimmed = line.trim();
    if (!trimmed.includes("-")) {
        return false;
    }
    return /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$/.test(
        trimmed,
    );
}
