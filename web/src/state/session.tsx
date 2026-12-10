import {
    createContext,
    useCallback,
    useContext,
    useEffect,
    useRef,
    useState,
    type ReactNode,
} from "react";
import { useMatch, useNavigate } from "react-router-dom";

import {
    errorText,
    isApiError,
    type ChatClient,
} from "../api/client";
import { anchorKey, draftKey, readDraft, writeDraft } from "../model/draft";
import type { SelectionDraft } from "../model/selection";
import { lastBoundary, sortChats } from "../model/text";
import type {
    AcceptedQuery,
    AnswerPayload,
    Chat,
    ContextCard,
    Message,
    PostMessage,
    Selection,
    SelectionInput,
    SideAccepted,
    SourceView,
    SummaryAccepted,
    Workspace,
} from "@contracts";

export interface NoticeAction {
    label: string;
    name: string;
    run: () => void;
}

export interface Notice {
    key: string;
    text: string;
    action?: NoticeAction;
}

interface SessionValue {
    phase: "loading" | "ready" | "error";
    errorMessage: string | null;
    notice: string | null;
    workspace: Workspace | null;
    answers: Record<string, AnswerPayload>;
    activity: string | null;
    blocking: boolean;
    notices: Notice[];
    mainDraft: string;
    sideDraft: string;
    setMainDraft: (value: string) => void;
    setSideDraft: (value: string) => void;
    mainFocusToken: number;
    anchorId: string | null;
    chatId: string | undefined;
    synced: boolean;
    reload: () => void;
    createChat: () => void;
    changeSelection: (next: SelectionDraft) => void;
    sendMain: () => void;
    resendQuestion: (text: string) => void;
    sendSide: () => void;
    createSummary: () => void;
    deleteChat: (chatId: string, operationId: string) => Promise<void>;
    openCitation: (citationId: string) => Promise<SourceView>;
    loadContextCard: () => Promise<ContextCard>;
    rememberAnchor: (messageId: string) => void;
    transferToMain: (text: string) => void;
}

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
    const value = useContext(SessionContext);
    if (!value) {
        throw new Error("сессия не подключена");
    }
    return value;
}

export function SessionProvider({
    client,
    userId,
    pollMs = 800,
    children,
}: {
    client: ChatClient;
    userId: string;
    pollMs?: number;
    children: ReactNode;
}) {
    const navigate = useNavigate();
    const match = useMatch("/chats/:chatId");
    const chatId = match?.params.chatId;
    const [data, setData] = useState<Workspace | null>(null);
    const [answers, setAnswers] = useState<Record<string, AnswerPayload>>(
        {},
    );
    const [phase, setPhase] = useState<"loading" | "ready" | "error">(
        "loading",
    );
    const [errorMessage, setErrorMessage] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const [activity, setActivity] = useState<string | null>(null);
    const [reloadToken, setReloadToken] = useState(0);
    const [mainFocusToken, setMainFocusToken] = useState(0);
    const [createFailed, setCreateFailed] = useState(false);
    const [mainFailed, setMainFailed] = useState(false);
    const [sideFailed, setSideFailed] = useState(false);
    const [summaryFailed, setSummaryFailed] = useState(false);
    const [selectionFailed, setSelectionFailed] = useState(false);
    const [waitFailed, setWaitFailed] = useState(false);
    const mainDraft = useDraftSlot(userId, chatId, "main");
    const sideDraft = useDraftSlot(userId, chatId, "side");
    const clientRef = useRef(client);
    clientRef.current = client;
    const dataRef = useRef(data);
    dataRef.current = data;
    const chatRef = useRef(chatId);
    chatRef.current = chatId;
    const pollMsRef = useRef(pollMs);
    pollMsRef.current = pollMs;
    const deletedRef = useRef(new Set<string>());
    const polls = useRef(new Map<string, AbortController>());
    const createOp = useRef<string | null>(null);
    const selectionOp = useRef<string | null>(null);
    const selectionBody = useRef<SelectionInput | null>(null);
    const selectionBusy = useRef(false);
    const mainTextRef = useRef(mainDraft.text);
    mainTextRef.current = mainDraft.text;
    const mainOpRef = useRef(mainDraft.operationId);
    mainOpRef.current = mainDraft.operationId;
    const sideTextRef = useRef(sideDraft.text);
    sideTextRef.current = sideDraft.text;
    const sideOpRef = useRef(sideDraft.operationId);
    sideOpRef.current = sideDraft.operationId;
    const summaryOp = useRef<string | null>(null);
    const waitTarget = useRef<{ chatId: string; messageId: string } | null>(
        null,
    );
    const anchorTimer = useRef<number | null>(null);

    const watch = useCallback((targetChat: string, messageId: string) => {
        const key = `${targetChat}:${messageId}`;
        polls.current.get(key)?.abort();
        const controller = new AbortController();
        polls.current.set(key, controller);
        waitTarget.current = { chatId: targetChat, messageId };
        void followAnswer(
            targetChat,
            messageId,
            controller.signal,
            {
                clientRef,
                chatRef,
                deletedRef,
                pollMsRef,
                setAnswers,
                setData,
                setActivity,
                setWaitFailed,
            },
        );
    }, []);

    useEffect(() => {
        let cancelled = false;
        setPhase("loading");
        setAnswers({});
        void clientRef.current
            .workspace(chatId)
            .then((workspace) => {
                if (cancelled) {
                    return;
                }
                const nextId = workspace.chats[0]?.chat_id;
                if (!chatId && nextId) {
                    navigate(`/chats/${nextId}`);
                    return;
                }
                setData(workspace);
                setNotice(workspace.notice ?? null);
                setPhase("ready");
                for (const message of workspace.messages ?? []) {
                    if (message.kind !== "answer") {
                        continue;
                    }
                    if (message.status === "pending") {
                        setActivity("Ответ готовится");
                        watch(message.chat_id, message.message_id);
                    } else {
                        void clientRef.current
                            .getMessage(message.chat_id, message.message_id)
                            .then((view) => {
                                if (cancelled || !view.answer) {
                                    return;
                                }
                                const answer = view.answer as AnswerPayload;
                                setAnswers((prev) => ({
                                    ...prev,
                                    [message.message_id]: answer,
                                }));
                            })
                            .catch(() => undefined);
                    }
                }
            })
            .catch((error: unknown) => {
                if (cancelled) {
                    return;
                }
                setPhase("error");
                setErrorMessage(errorText(error));
            });
        return () => {
            cancelled = true;
        };
    }, [chatId, navigate, reloadToken, watch]);

    const reload = useCallback(() => {
        setReloadToken((value) => value + 1);
    }, []);

    const createChat = useCallback(() => {
        const operationId = createOp.current ?? crypto.randomUUID();
        createOp.current = operationId;
        setActivity("Создаётся");
        setCreateFailed(false);
        void clientRef.current
            .createChat({ client_operation_id: operationId })
            .then((chat) => {
                createOp.current = null;
                setActivity((value) =>
                    value === "Создаётся" ? null : value,
                );
                navigate(`/chats/${chat.chat_id}`);
            })
            .catch(() => {
                setActivity((value) =>
                    value === "Создаётся" ? null : value,
                );
                setCreateFailed(true);
            });
    }, [navigate]);

    const changeSelection = useCallback((next: SelectionDraft) => {
        const current = dataRef.current;
        const chat = current?.active_chat;
        const selection = current?.selection;
        if (!chat || !selection || selectionBusy.current) {
            return;
        }
        if (chat.chat_id !== chatRef.current) {
            return;
        }
        const operationId = selectionOp.current ?? crypto.randomUUID();
        const body: SelectionInput = {
            mode: next.mode,
            revision: selection.revision,
            client_operation_id: operationId,
            document_ids:
                next.mode === "all_available" ? [] : [...next.documentIds],
        };
        selectionOp.current = operationId;
        selectionBody.current = body;
        selectionBusy.current = true;
        setActivity("Сохраняется");
        setSelectionFailed(false);
        setData((prev) => withDraftSelection(prev, next));
        void clientRef.current
            .putSelection(chat.chat_id, body)
            .then((saved) => {
                selectionBusy.current = false;
                selectionOp.current = null;
                selectionBody.current = null;
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                setData((prev) => withSavedSelection(prev, saved));
            })
            .catch((error: unknown) => {
                selectionBusy.current = false;
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                if (isApiError(error) && error.code === "stale_selection") {
                    selectionOp.current = null;
                    selectionBody.current = null;
                    setReloadToken((value) => value + 1);
                    return;
                }
                setSelectionFailed(true);
            });
    }, []);

    const submitMain = useCallback(
        (text: string, operationId: string, clearDraft: boolean) => {
            const current = dataRef.current;
            const chat = current?.active_chat;
            const selection = current?.selection;
            if (!chat || !selection || chat.chat_id !== chatRef.current) {
                return;
            }
            const trimmed = text.trim();
            if (!trimmed || selectionBusy.current) {
                return;
            }
            setActivity("Сохраняется");
            setMainFailed(false);
            const body: PostMessage = {
                client_operation_id: operationId,
                text: trimmed,
                selection: {
                    mode: selection.mode,
                    revision: selection.revision,
                    document_ids:
                        selection.mode === "all_available"
                            ? []
                            : [...(selection.document_ids ?? [])],
                },
            };
            void clientRef.current
                .postMessage(chat.chat_id, body)
                .then((accepted) => {
                    if (deletedRef.current.has(chat.chat_id)) {
                        return;
                    }
                    if (clearDraft) {
                        mainDraft.clear();
                        mainOpRef.current = null;
                    }
                    setActivity("Ответ готовится");
                    setData((prev) => appendAccepted(prev, accepted));
                    watch(chat.chat_id, accepted.answer.message_id);
                })
                .catch(() => {
                    setActivity((value) =>
                        value === "Сохраняется" ? null : value,
                    );
                    setMainFailed(true);
                });
        },
        [mainDraft, watch],
    );

    const sendMain = useCallback(() => {
        const operationId = mainOpRef.current ?? crypto.randomUUID();
        mainDraft.setOperationId(operationId);
        mainOpRef.current = operationId;
        submitMain(mainTextRef.current, operationId, true);
    }, [mainDraft, submitMain]);

    const resendQuestion = useCallback(
        (text: string) => {
            submitMain(text, crypto.randomUUID(), false);
        },
        [submitMain],
    );

    const sendSide = useCallback(() => {
        const current = dataRef.current;
        const chat = current?.active_chat;
        if (!chat || chat.chat_id !== chatRef.current) {
            return;
        }
        const text = sideTextRef.current.trim();
        const boundary = lastBoundary(current?.messages ?? []);
        if (!text || !boundary) {
            return;
        }
        const operationId = sideOpRef.current ?? crypto.randomUUID();
        sideDraft.setOperationId(operationId);
        sideOpRef.current = operationId;
        setActivity("Сохраняется");
        setSideFailed(false);
        void clientRef.current
            .postSide(chat.chat_id, {
                client_operation_id: operationId,
                text,
                seen_boundary_message_id: boundary,
            })
            .then((accepted) => {
                sideDraft.clear();
                sideOpRef.current = null;
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                setData((prev) => appendSide(prev, accepted));
            })
            .catch(() => {
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                setSideFailed(true);
            });
    }, [sideDraft]);

    const createSummary = useCallback(() => {
        const chat = dataRef.current?.active_chat;
        if (!chat || chat.chat_id !== chatRef.current) {
            return;
        }
        const operationId = summaryOp.current ?? crypto.randomUUID();
        summaryOp.current = operationId;
        setActivity("Сохраняется");
        setSummaryFailed(false);
        void clientRef.current
            .postSummary(chat.chat_id, {
                client_operation_id: operationId,
            })
            .then((accepted) => {
                summaryOp.current = null;
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                setData((prev) => appendSummary(prev, accepted));
            })
            .catch(() => {
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                setSummaryFailed(true);
            });
    }, []);

    const deleteChat = useCallback(
        async (targetId: string, operationId: string) => {
            deletedRef.current.add(targetId);
            setActivity("Сохраняется");
            try {
                await clientRef.current.deleteChat(targetId, {
                    client_operation_id: operationId,
                });
                for (const [key, controller] of polls.current) {
                    if (key.startsWith(`${targetId}:`)) {
                        controller.abort();
                    }
                }
                const rest = sortChats(
                    (dataRef.current?.chats ?? []).filter(
                        (item) => item.chat_id !== targetId,
                    ),
                );
                if (chatRef.current === targetId) {
                    const next = rest[0];
                    navigate(next ? `/chats/${next.chat_id}` : "/");
                } else {
                    setData((prev) =>
                        prev ? { ...prev, chats: rest } : prev,
                    );
                }
            } catch (error) {
                deletedRef.current.delete(targetId);
                throw error;
            } finally {
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
            }
        },
        [navigate],
    );

    const openCitation = useCallback((citationId: string) => {
        const id = chatRef.current;
        if (!id) {
            return Promise.reject(
                new Error("Чат не открыт"),
            );
        }
        return clientRef.current.getCitation(id, citationId);
    }, []);

    const loadContextCard = useCallback(() => {
        const id = chatRef.current;
        if (!id) {
            return Promise.reject(new Error("Чат не открыт"));
        }
        return clientRef.current.getContextCard(id);
    }, []);

    const rememberAnchor = useCallback(
        (messageId: string) => {
            const id = chatRef.current;
            if (!id || deletedRef.current.has(id)) {
                return;
            }
            localStorage.setItem(anchorKey(userId, id), messageId);
            if (anchorTimer.current !== null) {
                window.clearTimeout(anchorTimer.current);
            }
            anchorTimer.current = window.setTimeout(() => {
                if (deletedRef.current.has(id)) {
                    return;
                }
                void clientRef.current
                    .putViewState(id, { anchor_message_id: messageId })
                    .catch(() => undefined);
            }, 400);
        },
        [userId],
    );

    const transferToMain = useCallback(
        (text: string) => {
            mainDraft.setText(text);
            mainDraft.setOperationId(null);
            mainOpRef.current = null;
            setMainFocusToken((value) => value + 1);
        },
        [mainDraft],
    );

    const retryWait = useCallback(() => {
        const target = waitTarget.current;
        if (!target || deletedRef.current.has(target.chatId)) {
            return;
        }
        setWaitFailed(false);
        setActivity("Ответ готовится");
        watch(target.chatId, target.messageId);
    }, [watch]);

    const retrySelection = useCallback(() => {
        const body = selectionBody.current;
        const chat = dataRef.current?.active_chat;
        if (!body || !chat) {
            return;
        }
        selectionBusy.current = true;
        setActivity("Сохраняется");
        setSelectionFailed(false);
        void clientRef.current
            .putSelection(chat.chat_id, body)
            .then((saved) => {
                selectionBusy.current = false;
                selectionOp.current = null;
                selectionBody.current = null;
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                setData((prev) => withSavedSelection(prev, saved));
            })
            .catch(() => {
                selectionBusy.current = false;
                setActivity((value) =>
                    value === "Сохраняется" ? null : value,
                );
                setSelectionFailed(true);
            });
    }, []);

    const loadedId = data?.active_chat?.chat_id;
    const synced =
        phase === "ready" &&
        chatId !== undefined &&
        loadedId === chatId;
    const serverAnchor = synced
        ? (data?.anchor_message_id ?? null)
        : null;
    const storedAnchor =
        chatId !== undefined
            ? localStorage.getItem(anchorKey(userId, chatId))
            : null;
    const anchorId = serverAnchor ?? storedAnchor;
    const blocking =
        activity === "Сохраняется" || activity === "Создаётся";
    const notices: Notice[] = [];
    if (activity) {
        notices.push({ key: "activity", text: activity });
    }
    if (createFailed) {
        notices.push({
            key: "create",
            text: "Не удалось сохранить",
            action: {
                label: "Повторить",
                name: "Повторить создание чата",
                run: createChat,
            },
        });
    }
    if (selectionFailed) {
        notices.push({
            key: "selection",
            text: "Не удалось сохранить",
            action: {
                label: "Повторить",
                name: "Повторить сохранение выбора",
                run: retrySelection,
            },
        });
    }
    if (mainFailed) {
        notices.push({
            key: "main",
            text: "Не удалось сохранить",
            action: {
                label: "Повторить",
                name: "Повторить сохранение вопроса",
                run: sendMain,
            },
        });
    }
    if (sideFailed) {
        notices.push({
            key: "side",
            text: "Не удалось сохранить",
            action: {
                label: "Повторить",
                name: "Повторить сохранение уточнения",
                run: sendSide,
            },
        });
    }
    if (summaryFailed) {
        notices.push({
            key: "summary",
            text: "Не удалось сохранить",
            action: {
                label: "Повторить",
                name: "Повторить создание резюме",
                run: createSummary,
            },
        });
    }
    if (waitFailed) {
        notices.push({
            key: "wait",
            text: "Не удалось получить ответ",
            action: {
                label: "Повторить",
                name: "Повторить ожидание ответа",
                run: retryWait,
            },
        });
    }

    const value: SessionValue = {
        phase,
        errorMessage,
        notice: phase === "ready" ? notice : null,
        workspace: data,
        answers,
        activity,
        blocking,
        notices,
        mainDraft: mainDraft.text,
        sideDraft: sideDraft.text,
        setMainDraft: mainDraft.setText,
        setSideDraft: sideDraft.setText,
        mainFocusToken,
        anchorId,
        chatId,
        synced,
        reload,
        createChat,
        changeSelection,
        sendMain,
        resendQuestion,
        sendSide,
        createSummary,
        deleteChat,
        openCitation,
        loadContextCard,
        rememberAnchor,
        transferToMain,
    };

    return (
        <SessionContext.Provider value={value}>
            {children}
        </SessionContext.Provider>
    );
}

function useDraftSlot(
    userId: string,
    chatId: string | undefined,
    thread: "main" | "side",
) {
    const key = chatId ? draftKey(userId, chatId, thread) : "";
    const [storedKey, setStoredKey] = useState(key);
    const initial = readDraft(key);
    const [text, setText] = useState(initial.text);
    const [operationId, setOperationId] = useState<string | null>(
        initial.operationId,
    );
    if (storedKey !== key) {
        const next = readDraft(key);
        setStoredKey(key);
        setText(next.text);
        setOperationId(next.operationId);
    }
    useEffect(() => {
        writeDraft(key, { text, operationId });
    }, [key, text, operationId]);
    const clear = useCallback(() => {
        setText("");
        setOperationId(null);
    }, []);
    return { text, setText, operationId, setOperationId, clear };
}

interface FollowRefs {
    clientRef: React.RefObject<ChatClient>;
    chatRef: React.RefObject<string | undefined>;
    deletedRef: React.RefObject<Set<string>>;
    pollMsRef: React.RefObject<number>;
    setAnswers: React.Dispatch<
        React.SetStateAction<Record<string, AnswerPayload>>
    >;
    setData: React.Dispatch<React.SetStateAction<Workspace | null>>;
    setActivity: React.Dispatch<React.SetStateAction<string | null>>;
    setWaitFailed: React.Dispatch<React.SetStateAction<boolean>>;
}

async function followAnswer(
    targetChat: string,
    messageId: string,
    signal: AbortSignal,
    refs: FollowRefs,
): Promise<void> {
    for (let attempt = 0; attempt < 40; attempt += 1) {
        if (signal.aborted || refs.deletedRef.current.has(targetChat)) {
            return;
        }
        try {
            const view = await refs.clientRef.current.getMessage(
                targetChat,
                messageId,
            );
            if (
                signal.aborted ||
                refs.deletedRef.current.has(targetChat) ||
                refs.chatRef.current !== targetChat
            ) {
                return;
            }
            if (view.answer) {
                refs.setAnswers((prev) => ({
                    ...prev,
                    [messageId]: view.answer as AnswerPayload,
                }));
            }
            refs.setData((prev) => replaceMessage(prev, view.message));
            if (view.message.status !== "pending") {
                refs.setActivity((current) =>
                    current === "Ответ готовится" ? null : current,
                );
                return;
            }
        } catch (error) {
            if (
                signal.aborted ||
                refs.deletedRef.current.has(targetChat)
            ) {
                return;
            }
            if (isApiError(error) && error.status === 404) {
                return;
            }
            refs.setWaitFailed(true);
            refs.setActivity((current) =>
                current === "Ответ готовится" ? null : current,
            );
            return;
        }
        const pause = refs.pollMsRef.current || 15;
        await delay(pause, signal);
    }
    refs.setWaitFailed(true);
    refs.setActivity((current) =>
        current === "Ответ готовится" ? null : current,
    );
}

function delay(ms: number, signal: AbortSignal): Promise<void> {
    return new Promise((resolve) => {
        const timer = window.setTimeout(() => resolve(), ms);
        signal.addEventListener("abort", () => {
            window.clearTimeout(timer);
            resolve();
        });
    });
}

function replaceMessage(
    prev: Workspace | null,
    message: Message,
): Workspace | null {
    if (!prev?.messages) {
        return prev;
    }
    return {
        ...prev,
        messages: prev.messages.map((item) =>
            item.message_id === message.message_id ? message : item,
        ),
    };
}

function withDraftSelection(
    prev: Workspace | null,
    draft: SelectionDraft,
): Workspace | null {
    if (!prev?.selection) {
        return prev;
    }
    const selection: Selection = {
        chat_id: prev.selection.chat_id,
        revision: prev.selection.revision,
        mode: draft.mode,
        updated_at: prev.selection.updated_at,
    };
    if (draft.mode === "documents" && draft.documentIds.length > 0) {
        selection.document_ids = [...draft.documentIds];
    }
    return { ...prev, selection };
}

function withSavedSelection(
    prev: Workspace | null,
    saved: Selection,
): Workspace | null {
    if (!prev) {
        return prev;
    }
    const touch = (chat: Chat): Chat =>
        chat.chat_id === saved.chat_id
            ? {
                  ...chat,
                  selection_revision: saved.revision,
                  updated_at: saved.updated_at,
              }
            : chat;
    return {
        ...prev,
        selection: saved,
        chats: sortChats(prev.chats.map(touch)),
        active_chat: prev.active_chat
            ? touch(prev.active_chat)
            : prev.active_chat,
    };
}

function appendAccepted(
    prev: Workspace | null,
    accepted: AcceptedQuery,
): Workspace | null {
    if (!prev?.active_chat) {
        return prev;
    }
    let chat = prev.active_chat;
    if (chat.title === "Новый чат") {
        chat = { ...chat, title: accepted.question.text };
    }
    chat = { ...chat, updated_at: accepted.answer.created_at };
    return {
        ...prev,
        active_chat: chat,
        chats: sortChats(
            prev.chats.map((item) =>
                item.chat_id === chat.chat_id ? chat : item,
            ),
        ),
        messages: [
            ...(prev.messages ?? []),
            accepted.question,
            accepted.answer,
        ],
    };
}

function appendSide(
    prev: Workspace | null,
    accepted: SideAccepted,
): Workspace | null {
    if (!prev?.active_chat) {
        return prev;
    }
    const messages = [...(prev.messages ?? []), accepted.message];
    if (accepted.answer) {
        messages.push(accepted.answer);
    }
    const chat = {
        ...prev.active_chat,
        updated_at: accepted.message.created_at,
    };
    return {
        ...prev,
        active_chat: chat,
        chats: sortChats(
            prev.chats.map((item) =>
                item.chat_id === chat.chat_id ? chat : item,
            ),
        ),
        messages,
    };
}

function appendSummary(
    prev: Workspace | null,
    accepted: SummaryAccepted,
): Workspace | null {
    if (!prev?.active_chat) {
        return prev;
    }
    const chat = {
        ...prev.active_chat,
        updated_at: accepted.message.created_at,
    };
    return {
        ...prev,
        active_chat: chat,
        chats: sortChats(
            prev.chats.map((item) =>
                item.chat_id === chat.chat_id ? chat : item,
            ),
        ),
        messages: [...(prev.messages ?? []), accepted.message],
    };
}
