import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

import { hasDerivedMarkup } from "../model/text";

export function MarkdownText({
    text,
    onJump,
}: {
    text: string;
    onJump?: (messageId: string) => void;
}) {
    const derived = hasDerivedMarkup(text);
    return (
        <div className="prose">
            <ReactMarkdown
                remarkPlugins={[remarkGfm, remarkMath]}
                rehypePlugins={[[rehypeKatex, { throwOnError: false }]]}
                components={{
                    a: ({ href, children }) => {
                        if (href?.startsWith("#m-") && onJump) {
                            const id = href.slice(3);
                            return (
                                <a
                                    href={href}
                                    onClick={(event) => {
                                        event.preventDefault();
                                        onJump(id);
                                    }}
                                >
                                    {children}
                                </a>
                            );
                        }
                        const safe =
                            href?.startsWith("https://") ||
                            href?.startsWith("http://");
                        if (!safe) {
                            return <span>{children}</span>;
                        }
                        return (
                            <a href={href} rel="noreferrer">
                                {children}
                            </a>
                        );
                    },
                }}
            >
                {text}
            </ReactMarkdown>
            {derived ? (
                <p className="note">
                    Производный текст, объект не проверен
                </p>
            ) : null}
        </div>
    );
}
