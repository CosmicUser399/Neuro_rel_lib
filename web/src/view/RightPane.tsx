import { useEffect, useRef } from "react";

import { focusFirst, trapFocus } from "../a11y/focus";
import {
    byTime,
    lastBoundary,
    linkMessageRefs,
    mainOrdinals,
    suggestsMainSearch,
} from "../model/text";
import { useSession } from "../state/session";
import { MarkdownText } from "./MarkdownText";
import type { Message } from "@contracts";

export function RightPane({
    hidden,
    overlay,
    separate,
    onClose,
    onJump,
}: {
    hidden: boolean;
    overlay: boolean;
    separate: boolean;
    onClose: () => void;
    onJump: (messageId: string) => void;
}) {
    const session = useSession();
    const panel = useRef<HTMLElement>(null);
    const closeRef = useRef(onClose);
    closeRef.current = onClose;
    const messages = session.synced
        ? (session.workspace?.messages ?? [])
        : [];
    const side = byTime(messages).filter((item) => item.thread === "side");
    const ordinals = mainOrdinals(messages);
    const boundary = lastBoundary(messages);
    const canSummarize = messages.some(
        (item) => item.kind === "question" && item.status === "confirmed",
    );
    const sendDisabled =
        !session.synced ||
        !boundary ||
        !session.sideDraft.trim() ||
        session.blocking;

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

    return (
        <aside
            id="right-pane"
            ref={panel}
            className={
                overlay ? "pane pane-right overlay" : "pane pane-right"
            }
            aria-label="Боковой чат"
            hidden={hidden}
        >
            <div className="pane-head">
                <h2>Боковой чат</h2>
                {separate ? (
                    <button type="button" onClick={onClose}>
                        К основному чату
                    </button>
                ) : null}
                {overlay ? (
                    <button type="button" onClick={onClose}>
                        Закрыть боковой чат
                    </button>
                ) : null}
                <button
                    type="button"
                    disabled={
                        !session.synced ||
                        !canSummarize ||
                        session.blocking
                    }
                    onClick={session.createSummary}
                >
                    Создать резюме чата
                </button>
            </div>
            {!canSummarize && session.synced ? (
                <p>В пустом чате резюме недоступно.</p>
            ) : null}
            <div className="log">
                {side.map((message) => (
                    <SideMessage
                        key={message.message_id}
                        message={message}
                        messages={messages}
                        ordinals={ordinals}
                        onJump={onJump}
                    />
                ))}
            </div>
            <form
                className="composer"
                onSubmit={(event) => {
                    event.preventDefault();
                    if (!sendDisabled) {
                        session.sendSide();
                    }
                }}
            >
                <label className="sr" htmlFor="side-question">
                    Вопрос бокового чата
                </label>
                <textarea
                    id="side-question"
                    aria-label="Вопрос бокового чата"
                    rows={3}
                    placeholder="Уточнить"
                    value={session.sideDraft}
                    disabled={!session.synced || session.blocking || !boundary}
                    onChange={(event) =>
                        session.setSideDraft(event.target.value)
                    }
                />
                <button
                    type="submit"
                    className="primary"
                    disabled={sendDisabled}
                >
                    Отправить
                </button>
            </form>
            {!boundary && session.synced ? (
                <p>Сначала появится сообщение в основном чате.</p>
            ) : null}
        </aside>
    );
}

function SideMessage({
    message,
    messages,
    ordinals,
    onJump,
}: {
    message: Message;
    messages: Message[];
    ordinals: Map<string, number>;
    onJump: (messageId: string) => void;
}) {
    const session = useSession();
    if (message.kind === "summary") {
        const boundary = message.boundary_message_id ?? "";
        const number = ordinals.get(boundary);
        return (
            <article
                className="message summary"
                id={`m-${message.message_id}`}
            >
                <h3>Резюме</h3>
                <p>
                    Составлено до сообщения {number ?? ""}.
                </p>
                {number ? (
                    <a
                        href={`#m-${boundary}`}
                        onClick={(event) => {
                            event.preventDefault();
                            onJump(boundary);
                        }}
                    >
                        К сообщению {number}
                    </a>
                ) : null}
                <MarkdownText
                    text={linkMessageRefs(message.text, ordinals)}
                    onJump={onJump}
                />
            </article>
        );
    }
    const question = messages.find(
        (item) => item.message_id === message.reply_to,
    );
    const move =
        message.kind === "side_answer" &&
        suggestsMainSearch(message.text);
    return (
        <article className="message" id={`m-${message.message_id}`}>
            <p className="meta">
                {message.kind === "side_question" ? "Уточнение" : "Ответ"}
            </p>
            <MarkdownText text={message.text} onJump={onJump} />
            {move && question ? (
                <button
                    type="button"
                    onClick={() => session.transferToMain(question.text)}
                >
                    Перенести в основной чат
                </button>
            ) : null}
        </article>
    );
}
