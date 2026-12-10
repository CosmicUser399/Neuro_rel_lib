import {
    useEffect,
    useRef,
    useState,
    type ReactNode,
    type RefObject,
} from "react";

import { focusFirst, trapFocus } from "../a11y/focus";
import { useSession } from "../state/session";
import type { SourceView } from "@contracts";

export function Modal({
    title,
    titleId,
    onClose,
    returnTo,
    children,
}: {
    title: string;
    titleId: string;
    onClose: () => void;
    returnTo: HTMLElement | null;
    children: ReactNode;
}) {
    const panel = useRef<HTMLDivElement>(null);
    const closeRef = useRef(onClose);
    closeRef.current = onClose;
    useEffect(() => {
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
            returnTo?.focus();
        };
    }, [returnTo]);
    return (
        <div className="modal-back">
            <div
                ref={panel}
                className="modal"
                role="dialog"
                aria-modal="true"
                aria-labelledby={titleId}
                tabIndex={-1}
            >
                <h2 id={titleId}>{title}</h2>
                {children}
            </div>
        </div>
    );
}

export function DeleteDialog({
    title,
    failed,
    busy,
    onCancel,
    onConfirm,
    returnTo,
}: {
    title: string;
    failed: boolean;
    busy: boolean;
    onCancel: () => void;
    onConfirm: () => void;
    returnTo: HTMLElement | null;
}) {
    return (
        <Modal
            title={`Удалить чат «${title}»?`}
            titleId="delete-title"
            onClose={onCancel}
            returnTo={returnTo}
        >
            <p>
                Будет удалена и связанная история бокового чата.
            </p>
            {failed ? (
                <p className="danger">Не удалось сохранить</p>
            ) : null}
            <div className="row">
                <button type="button" onClick={onCancel}>
                    Отмена
                </button>
                <button
                    type="button"
                    className="primary"
                    onClick={onConfirm}
                    disabled={busy}
                >
                    {failed ? "Повторить" : "Удалить чат"}
                </button>
            </div>
        </Modal>
    );
}

export function OutlineDialog({
    onClose,
    onJump,
    returnTo,
}: {
    onClose: () => void;
    onJump: (messageId: string) => void;
    returnTo: HTMLElement | null;
}) {
    const session = useSession();
    const messages = (session.workspace?.messages ?? []).filter(
        (item) => item.kind === "question",
    );
    return (
        <Modal
            title="Список вопросов"
            titleId="outline-title"
            onClose={onClose}
            returnTo={returnTo}
        >
            {messages.length === 0 ? (
                <p>В чате ещё нет вопросов.</p>
            ) : (
                <ol className="outline">
                    {messages.map((item, index) => (
                        <li key={item.message_id}>
                            <button
                                type="button"
                                onClick={() => {
                                    onJump(item.message_id);
                                    onClose();
                                }}
                            >
                                {index + 1}. {item.text}
                            </button>
                        </li>
                    ))}
                </ol>
            )}
            <button type="button" onClick={onClose}>
                Закрыть
            </button>
        </Modal>
    );
}

export function SourceDialog({
    citationId,
    onClose,
    returnTo,
}: {
    citationId: string;
    onClose: () => void;
    returnTo: HTMLElement | null;
}) {
    const { openCitation } = useSession();
    const [view, setView] = useState<SourceView | null>(null);
    const [error, setError] = useState(false);
    useEffect(() => {
        let cancelled = false;
        setError(false);
        setView(null);
        void openCitation(citationId)
            .then((next) => {
                if (!cancelled) {
                    setView(next);
                }
            })
            .catch(() => {
                if (!cancelled) {
                    setError(true);
                }
            });
        return () => {
            cancelled = true;
        };
    }, [citationId, openCitation]);
    const page = useRef<HTMLElement>(null);
    return (
        <Modal
            title="Источник"
            titleId="source-title"
            onClose={onClose}
            returnTo={returnTo}
        >
            {error ? (
                <p className="danger">Не удалось открыть источник</p>
            ) : null}
            {!view && !error ? <p>Загрузка источника</p> : null}
            {view ? <SourceBody view={view} pageRef={page} /> : null}
            <button type="button" onClick={onClose}>
                Закрыть
            </button>
        </Modal>
    );
}

function SourceBody({
    view,
    pageRef,
}: {
    view: SourceView;
    pageRef: RefObject<HTMLElement | null>;
}) {
    const card = view.citation;
    const edition = card.edition_label ?? "не установлена";
    return (
        <div>
            <p className="mono">{card.designation}</p>
            <p>Редакция: {edition}</p>
            <p>Пункт: {card.printed_path}</p>
            <p>Локатор: {card.locator_label}</p>
            <p className="mono">Снимок {view.snapshot_id}</p>
            {view.show_fragment ? (
                <Fragment view={view} pageRef={pageRef} />
            ) : (
                <p>
                    Фрагмент недоступен. Показаны реквизиты в
                    пределах разрешений.
                </p>
            )}
        </div>
    );
}

function Fragment({
    view,
    pageRef,
}: {
    view: SourceView;
    pageRef: RefObject<HTMLElement | null>;
}) {
    return (
        <div>
            {view.pdf_page ? (
                <a
                    href={`#source-pdf-${view.pdf_page}`}
                    onClick={(event) => {
                        event.preventDefault();
                        pageRef.current?.focus();
                    }}
                >
                    Страница PDF {view.pdf_page}
                </a>
            ) : null}
            <section
                id={
                    view.pdf_page
                        ? `source-pdf-${view.pdf_page}`
                        : undefined
                }
                ref={pageRef}
                tabIndex={-1}
            >
                {view.pdf_page ? (
                    <h3>PDF, страница {view.pdf_page}</h3>
                ) : (
                    <h3>Фрагмент</h3>
                )}
                {view.quote ? <blockquote>{view.quote}</blockquote> : null}
                {view.parent_context ? (
                    <p>Контекст: {view.parent_context}</p>
                ) : null}
            </section>
        </div>
    );
}
