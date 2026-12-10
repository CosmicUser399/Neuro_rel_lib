export type SelectionMode = "documents" | "all_available";

export type CheckState = "checked" | "mixed" | "unchecked";

export interface SelectionDraft {
    mode: SelectionMode;
    documentIds: string[];
}

export function allCheckState(
    current: SelectionDraft,
    catalogIds: readonly string[],
): CheckState {
    if (catalogIds.length === 0) {
        return "unchecked";
    }
    if (current.mode === "all_available") {
        return "checked";
    }
    const selected = new Set(current.documentIds);
    const count = catalogIds.filter((id) => selected.has(id)).length;
    if (count === 0) {
        return "unchecked";
    }
    if (count === catalogIds.length) {
        return "checked";
    }
    return "mixed";
}

export function documentChecked(
    current: SelectionDraft,
    documentId: string,
): boolean {
    if (current.mode === "all_available") {
        return true;
    }
    return current.documentIds.includes(documentId);
}

export function toggleAll(
    current: SelectionDraft,
    catalogIds: readonly string[],
): SelectionDraft {
    if (allCheckState(current, catalogIds) === "checked") {
        return { mode: "documents", documentIds: [] };
    }
    return { mode: "all_available", documentIds: [] };
}

export function toggleOne(
    current: SelectionDraft,
    catalogIds: readonly string[],
    documentId: string,
): SelectionDraft {
    if (current.mode === "all_available") {
        return {
            mode: "documents",
            documentIds: catalogIds.filter((id) => id !== documentId),
        };
    }
    const has = current.documentIds.includes(documentId);
    const documentIds = has
        ? current.documentIds.filter((id) => id !== documentId)
        : [...current.documentIds, documentId];
    return { mode: "documents", documentIds };
}

export function selectedCount(
    current: SelectionDraft,
    catalogIds: readonly string[],
): number {
    if (current.mode === "all_available") {
        return catalogIds.length;
    }
    const known = new Set(catalogIds);
    return current.documentIds.filter((id) => known.has(id)).length;
}

export function sendBlocked(
    current: SelectionDraft | null,
    catalogIds: readonly string[],
    catalogFailed: boolean,
): boolean {
    if (catalogFailed || current === null) {
        return true;
    }
    return selectedCount(current, catalogIds) === 0;
}

export function draftFromSelection(
    mode: SelectionMode,
    documentIds: readonly string[] | undefined,
): SelectionDraft {
    if (mode === "all_available") {
        return { mode, documentIds: [] };
    }
    return { mode, documentIds: [...(documentIds ?? [])] };
}
