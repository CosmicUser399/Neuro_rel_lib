import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import { createHttpClient } from "./api/client";
import { mockFlags } from "./mocks/flags";
import { SessionProvider } from "./state/session";
import { Shell } from "./view/Shell";
import "./styles.css";

async function boot(): Promise<void> {
    const params = new URLSearchParams(window.location.search);
    if (params.get("catalog") === "empty") {
        mockFlags.emptyCatalog = true;
    }
    if (params.get("catalog") === "fail") {
        // Два раза: в разработке эффект загрузки вызывается дважды.
        mockFlags.failCatalogTimes = 2;
    }
    const useMocks = import.meta.env.VITE_USE_MOCKS !== "false";
    if (useMocks) {
        const mocks = await import("./mocks/browser");
        await mocks.startMocks();
    }
    const userId =
        params.get("user") || import.meta.env.VITE_USER_ID || "user-a";
    const client = createHttpClient(userId);
    const root = document.getElementById("root");
    if (!root) {
        return;
    }
    createRoot(root).render(
        <StrictMode>
            <BrowserRouter>
                <Routes>
                    <Route
                        path="*"
                        element={
                            <SessionProvider client={client} userId={userId}>
                                <Shell />
                            </SessionProvider>
                        }
                    />
                </Routes>
            </BrowserRouter>
        </StrictMode>,
    );
}

void boot();
