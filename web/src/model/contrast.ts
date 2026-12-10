export function contrastRatio(foreground: string, background: string): number {
    const light = Math.max(luminance(foreground), luminance(background));
    const dark = Math.min(luminance(foreground), luminance(background));
    return (light + 0.05) / (dark + 0.05);
}

function luminance(hex: string): number {
    const value = Number.parseInt(hex.slice(1), 16);
    const red = channel((value >> 16) & 255);
    const green = channel((value >> 8) & 255);
    const blue = channel(value & 255);
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function channel(component: number): number {
    const scaled = component / 255;
    if (scaled <= 0.03928) {
        return scaled / 12.92;
    }
    return ((scaled + 0.055) / 1.055) ** 2.4;
}
