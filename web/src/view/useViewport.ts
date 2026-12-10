import { useEffect, useState } from "react";

export type Viewport = "wide" | "medium" | "narrow";

export const WIDE = 1200;
export const MEDIUM = 900;

export function viewportOf(width: number): Viewport {
    if (width >= WIDE) {
        return "wide";
    }
    if (width >= MEDIUM) {
        return "medium";
    }
    return "narrow";
}

export function useViewport(): Viewport {
    const [width, setWidth] = useState(() => window.innerWidth);
    useEffect(() => {
        const onResize = (): void => setWidth(window.innerWidth);
        window.addEventListener("resize", onResize);
        return () => window.removeEventListener("resize", onResize);
    }, []);
    return viewportOf(width);
}
