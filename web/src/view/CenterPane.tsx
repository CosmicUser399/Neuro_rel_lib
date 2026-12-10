import { useEffect, useRef, useState } from "react";

import { isApiError } from "../api/client";
import {
    draftFromSelection,
    selectedCount,
    sendBlocked,
} from "../model/selection";
import {
    awayFromBottom,
    byTime,
    mainOrdinals,
    wordingDiffers,
} from "../model/text";
import { useSession } from "../state/session";
import { MarkdownText } from "./MarkdownText";
import type {
    AnswerPayload,
    CatalogEntry,
    Citation,
    ContextCard,
    Message,
    VersionGroup,
} from "@contracts";

const STATUS: Record<string, string> = {
    complete: "Полный",
    partial: "Неполный",
    abstained: "Отказ",
    failed: "Сбой",
    pending: "Готовится",
    cancelled: "Отменён",
};

export function CenterPane({
    hidden,
    onDelete,
    onOutline,
    onSource,
    onJumpReady,
}: {
    hidden: boolean;
    onDelete: (returnTo: HTMLElement) => void;
    onOutline: (returnTo: HTMLElement) => void;
    onSource: (citationId: string, returnTo: HTMLElement) => void;
    onJumpReady: (jump: (messageId: string) => void) => void;
}) {
    const session = useSession();
    const logRef = useRef<HTMLDivElement>(null);
    const inputRef = useRef<HTMLTextAreaElement>(null);
    const ignoreScroll = useRef(false);
    const parkedScroll = useRef(0);
    const restored = useRef<string | null>(null);
    const [atBottom, setAtBottom] = useState(true);
    const [seenId, setSeenId] = useState<string | null>(null);
    const messages = session.synced
        ? (session.workspace?.messages ?? [])
        : [];
    const ordered = byTime(messages);
    const main = ordered.filter((item) => item.thread === "main");
    const ordinals = mainOrdinals(messages);
    const tailId = main[main.length - 1]?.message_id ?? null;
    const catalog = session.workspace?.catalog ?? [];
    const selection = session.synced
        ? session.workspace?.selection
        : undefined;
    const draft = selection
        ? draftFromSelection(selection.mode, selection.document_ids)
        : null;
    const ids = catalog.map((item) => item.document_id);
    const count = draft ? selectedCount(draft, ids) : 0;
    const selectionFailed = session.notices.some(
        (item) => item.key === "selection",
    );
    const noDocs = sendBlocked(draft, ids, false);
    const showNoDocs = draft !== null && noDocs;
    const sendDisabled =
        !session.synced ||
        session.phase === "error" ||
        noDocs ||
        selectionFailed ||
        !session.mainDraft.trim() ||
        session.blocking;
    const unseen =
        !atBottom && tailId !== null && tailId !== seenId;

    useEffect(() => {
        onJumpReady((messageId) => {
            const node = document.getElementById(`m-${messageId}`);
            if (!node) {
                return;
            }
            node.scrollIntoView({ block: "start" });
            if (node instanceof HTMLElement) {
                node.focus();
            }
            window.location.hash = `m-${messageId}`;
        });
    }, [onJumpReady]);

    useEffect(() => {
        if (session.mainFocusToken === 0) {
            return;
        }
        inputRef.current?.focus();
    }, [session.mainFocusToken]);

    useEffect(() => {
        if (hidden) {
            return;
        }
        const node = logRef.current;
        if (!node) {
            return;
        }
        node.scrollTop = parkedScroll.current;
    }, [hidden]);

    useEffect(() => {
        restored.current = null;
    }, [session.chatId]);

    useEffect(() => {
        if (!session.synced || !session.chatId) {
            return;
        }
        if (restored.current === session.chatId) {
            return;
        }
        restored.current = session.chatId;
        const node = logRef.current;
        const anchor = session.anchorId;
        ignoreScroll.current = true;
        const target = anchor
            ? document.getElementById(`m-${anchor}`)
            : null;
        if (target) {
            target.scrollIntoView?.({ block: "start" });
            setAtBottom(anchor === tailId);
            setSeenId(anchor);
        } else if (node) {
            node.scrollTop = node.scrollHeight;
            setAtBottom(true);
            setSeenId(tailId);
        }
        const timer = window.setTimeout(() => {
            ignoreScroll.current = false;
        }, 50);
        return () => window.clearTimeout(timer);
    }, [
        session.synced,
        session.chatId,
        session.anchorId,
        tailId,
    ]);

    function onScroll(): void {
        const node = logRef.current;
        if (!node || ignoreScroll.current || hidden) {
            return;
        }
        parkedScroll.current = node.scrollTop;
        const away = awayFromBottom(
            node.scrollTop,
            node.clientHeight,
            node.scrollHeight,
        );
        setAtBottom(!away);
        if (!away) {
            const visible = topMessage(node);
            if (visible) {
                session.rememberAnchor(visible);
            }
        } else if (tailId) {
            setSeenId(tailId);
        }
    }

    function jumpToEnd(): void {
        const node = logRef.current;
        if (!node) {
            return;
        }
        ignoreScroll.current = true;
        node.scrollTop = node.scrollHeight;
        setAtBottom(true);
        if (tailId) {
            setSeenId(tailId);
            document.getElementById(`m-${tailId}`)?.focus();
        }
        window.setTimeout(() => {
            ignoreScroll.current = false;
        }, 50);
    }

    return (
        <main
            id="main-chat"
            className="pane pane-center"
            aria-label="Основной чат"
            hidden={hidden}
            aria-busy={session.phase === "loading"}
        >
            <div className="pane-head">
                <h2>Основной чат</h2>
                {session.synced ? (
                    <p>Документы поиска · {count}</p>
                ) : null}
                <button
                    type="button"
                    disabled={!session.synced}
                    onClick={(event) => onOutline(event.currentTarget)}
                >
                    К списку вопросов
                </button>
                <HeaderMenu
                    disabled={
                        !session.synced ||
                        !session.workspace?.active_chat
                    }
                    onDelete={onDelete}
                />
            </div>
            {!session.synced && session.phase === "loading" ? (
                <p>Загрузка чата</p>
            ) : null}
            {session.phase === "ready" && !session.chatId ? (
                <p>Выберите чат или создайте новый.</p>
            ) : null}
            {session.notice ? <p>{session.notice}</p> : null}
            <div
                className="log"
                ref={logRef}
                onScroll={onScroll}
            >
                {main.map((message) => (
                    <article
                        key={message.message_id}
                        id={`m-${message.message_id}`}
                        data-message={message.message_id}
                        tabIndex={-1}
                        className="message"
                    >
                        <p className="meta">
                            <span className="mono">
                                {ordinals.get(message.message_id)}
                            </span>
                            {message.kind === "question"
                                ? " Вопрос"
                                : " Ответ"}
                            {STATUS[message.status] ? (
                                <span className="tag">
                                    {STATUS[message.status]}
                                </span>
                            ) : null}
                        </p>
                        {message.kind === "question" ? (
                            <QuestionBody
                                message={message}
                                messages={ordered}
                                ordinals={ordinals}
                            />
                        ) : (
                            <AnswerBody
                                message={message}
                                messages={ordered}
                                catalog={catalog}
                                onSource={onSource}
                            />
                        )}
                    </article>
                ))}
            </div>
            {atBottom ? null : (
                <div className="jump">
                    {unseen ? <p>Новые сообщения</p> : null}
                    <button type="button" onClick={jumpToEnd}>
                        К последнему сообщению
                    </button>
                </div>
            )}
            <form
                className="composer"
                onSubmit={(event) => {
                    event.preventDefault();
                    if (!sendDisabled) {
                        session.sendMain();
                    }
                }}
            >
                <label className="sr" htmlFor="main-question">
                    Вопрос основного чата
                </label>
                <textarea
                    id="main-question"
                    aria-label="Вопрос основного чата"
                    ref={inputRef}
                    rows={3}
                    placeholder="Введите вопрос"
                    value={session.mainDraft}
                    disabled={!session.synced || session.blocking}
                    onChange={(event) =>
                        session.setMainDraft(event.target.value)
                    }
                />
                <button
                    type="submit"
                    className="primary"
                    disabled={sendDisabled}
                    aria-describedby={
                        showNoDocs ? "selection-hint" : undefined
                    }
                >
                    Отправить
                </button>
            </form>
            {showNoDocs ? (
                <p id="selection-hint">
                    Отправка недоступна, пока не выбран документ.
                </p>
            ) : null}
        </main>
    );
}

function QuestionBody({
    message,
    messages,
    ordinals,
}: {
    message: Message;
    messages: Message[];
    ordinals: Map<string, number>;
}) {
    const session = useSession();
    const answer = messages.find(
        (item) =>
            item.kind === "answer" && item.reply_to === message.message_id,
    );
    const payload = answer
        ? session.answers[answer.message_id]
        : undefined;
    const condensed = payload?.condensed_query.condensed_question;
    const history = payload?.condensed_query.answered_in_history;
    const number = history ? ordinals.get(history) : undefined;
    return (
        <div>
            <p>{message.text}</p>
            {condensed && wordingDiffers(message.text, condensed) ? (
                <p>Понял вопрос как: {condensed}</p>
            ) : null}
            {history ? (
                <a
                    href={`#m-${history}`}
                    onClick={(event) => {
                        event.preventDefault();
                        document.getElementById(`m-${history}`)?.focus();
                        document
                            .getElementById(`m-${history}`)
                            ?.scrollIntoView({ block: "start" });
                    }}
                >
                    Это уже обсуждалось
                    {number ? ` (сообщение ${number})` : ""}
                </a>
            ) : null}
        </div>
    );
}

function AnswerBody({
    message,
    messages,
    catalog,
    onSource,
}: {
    message: Message;
    messages: Message[];
    catalog: CatalogEntry[];
    onSource: (citationId: string, returnTo: HTMLElement) => void;
}) {
    const session = useSession();
    const payload = session.answers[message.message_id];
    const question = messages.find(
        (item) => item.message_id === message.reply_to,
    );
    return (
        <div>
            <MarkdownText text={message.text} />
            {payload ? (
                <Comparison payload={payload} onSource={onSource} />
            ) : null}
            <ul className="cites">
                {payload?.citations?.map((item) => (
                    <li key={item.citation_id}>
                        <button
                            type="button"
                            onClick={(event) =>
                                onSource(
                                    item.citation_id,
                                    event.currentTarget,
                                )
                            }
                        >
                            {citationName(item)}
                        </button>
                    </li>
                ))}
            </ul>
            {payload?.gaps && payload.gaps.length > 0 ? (
                <section>
                    <h3>Чего не хватает</h3>
                    <ul>
                        {payload.gaps.map((gap) => (
                            <li key={gap.gap_id}>{gap.description}</li>
                        ))}
                    </ul>
                </section>
            ) : null}
            {message.status === "failed" && question ? (
                <button
                    type="button"
                    onClick={() => session.resendQuestion(question.text)}
                >
                    Повторить
                </button>
            ) : null}
            {payload ? (
                <Details
                    message={message}
                    payload={payload}
                    catalog={catalog}
                />
            ) : null}
        </div>
    );
}

function Details({
    message,
    payload,
    catalog,
}: {
    message: Message;
    payload: AnswerPayload;
    catalog: CatalogEntry[];
}) {
    const { loadContextCard } = useSession();
    const [card, setCard] = useState<ContextCard | null>(null);
    const [cardNote, setCardNote] = useState<string | null>(null);
    const scope = message.query_scope;
    const aspects = [...payload.condensed_query.subqueries].sort(
        (left, right) => left.order_index - right.order_index,
    );
    return (
        <details
            onToggle={(event) => {
                const node = event.currentTarget;
                if (!node.open || card || cardNote) {
                    return;
                }
                void loadContextCard()
                    .then((next) => setCard(next))
                    .catch((error: unknown) => {
                        if (isApiError(error) && error.status === 404) {
                            setCardNote(
                                "Карточка контекста ещё не готова",
                            );
                            return;
                        }
                        setCardNote("Не удалось загрузить карточку");
                    });
            }}
        >
            <summary>Область и аспекты</summary>
            {scope ? (
                <div>
                    <p>
                        Фактическая область:{" "}
                        {names(scope.admitted_document_ids, catalog)}
                    </p>
                    <p>
                        Режим:{" "}
                        {scope.mode === "all_available"
                            ? "Все документы"
                            : "Выбранные документы"}
                    </p>
                    <p>
                        Снимок{" "}
                        <span className="mono">
                            {scope.corpus_snapshot_id}
                        </span>
                    </p>
                </div>
            ) : null}
            <p>
                Редакции:{" "}
                {payload.version_scope.groups
                    .map((group) => group.label)
                    .join(", ")}
            </p>
            <h3>Поисковые аспекты</h3>
            <ol>
                {aspects.map((item) => (
                    <li key={item.subquery_id}>
                        {item.aspect}. {item.semantic_query}
                    </li>
                ))}
            </ol>
            <h3>Карточка контекста</h3>
            {cardNote ? <p>{cardNote}</p> : null}
            {card ? <CardView card={card} /> : null}
        </details>
    );
}

function CardView({ card }: { card: ContextCard }) {
    return (
        <div>
            <p>
                Ревизия {card.revision}, граница {card.boundary_message_id}
            </p>
            <h4>Нормативы</h4>
            <ul>
                {(card.norms ?? []).map((item) => (
                    <li key={`${item.designation}-${item.printed_path ?? ""}`}>
                        {item.designation}
                        {item.printed_path ? `, ${item.printed_path}` : ""}
                    </li>
                ))}
            </ul>
            <h4>Параметры</h4>
            <ul>
                {(card.parameters ?? []).map((item) => (
                    <li key={item.name}>
                        {item.name}: {item.value}
                        {item.unit ? ` ${item.unit}` : ""}
                    </li>
                ))}
            </ul>
            <h4>Ограничения</h4>
            <ul>
                {(card.constraints ?? []).map((item) => (
                    <li key={item.text}>{item.text}</li>
                ))}
            </ul>
            <h4>Открытые вопросы</h4>
            <ul>
                {(card.open_questions ?? []).map((item) => (
                    <li key={item.description}>{item.description}</li>
                ))}
            </ul>
        </div>
    );
}

function Comparison({
    payload,
    onSource,
}: {
    payload: AnswerPayload;
    onSource: (citationId: string, returnTo: HTMLElement) => void;
}) {
    const groups = payload.version_scope.groups;
    if (groups.length < 2) {
        return null;
    }
    return (
        <div className="columns">
            {groups.map((group) => (
                <section key={group.group_id}>
                    <h3>{group.label}</h3>
                    <ul>
                        {citationsFor(payload, group).map((item) => (
                            <li key={item.citation_id}>
                                <button
                                    type="button"
                                    onClick={(event) =>
                                        onSource(
                                            item.citation_id,
                                            event.currentTarget,
                                        )
                                    }
                                >
                                    {citationName(item)}
                                </button>
                            </li>
                        ))}
                    </ul>
                </section>
            ))}
        </div>
    );
}

function citationsFor(
    payload: AnswerPayload,
    group: VersionGroup,
): Citation[] {
    const versions = new Set(group.members.map((item) => item.version_id));
    const byEvidence = new Map(
        (payload.evidence ?? []).map((item) => [
            item.evidence_id,
            item.version_id,
        ]),
    );
    return (payload.citations ?? []).filter((item) =>
        versions.has(byEvidence.get(item.evidence_id) ?? ""),
    );
}

function citationName(item: Citation): string {
    const edition = item.edition_label ?? "не установлена";
    return (
        `${item.designation}, ${edition}, ` +
        `${item.printed_path}, ${item.locator_label}`
    );
}

function names(ids: readonly string[], catalog: CatalogEntry[]): string {
    if (ids.length === 0) {
        return "нет";
    }
    return ids
        .map((id) => {
            const entry = catalog.find((item) => item.document_id === id);
            return entry?.designation ?? id;
        })
        .join(", ");
}

function topMessage(node: HTMLElement): string | null {
    const items = [
        ...node.querySelectorAll<HTMLElement>("[data-message]"),
    ];
    for (const item of items) {
        if (item.offsetTop + item.offsetHeight >= node.scrollTop + 8) {
            return item.dataset.message ?? null;
        }
    }
    return null;
}

function HeaderMenu({
    disabled,
    onDelete,
}: {
    disabled: boolean;
    onDelete: (returnTo: HTMLElement) => void;
}) {
    const [open, setOpen] = useState(false);
    const buttonRef = useRef<HTMLButtonElement>(null);
    return (
        <div className="menu">
            <button
                ref={buttonRef}
                type="button"
                aria-haspopup="menu"
                aria-expanded={open}
                aria-label="Действия открытого чата"
                disabled={disabled}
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
