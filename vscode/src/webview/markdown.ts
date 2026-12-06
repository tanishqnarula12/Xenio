// The panel's Markdown: markdown-it with raw HTML off (a model's answer can never inject markup into the panel),
// links shown but opened by VS Code, code blocks kept as text.
import MarkdownIt from "markdown-it";

const md = new MarkdownIt({ html: false, linkify: true, breaks: false, typographer: false });
(window as any).xenioMarkdown = (text: string) => md.render(String(text ?? ""));
