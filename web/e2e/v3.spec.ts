import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

test.describe.configure({ mode: "serial" });

const GQ01 =
    "Какой порог виброскорости задаёт пункт 5.4.2 " +
    "ГОСТ Р СИНТ-01 в редакции V1 и какой срок " +
    "регистрации объекта задаёт пункт 2 статьи 16 " +
    "СИНТ-ФЗ-02? Какой коэффициент усталости " +
    "композитных лопаток требует СИНТ-ФЗ-02?";

test.beforeEach(async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    await page.getByRole("button", { name: "Создать новый чат" }).click();
    await expect(
        page.getByRole("button", { name: "Новый чат открыт" }),
    ).toBeVisible();
    await expect(
        page.getByRole("checkbox", { name: /ГОСТ Р СИНТ-01/ }),
    ).toBeVisible();
});

test("E2E-MAIN восстанавливает диалог двух документов", async ({
    page,
}) => {
    await selectDocuments(page, [/ГОСТ Р СИНТ-01/, /СИНТ-ФЗ-02/]);
    await ask(page, GQ01);
    await expect(page.getByRole("heading", { name: "Чего не хватает" }))
        .toBeVisible();
    await expect(
        page.getByRole("button", { name: /ГОСТ Р СИНТ-01/ }).first(),
    ).toBeVisible();
    await ask(page, "а в редакции V0?");
    await expect(page.getByText(/Понял вопрос как:/)).toBeVisible();
    await page
        .getByRole("main", { name: "Основной чат" })
        .getByRole("button", { name: /пункт 5\.4\.2/ })
        .first()
        .click({ position: { x: 8, y: 8 } });
    const source = page.getByRole("dialog");
    await expect(source.getByText(/Локатор:/)).toBeVisible();
    await expect(source.getByText(/Производный текст/)).toBeVisible();
    await page.getByRole("button", { name: "Закрыть" }).click();
    await page.getByRole("button", { name: "Создать резюме чата" }).click();
    await expect(page.getByRole("link", { name: /К сообщению/ }).first())
        .toBeVisible();
    await page.reload();
    const chat = page.getByRole("main", { name: "Основной чат" });
    await expect(chat.getByText(GQ01)).toBeVisible();
    await expect(
        chat.getByText("а в редакции V0?", { exact: true }),
    ).toBeVisible();
    await expect(page.getByRole("heading", { name: "Резюме" })).toBeVisible();
});

test("E2E-UI-01 компоновка и возврат фокуса", async ({ page }) => {
    await expect(
        page.getByRole("heading", { name: "ИИ-консультант по НСИ" }),
    ).toBeVisible();
    await expect(
        page.getByRole("region", { name: "Документы и история" }),
    ).toBeVisible();
    await expect(page.getByRole("main", { name: "Основной чат" }))
        .toBeVisible();
    await expect(
        page.getByRole("complementary", { name: "Боковой чат" }),
    ).toBeVisible();
    await page.setViewportSize({ width: 800, height: 700 });
    const documents = page.getByRole("button", {
        name: "Документы и история",
    });
    await documents.click();
    await page.getByRole("button", { name: "Закрыть список" }).click();
    await expect(documents).toBeFocused();
    await ask(
        page,
        "Что требует пункт 2 статьи 16 СИНТ-ФЗ-02?",
    );
    const log = page.locator("#main-chat .log");
    const parked = await log.evaluate((node) => {
        const room = node.scrollHeight - node.clientHeight;
        const target = Math.min(180, room);
        node.scrollTop = target;
        return node.scrollTop;
    });
    expect(parked).toBeGreaterThan(0);
    const side = page.getByRole("button", { name: "Боковой чат" });
    await side.click();
    await page.getByRole("button", { name: "К основному чату" }).click();
    await expect(side).toBeFocused();
    await expect(log).toHaveJSProperty("scrollTop", parked);
});

test("E2E-UI-02 область запроса следует выбору", async ({ page }) => {
    await selectDocuments(page, [/СИНТ-ФЗ-02/]);
    await ask(page, "Что требует статья 16 СИНТ-ФЗ-02?");
    const first = await scope(page);
    expect(first.ids).toHaveLength(1);
    await selectDocuments(page, [/ГОСТ Р СИНТ-01/, /СИНТ-ФЗ-02/]);
    await ask(page, "Какой порог и какой срок регистрации?");
    const second = await scope(page);
    expect(second.ids).toHaveLength(2);
    expect(second.corpus).toBe(first.corpus);
    await page.getByRole("checkbox", { name: "Все документы" }).click();
    await ask(page, "Какие определения есть в выбранных документах?");
    const third = await scope(page);
    expect(third.ids.length).toBeGreaterThan(2);
    expect(third.corpus).toBe(first.corpus);
    expect(first.ids).not.toEqual(third.ids);
    await page.getByRole("checkbox", { name: "Все документы" }).click();
    await page.getByLabel("Вопрос основного чата").fill("черновик");
    await expect(mainSend(page)).toBeDisabled();
    await page.reload();
    await expect(page.getByLabel("Вопрос основного чата")).toHaveValue(
        "черновик",
    );
    const kept = await scope(page);
    expect(kept.answerIds).toEqual(third.answerIds);
});

test("E2E-UI-03 повтор не создаёт второе сообщение", async ({ page }) => {
    await page.getByLabel("Вопрос основного чата").fill("Короткий вопрос");
    await page.route("**/api/chats/*/messages", async (route) => {
        if (route.request().method() === "POST") {
            await route.abort();
            return;
        }
        await route.continue();
    });
    await mainSend(page).click();
    await page.unroute("**/api/chats/*/messages");
    await page
        .getByRole("button", { name: "Повторить сохранение вопроса" })
        .click();
    await expect(
        page
            .getByRole("main", { name: "Основной чат" })
            .locator("article.message")
            .getByText("Короткий вопрос", { exact: true }),
    ).toBeVisible();
    const body = await workspace(page);
    const questions = body.messages.filter(
        (item) => item.kind === "question",
    );
    expect(questions).toHaveLength(1);
});

test("E2E-UI-04 оглавление, резюме и источник", async ({ page }) => {
    await ask(page, "Первый вопрос про ГОСТ Р СИНТ-01");
    await ask(page, "Второй вопрос про СИНТ-ФЗ-02");
    await ask(page, "Третий вопрос про журнал Ж-16");
    const third = page
        .locator("#main-chat article.message")
        .filter({
            has: page.getByText("Третий вопрос про журнал Ж-16", {
                exact: true,
            }),
        });
    await page.getByRole("button", { name: "К списку вопросов" }).click();
    await page.getByRole("button", { name: /3\. Третий вопрос/ }).click();
    await expect(third).toBeFocused();
    await page.getByRole("button", { name: "Создать резюме чата" }).click();
    await page
        .getByRole("link", { name: "К сообщению 6" })
        .first()
        .click();
    await expect(page.locator("#main-chat article").last()).toBeFocused();
    const source = page
        .locator("#main-chat article")
        .last()
        .getByRole("button");
    await source.first().click({ position: { x: 8, y: 8 } });
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText(/Локатор:/)).toBeVisible();
    await expect(dialog.getByRole("heading", { name: "Фрагмент" }))
        .toBeVisible();
});

test("E2E-UI-05 резюме неизменно, боковой чат предлагает перенос", async ({
    page,
}) => {
    await ask(page, "Что требует пункт 2 статьи 16 СИНТ-ФЗ-02?");
    await page.getByRole("button", { name: "Создать резюме чата" }).click();
    const summary = page.locator("article.summary");
    await expect(summary).toBeVisible();
    const before = await summary.innerText();
    await ask(page, "Что требует статья 14 СИНТ-ФЗ-02?");
    expect(await summary.innerText()).toBe(before);
    await expect(page.getByText(/Составлено до сообщения/)).toBeVisible();
    await page.getByRole("button", { name: "Создать резюме чата" }).click();
    await expect(page.getByRole("heading", { name: "Резюме" })).toHaveCount(2);
    await page.getByLabel("Вопрос бокового чата").fill(
        "какой пункт задаёт новый порог",
    );
    await sideSend(page).click();
    await expect(
        page.getByRole("button", { name: "Перенести в основной чат" }),
    ).toBeVisible();
});

test("E2E-UI-06 удаление и чужой пользователь", async ({ page }) => {
    const held = page.url();
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
        release = resolve;
    });
    let markFetched: () => void = () => undefined;
    const fetched = new Promise<void>((resolve) => {
        markFetched = resolve;
    });
    await page.route("**/api/chats/*/messages", async (route) => {
        if (route.request().method() !== "POST") {
            await route.continue();
            return;
        }
        const response = await route.fetch();
        markFetched();
        await gate;
        await route.fulfill({ response });
    });
    await page.getByLabel("Вопрос основного чата").fill(
        "вопрос во время удаления",
    );
    await mainSend(page).click();
    await fetched;
    await openChatMenu(page).click();
    await page.getByRole("menuitem", { name: "Удалить чат" }).click();
    const removedInFlight = page.waitForResponse(
        (response) =>
            response.request().method() === "DELETE" &&
            response.ok(),
    );
    await page
        .getByRole("dialog")
        .getByRole("button", { name: "Удалить чат" })
        .click();
    await removedInFlight;
    await expect(page).not.toHaveURL(held);
    const delivered = page.waitForResponse(
        (response) =>
            response.request().method() === "POST" &&
            response.url().includes("/messages"),
    );
    release();
    await delivered;
    await page.unroute("**/api/chats/*/messages");
    await page.goto(held, { waitUntil: "domcontentloaded" });
    await expect(page.getByText("Чат не найден")).toBeVisible();
    await page.goto("/");
    await page.getByRole("button", { name: "Создать новый чат" }).click();
    await expect(
        page.getByRole("button", { name: "Новый чат открыт" }),
    ).toBeVisible();
    await openChatMenu(page).click();
    await page.getByRole("menuitem", { name: "Удалить чат" }).click();
    await page.getByRole("button", { name: "Отмена" }).click();
    await expect(openChatMenu(page)).toBeVisible();
    await openChatMenu(page).click();
    await page.getByRole("menuitem", { name: "Удалить чат" }).click();
    const removed = page.url();
    await page.getByRole("button", { name: "Удалить чат" }).click();
    await page.goto(removed);
    await expect(page.getByText("Чат не найден")).toBeVisible();
    await page.goto(`${removed}?user=user-b`);
    await expect(page.getByText("Чат не найден")).toBeVisible();
});

test("E2E-UI-07 сбой, пустой каталог, отказ и клавиатура", async ({
    page,
}) => {
    await page.route("**/api/chats/*/messages", async (route) => {
        if (route.request().method() === "POST") {
            await route.abort();
            return;
        }
        await route.continue();
    });
    await page.getByLabel("Вопрос основного чата").fill("вопрос при сбое");
    await mainSend(page).click();
    await expect(
        page.getByRole("button", {
            name: "Повторить сохранение вопроса",
        }),
    ).toBeVisible();
    await page.unroute("**/api/chats/*/messages");
    await page.route("**/api/workspace**", async (route) => {
        const response = await route.fetch();
        const body = await response.json();
        body.catalog = [];
        await route.fulfill({
            status: 200,
            contentType: "application/json",
            json: body,
        });
    });
    await page.reload();
    await expect(page.getByText("Нет доступных документов")).toBeVisible();
    await page.unroute("**/api/workspace**");
    await page.reload();
    await ask(
        page,
        "Какой ресурс подшипника качения в часах задаёт ГОСТ Р СИНТ-01?",
    );
    await expect(page.getByText("Отказ")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Чего не хватает" }))
        .toBeVisible();
    const critical = (
        await new AxeBuilder({ page }).analyze()
    ).violations.filter((item) => item.impact === "critical");
    expect(critical).toEqual([]);
    await page.keyboard.press("Tab");
    await expect(page.locator(":focus")).toBeVisible();
});

async function selectDocuments(page: Page, names: RegExp[]): Promise<void> {
    const all = page.getByRole("checkbox", { name: "Все документы" });
    if ((await all.getAttribute("aria-checked")) === "true") {
        await all.click();
        await expect(all).toHaveAttribute("aria-checked", "false");
    }
    const boxes = page.locator(".catalog input[type='checkbox']");
    const count = await boxes.count();
    for (let index = 0; index < count; index += 1) {
        const box = boxes.nth(index);
        const label = await box.locator("xpath=..").innerText();
        const wanted = names.some((name) => name.test(label));
        if ((await box.isChecked()) === wanted) {
            continue;
        }
        await box.click();
        if (wanted) {
            await expect(box).toBeChecked();
        } else {
            await expect(box).not.toBeChecked();
        }
    }
}

function openChatMenu(page: Page) {
    return page
        .locator(".history-row")
        .filter({ has: page.locator("[aria-current='true']") })
        .getByRole("button", { name: /Действия чата/ });
}

function mainSend(page: Page) {
    return page
        .getByRole("main", { name: "Основной чат" })
        .getByRole("button", { name: "Отправить" });
}

function sideSend(page: Page) {
    return page
        .getByRole("complementary", { name: "Боковой чат" })
        .getByRole("button", { name: "Отправить" });
}

async function ask(page: Page, text: string): Promise<void> {
    const chat = page.getByRole("main", { name: "Основной чат" });
    const box = page.getByLabel("Вопрос основного чата");
    await expect(box).toBeEnabled({ timeout: 30_000 });
    await box.fill(text);
    await expect(mainSend(page)).toBeEnabled();
    await mainSend(page).click();
    await expect
        .poll(
            async () => {
                const body = await workspace(page);
                return body.messages.some(
                    (item) =>
                        item.kind === "answer" &&
                        item.status !== "pending" &&
                        body.messages.some(
                            (question) =>
                                question.kind === "question" &&
                                question.text === text &&
                                question.message_id === item.reply_to,
                        ),
                );
            },
            { timeout: 30_000 },
        )
        .toBe(true);
    await expect(
        chat.locator("article.message").getByText(text, { exact: true }),
    ).toBeVisible();
}

async function workspace(page: Page): Promise<{
    messages: {
        kind: string;
        message_id: string;
        text?: string;
        status?: string;
        reply_to?: string;
        query_scope?: Scope;
    }[];
    corpus_snapshot_id: string;
}> {
    const chatId = page.url().split("/chats/")[1]?.split("?")[0];
    const response = await page.request.get(
        `/api/workspace?chat_id=${chatId}`,
        { headers: { "X-User-Id": "user-a" } },
    );
    return response.json();
}

interface Scope {
    admitted_document_ids: string[];
    corpus_snapshot_id: string;
}

async function scope(page: Page): Promise<{
    ids: string[];
    corpus: string;
    answerIds: string[];
}> {
    const body = await workspace(page);
    const answers = body.messages.filter((item) => item.kind === "answer");
    const current = answers.at(-1)?.query_scope;
    if (!current) {
        throw new Error("у ответа нет query_scope");
    }
    return {
        ids: current.admitted_document_ids,
        corpus: current.corpus_snapshot_id,
        answerIds: answers.map((item) => item.message_id),
    };
}
