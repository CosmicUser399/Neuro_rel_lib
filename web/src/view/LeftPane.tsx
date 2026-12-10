import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { focusFirst, trapFocus } from "../a11y/focus";

import {
    allCheckState,
    documentChecked,
    draftFromSelection,
    toggleAll,
    toggleOne,
} from "../model/selection";
import { useSession } from "../state/session";
import type { CatalogEntry, Chat } from "@contracts";

export function LeftPane({
    hidden,
    overlay,
    onClose,
    onDelete,
}: {
    hidden: boolean;
    overlay: boolean;
    onClose: () => void;
    onDelete: (chat: Chat, returnTo: HTMLElement) => void;
}) {
    const session = useSession();
    const navigate = useNavigate();
    const panel = useRef<HTMLElement>(null);
    const closeRef = useRef(onClose);
    closeRef.current = onClose;
    useEffect(() => {
        if (!overlay || hidden) {
            return;
        }
        const node = panel.current;
        if (!node) {
            return;
        }
        const release = trapFocus(node);
        focusFirst(node);
        const onKey = (event: KeyboardEvent): void => {
            if (event.key === "Escape") {
                event.preventDefault();
                closeRef.current();
            }
        };
        node.addEventListener("keydown", onKey);
        return () => {
            release();
            node.removeEventListener("keydown", onKey);
        };
    }, [overlay, hidden]);

    const catalog = session.workspace?.catalog ?? [];
    const selection = session.synced
        ? session.workspace?.selection
        : undefined;
    const draft = selection
        ? draftFromSelection(selection.mode, selection.document_ids)
        : null;
    const ids = catalog.map((item) => item.document_id);
    const allState = draft ? allCheckState(draft, ids) : "unchecked";
    const emptyChoice =
        draft?.mode === "documents" &&
        (draft.documentIds.length === 0);
    const creating = session.activity === "Создаётся";

    return (
        <section
            id="left-pane"
            ref={panel}
            className={overlay ? "pane pane-left overlay" : "pane pane-left"}
            aria-label="Документы и история"
            hidden={hidden}
        >
            {overlay ? (
                <button type="button" onClick={onClose}>
                    Закрыть список
                </button>
            ) : null}
            <button
                type="button"
                className="primary"
                onClick={session.createChat}
                disabled={session.blocking}
            >
                {creating ? "Создаётся" : "Создать новый чат"}
            </button>
            {session.phase === "loading" && !session.workspace ? (
                <p aria-busy="true">Загрузка рабочего экрана</p>
            ) : null}
            {session.phase === "error" ? (
                <div>
                    <p className="danger">
                        {session.errorMessage ??
                            "Не удалось загрузить каталог"}
                    </p>
                    <p>
                        Каталог недоступен, отправка заблокирована.
                    </p>
                    <button type="button" onClick={session.reload}>
                        Повторить
                    </button>
                </div>
            ) : (
                <form
                    className="stack"
                    onSubmit={(event) => event.preventDefault()}
                >
                    <h2>Документы для поиска</h2>
                    {catalog.length === 0 && session.phase === "ready" ? (
                        <p>Нет доступных документов</p>
                    ) : null}
                    {catalog.length > 0 ? (
                        <Check
                            label="Все документы"
                            state={allState}
                            disabled={
                                !draft ||
                                session.blocking ||
                                !session.synced
                            }
                            onChange={() => {
                                if (draft) {
                                    session.changeSelection(
                                        toggleAll(draft, ids),
                                    );
                                }
                            }}
                        />
                    ) : null}
                    <ul className="catalog">
                        {catalog.map((entry) => (
                            <li key={entry.document_id}>
                                <Check
                                    label={entryLabel(entry)}
                                    state={
                                        draft &&
                                        documentChecked(
                                            draft,
                                            entry.document_id,
                                        )
                                            ? "checked"
                                            : "unchecked"
                                    }
                                    disabled={
                                        !draft ||
                                        session.blocking ||
                                        !session.synced
                                    }
                                    onChange={() => {
                                        if (draft) {
                                            session.changeSelection(
                                                toggleOne(
                                                    draft,
                                                    ids,
                                                    entry.document_id,
                                                ),
                                            );
                                        }
                                    }}
                                />
                                <p className="muted">
                                    {editionLine(entry)}
                                    {entry.restricted
                                        ? " · доступ ограничен"
                                        : ""}
                                </p>
                            </li>
                        ))}
                    </ul>
                    {!session.synced && session.phase === "ready" ? (
                        <p className="muted">
                            Откройте чат, чтобы выбрать документы.
                        </p>
                    ) : null}
                    {emptyChoice ? (
                        <p>
                            Документы не выбраны. Выберите хотя бы
                            один документ или включите «Все документы».
                        </p>
                    ) : null}
                </form>
            )}
            <h2>История чатов</h2>
            {(session.workspace?.chats.length ?? 0) === 0 ? (
                <p>Чатов пока нет</p>
            ) : (
                <ul className="history">
                    {session.workspace?.chats.map((chat) => {
                        const active = chat.chat_id === session.chatId;
                        return (
                            <li key={chat.chat_id} className="history-row">
                                <button
                                    type="button"
                                    className={
                                        active
                                            ? "chat-row active"
                                            : "chat-row"
                                    }
                                    aria-current={
                                        active ? "true" : undefined
                                    }
                                    onClick={() =>
                                        navigate(`/chats/${chat.chat_id}`)
                                    }
                                >
                                    <span>{chat.title}</span>
                                    {active ? (
                                        <span className="tag">открыт</span>
                                    ) : null}
                                </button>
                                <RowMenu
                                    label={`Действия чата ${chat.title}`}
                                    onDelete={(opener) =>
                                        onDelete(chat, opener)
                                    }
                                />
                            </li>
                        );
                    })}
                </ul>
            )}
        </section>
    );
}

function Check({
    label,
    state,
    disabled,
    onChange,
}: {
    label: string;
    state: "checked" | "mixed" | "unchecked";
    disabled: boolean;
    onChange: () => void;
}) {
    return (
        <label className="check">
            <input
                ref={(node) => {
                    if (node) {
                        node.indeterminate = state === "mixed";
                    }
                }}
                type="checkbox"
                checked={state === "checked"}
                aria-checked={
                    state === "mixed" ? "mixed" : state === "checked"
                }
                disabled={disabled}
                onChange={onChange}
            />
            <span>{label}</span>
        </label>
    );
}

function RowMenu({
    label,
    onDelete,
}: {
    label: string;
    onDelete: (opener: HTMLElement) => void;
}) {
    const [open, setOpen] = useState(false);
    const buttonRef = useRef<HTMLButtonElement>(null);
    useEffect(() => {
        if (!open) {
            return;
        }
        const onKey = (event: KeyboardEvent): void => {
            if (event.key === "Escape") {
                setOpen(false);
                buttonRef.current?.focus();
            }
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [open]);
    return (
        <div className="menu">
            <button
                ref={buttonRef}
                type="button"
                aria-haspopup="menu"
                aria-expanded={open}
                aria-label={label}
                onClick={() => setOpen((value) => !value)}
            >
                Действия
            </button>
            {open ? (
                <div role="menu">
                    <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                            setOpen(false);
                            if (buttonRef.current) {
                                onDelete(buttonRef.current);
                            }
                        }}
                    >
                        Удалить чат
                    </button>
                </div>
            ) : null}
        </div>
    );
}

function entryLabel(entry: CatalogEntry): string {
    return `${entry.designation}. ${entry.title}`;
}

function editionLine(entry: CatalogEntry): string {
    if (entry.editions.length === 0) {
        return "редакция не установлена";
    }
    return entry.editions
        .map((item) => item.edition_label ?? "редакция не установлена")
        .join(", ");
}
