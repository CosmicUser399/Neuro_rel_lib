import { useCallback, useEffect, useRef, useState } from "react";

import { useSession } from "../state/session";
import { CenterPane } from "./CenterPane";
import {
    DeleteDialog,
    OutlineDialog,
    SourceDialog,
} from "./Dialogs";
import { LeftPane } from "./LeftPane";
import { RightPane } from "./RightPane";
import { useViewport } from "./useViewport";
import type { Chat } from "@contracts";

interface DeleteTarget {
    chat: Chat;
    operationId: string;
    returnTo: HTMLElement;
    failed: boolean;
}

export function Shell() {
    const session = useSession();
    const viewport = useViewport();
    const [leftOpen, setLeftOpen] = useState(false);
    const [rightOpen, setRightOpen] = useState(false);
    const [deleteTarget, setDeleteTarget] = useState<DeleteTarget | null>(
        null,
    );
    const [deleteBusy, setDeleteBusy] = useState(false);
    const [outline, setOutline] = useState<HTMLElement | null>(null);
    const [source, setSource] = useState<{
        id: string;
        returnTo: HTMLElement;
    } | null>(null);
    const leftToggle = useRef<HTMLButtonElement>(null);
    const rightToggle = useRef<HTMLButtonElement>(null);
    const jumpRef = useRef<(messageId: string) => void>(() => undefined);
    const seenFocus = useRef(session.mainFocusToken);

    const showLeft = viewport !== "narrow" || leftOpen;
    const showRight = viewport === "wide" || rightOpen;
    const showCenter = !(viewport === "narrow" && rightOpen);
    const leftOverlay = viewport === "narrow" && leftOpen;
    const rightOverlay = viewport === "medium" && rightOpen;
    const sidePage = viewport === "narrow" && rightOpen;

    const closeLeft = useCallback(() => {
        setLeftOpen(false);
        leftToggle.current?.focus();
    }, []);
    const closeRight = useCallback(() => {
        setRightOpen(false);
        rightToggle.current?.focus();
    }, []);
    const onJumpReady = useCallback(
        (jump: (messageId: string) => void) => {
            jumpRef.current = jump;
        },
        [],
    );
    const jump = useCallback(
        (messageId: string) => {
            if (viewport === "narrow") {
                setRightOpen(false);
            }
            window.setTimeout(() => jumpRef.current(messageId), 0);
        },
        [viewport],
    );

    useEffect(() => {
        document.title = "ИИ-консультант по НСИ";
    }, []);

    useEffect(() => {
        if (seenFocus.current === session.mainFocusToken) {
            return;
        }
        seenFocus.current = session.mainFocusToken;
        setRightOpen(false);
    }, [session.mainFocusToken]);

    return (
        <div className="app">
            <a className="skip" href="#main-chat">
                К основному чату
            </a>
            <header className="top">
                <h1>ИИ-консультант по НСИ</h1>
                <div className="top-actions">
                    <button
                        ref={leftToggle}
                        type="button"
                        className="toggle-left"
                        aria-expanded={leftOpen}
                        aria-controls="left-pane"
                        onClick={() => setLeftOpen((value) => !value)}
                    >
                        Документы и история
                    </button>
                    <button
                        ref={rightToggle}
                        type="button"
                        className="toggle-side"
                        aria-expanded={rightOpen}
                        aria-controls="right-pane"
                        onClick={() => setRightOpen((value) => !value)}
                    >
                        Боковой чат
                    </button>
                </div>
                <div className="live" aria-live="polite">
                    {session.notices.map((item) => item.text).join(". ")}
                </div>
                <div className="notices">
                    {session.notices.map((item) =>
                        item.action ? (
                            <p key={item.key}>
                                <span className="danger">
                                    {item.text}
                                </span>{" "}
                                <button
                                    type="button"
                                    aria-label={item.action.name}
                                    onClick={item.action.run}
                                >
                                    {item.action.label}
                                </button>
                            </p>
                        ) : null,
                    )}
                </div>
            </header>
            <div className={sidePage ? "grid side-open" : "grid"}>
                <LeftPane
                    hidden={!showLeft}
                    overlay={leftOverlay}
                    onClose={closeLeft}
                    onDelete={(chat, returnTo) =>
                        setDeleteTarget({
                            chat,
                            operationId: crypto.randomUUID(),
                            returnTo,
                            failed: false,
                        })
                    }
                />
                <CenterPane
                    hidden={!showCenter}
                    onDelete={(returnTo) => {
                        const chat = session.workspace?.active_chat;
                        if (!chat) {
                            return;
                        }
                        setDeleteTarget({
                            chat,
                            operationId: crypto.randomUUID(),
                            returnTo,
                            failed: false,
                        });
                    }}
                    onOutline={(returnTo) => setOutline(returnTo)}
                    onSource={(id, returnTo) =>
                        setSource({ id, returnTo })
                    }
                    onJumpReady={onJumpReady}
                />
                <RightPane
                    hidden={!showRight}
                    overlay={rightOverlay}
                    separate={sidePage}
                    onClose={closeRight}
                    onJump={jump}
                />
            </div>
            {deleteTarget ? (
                <DeleteDialog
                    title={deleteTarget.chat.title}
                    failed={deleteTarget.failed}
                    busy={deleteBusy}
                    returnTo={deleteTarget.returnTo}
                    onCancel={() => {
                        setDeleteBusy(false);
                        setDeleteTarget(null);
                    }}
                    onConfirm={() => {
                        const target = deleteTarget;
                        setDeleteBusy(true);
                        void session
                            .deleteChat(
                                target.chat.chat_id,
                                target.operationId,
                            )
                            .then(() => {
                                setDeleteBusy(false);
                                setDeleteTarget(null);
                            })
                            .catch(() => {
                                setDeleteBusy(false);
                                setDeleteTarget({
                                    ...target,
                                    failed: true,
                                });
                            });
                    }}
                />
            ) : null}
            {outline ? (
                <OutlineDialog
                    returnTo={outline}
                    onClose={() => setOutline(null)}
                    onJump={jump}
                />
            ) : null}
            {source ? (
                <SourceDialog
                    citationId={source.id}
                    returnTo={source.returnTo}
                    onClose={() => setSource(null)}
                />
            ) : null}
        </div>
    );
}
