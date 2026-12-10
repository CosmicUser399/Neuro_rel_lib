import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { bindClient, MemoryStore } from "../mocks/memory";
import { SessionProvider } from "../state/session";
import { Shell } from "./Shell";

function setWidth(width: number): void {
    Object.defineProperty(window, "innerWidth", {
        configurable: true,
        writable: true,
        value: width,
    });
    window.dispatchEvent(new Event("resize"));
}

function renderAt(path: string, width: number) {
    setWidth(width);
    const store = new MemoryStore({ answerDelayMs: 0 });
    const client = bindClient(store, "user-a");
    const view = render(
        <MemoryRouter initialEntries={[path]}>
            <SessionProvider client={client} userId="user-a" pollMs={0}>
                <Shell />
            </SessionProvider>
        </MemoryRouter>,
    );
    return { store, ...view };
}

describe("рабочий экран", () => {
    it("без адреса чата открывает последний диалог", async () => {
        renderAt("/", 1440);
        const all = (await screen.findByRole("checkbox", {
            name: "Все документы",
        })) as HTMLInputElement;
        await waitFor(() => expect(all).toBeEnabled());
        expect(all.indeterminate).toBe(true);
        expect(
            screen.getByRole("button", {
                name: /^Требования к сосудам/,
            }),
        ).toHaveAttribute("aria-current", "true");
    });

    it("на широком экране показывает название и три области", async () => {
        renderAt("/chats/chat-vessels", 1440);
        expect(
            await screen.findByRole("heading", {
                name: "ИИ-консультант по НСИ",
            }),
        ).toBeInTheDocument();
        expect(
            screen.getByRole("heading", { name: "Документы для поиска" }),
        ).toBeInTheDocument();
        expect(
            screen.getByRole("heading", { name: "Основной чат" }),
        ).toBeInTheDocument();
        expect(
            screen.getByRole("heading", { name: "Боковой чат" }),
        ).toBeInTheDocument();
        expect(screen.getByText("Документы поиска · 2")).toBeInTheDocument();
        const all = (await screen.findByRole("checkbox", {
            name: "Все документы",
        })) as HTMLInputElement;
        expect(all.indeterminate).toBe(true);
        expect(all).toHaveAttribute("aria-checked", "mixed");
    });

    it("пустой выбор блокирует отправку и хранит черновик", async () => {
        const user = userEvent.setup();
        renderAt("/chats/chat-empty", 1440);
        const box = await screen.findByRole("textbox", {
            name: "Вопрос основного чата",
        });
        const form = box.closest("form");
        expect(form).not.toBeNull();
        const send = within(form as HTMLElement).getByRole("button", {
            name: "Отправить",
        });
        expect(send).toBeDisabled();
        await user.type(box, "черновик вопроса");
        expect(box).toHaveValue("черновик вопроса");
        expect(send).toBeDisabled();
    });

    it("отмена удаления оставляет чат и возвращает фокус", async () => {
        const user = userEvent.setup();
        renderAt("/chats/chat-vessels", 1440);
        const actions = await screen.findByRole("button", {
            name: "Действия чата Требования к сосудам",
        });
        await user.click(actions);
        await user.click(
            screen.getByRole("menuitem", { name: "Удалить чат" }),
        );
        expect(
            screen.getByText(
                "Будет удалена и связанная история бокового чата.",
            ),
        ).toBeInTheDocument();
        await user.click(screen.getByRole("button", { name: "Отмена" }));
        expect(
            screen.getByRole("button", {
                name: /^Требования к сосудам/,
            }),
        ).toBeInTheDocument();
        await waitFor(() => expect(actions).toHaveFocus());
    });

    it("переходит из оглавления и источника", async () => {
        const user = userEvent.setup();
        renderAt("/chats/chat-vessels", 1440);
        expect(
            await screen.findByText(/Составлено до сообщения 4/),
        ).toBeInTheDocument();
        const wordings = screen.getAllByText(/Понял вопрос как:/);
        expect(wordings.length).toBeGreaterThan(0);
        expect(
            screen.getByRole("link", { name: /Это уже обсуждалось/ }),
        ).toBeInTheDocument();
        await user.click(
            screen.getByRole("button", { name: "К списку вопросов" }),
        );
        await user.click(
            screen.getByRole("button", { name: /Какие требования к сосуду/ }),
        );
        expect(document.getElementById("m-msg-q1")).toHaveFocus();
        await user.click(
            screen.getByRole("button", { name: /реквизиты без фрагмента/ }),
        );
        expect(
            await screen.findByText(/Фрагмент недоступен/),
        ).toBeInTheDocument();
        expect(
            screen.queryByText("Нормативное положение о массе сосуда."),
        ).not.toBeInTheDocument();
    });

    it("повтор после сбоя сохраняет один вопрос", async () => {
        const user = userEvent.setup();
        const { store } = renderAt("/chats/chat-all", 1440);
        const box = await screen.findByRole("textbox", {
            name: "Вопрос основного чата",
        });
        await waitFor(() => expect(box).toBeEnabled());
        await user.type(box, "сбой сохранения");
        const form = box.closest("form");
        await user.click(
            within(form as HTMLElement).getByRole("button", {
                name: "Отправить",
            }),
        );
        const retry = await screen.findByRole("button", {
            name: "Повторить сохранение вопроса",
        });
        await user.click(retry);
        expect(
            await screen.findByText(
                "Положение найдено в выбранной области.",
            ),
        ).toBeInTheDocument();
        const questions = (
            store.workspace("user-a", "chat-all").messages ?? []
        ).filter((item) => item.kind === "question");
        expect(questions).toHaveLength(1);
    });

    it("на узком экране возвращает фокус на кнопки панелей", async () => {
        const user = userEvent.setup();
        renderAt("/chats/chat-vessels", 800);
        const catalog = await screen.findByRole("button", {
            name: "Документы и история",
        });
        await user.click(catalog);
        await user.click(
            screen.getByRole("button", { name: "Закрыть список" }),
        );
        await waitFor(() => expect(catalog).toHaveFocus());
        const side = screen.getByRole("button", { name: "Боковой чат" });
        await user.click(side);
        await user.click(
            screen.getByRole("button", { name: "К основному чату" }),
        );
        await waitFor(() => expect(side).toHaveFocus());
    });

    it("не имеет критичных нарушений axe в дереве имён", async () => {
        renderAt("/chats/chat-vessels", 1440);
        await screen.findByRole("heading", {
            name: "ИИ-консультант по НСИ",
        });
        const results = await axe.run(document.body, {
            rules: {
                "color-contrast": { enabled: false },
                region: { enabled: false },
            },
        });
        const serious = results.violations.filter(
            (item) =>
                item.impact === "critical" || item.impact === "serious",
        );
        expect(serious.map((item) => item.id)).toEqual([]);
    });
});
