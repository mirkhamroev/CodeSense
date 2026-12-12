import { marked } from "marked";
import DOMPurify from "dompurify";

export function renderModelMarkdown(container, markdown) {
  const html = marked.parse(markdown || "");
  const content = DOMPurify.sanitize(html, {
    RETURN_DOM_FRAGMENT: true,
    ALLOWED_TAGS: [
      "p", "h1", "h2", "h3", "h4", "h5", "h6", "strong", "em", "del",
      "ul", "ol", "li", "pre", "code", "blockquote", "br", "hr", "a",
      "table", "thead", "tbody", "tr", "th", "td",
    ],
    ALLOWED_ATTR: ["href", "title", "start"],
    ALLOW_DATA_ATTR: false,
  });
  container.replaceChildren(content);
}
