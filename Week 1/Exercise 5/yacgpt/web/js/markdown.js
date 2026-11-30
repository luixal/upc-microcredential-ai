/**
 * Minimal, dependency-free Markdown renderer for assistant replies.
 *
 * The source is always escaped before any markup is generated, so raw HTML
 * coming from the model is shown as text. Links are limited to http(s)/mailto.
 */
const renderMarkdown = (() => {
  function escapeHtml(value) {
    return value
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(value) {
    const raw = value.replace(/&amp;/g, "&");
    try {
      const url = new URL(raw, window.location.origin);
      if (["http:", "https:", "mailto:"].includes(url.protocol)) {
        return escapeHtml(raw);
      }
    } catch {
      // Invalid URL: leave the label as plain text.
    }
    return null;
  }

  function renderCodeBlock(code, language) {
    const label = language ? escapeHtml(language) : "text";
    return (
      `<div class="code-block">` +
      `<div class="code-block__header"><span>${label}</span>` +
      `<button type="button" class="code-block__copy">Copy</button></div>` +
      `<pre><code>${escapeHtml(code)}</code></pre>` +
      `</div>`
    );
  }

  function inlineMarkdown(text) {
    let value = escapeHtml(text);
    const tokens = [];
    const token = (html) => {
      const index = tokens.push(html) - 1;
      return `\u0000${index}\u0000`;
    };

    value = value.replace(
      /`([^`\n]+)`/g,
      (_, code) => token(`<code>${code}</code>`),
    );

    value = value.replace(
      /\[([^\]\n]+)\]\(([^)\s]+)\)/g,
      (match, label, url) => {
        const href = safeUrl(url);
        if (href === null) {
          return label;
        }
        return token(
          `<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`,
        );
      },
    );

    value = value
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/__([^_\n]+)__/g, "<strong>$1</strong>")
      .replace(/~~([^~\n]+)~~/g, "<del>$1</del>")
      .replace(/(?<![\w*])\*([^*\n]+)\*(?![\w*])/g, "<em>$1</em>")
      .replace(/(?<![\w_])_([^_\n]+)_(?![\w_])/g, "<em>$1</em>");

    return value.replace(
      /\u0000(\d+)\u0000/g,
      (_, index) => tokens[Number(index)],
    );
  }

  function splitTableRow(line) {
    return line
      .trim()
      .replace(/^\|/, "")
      .replace(/\|$/, "")
      .split("|")
      .map((cell) => cell.trim());
  }

  function isTableSeparator(line) {
    const cells = splitTableRow(line);
    return cells.length > 0 && cells.every((cell) => /^:?-{2,}:?$/.test(cell));
  }

  function render(source) {
    const lines = String(source ?? "")
      .replace(/\r\n?/g, "\n")
      .split("\n");
    const html = [];
    let index = 0;

    while (index < lines.length) {
      const line = lines[index];

      if (!line.trim()) {
        index += 1;
        continue;
      }

      const fence = line.match(/^(```+|~~~+)\s*([\w+#.-]*)\s*$/);
      if (fence) {
        const marker = fence[1][0].repeat(3);
        const language = fence[2] || "";
        index += 1;
        const code = [];
        while (
          index < lines.length &&
          !lines[index].trimStart().startsWith(marker)
        ) {
          code.push(lines[index]);
          index += 1;
        }
        if (index < lines.length) {
          index += 1;
        }
        html.push(renderCodeBlock(code.join("\n"), language));
        continue;
      }

      const heading = line.match(/^(#{1,6})\s+(.*)$/);
      if (heading) {
        const level = heading[1].length;
        html.push(
          `<h${level}>${inlineMarkdown(heading[2].trim())}</h${level}>`,
        );
        index += 1;
        continue;
      }

      if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(line.trim())) {
        html.push("<hr />");
        index += 1;
        continue;
      }

      if (/^>\s?/.test(line)) {
        const quote = [];
        while (index < lines.length && /^>\s?/.test(lines[index])) {
          quote.push(lines[index].replace(/^>\s?/, ""));
          index += 1;
        }
        html.push(`<blockquote>${render(quote.join("\n"))}</blockquote>`);
        continue;
      }

      if (
        line.includes("|") &&
        index + 1 < lines.length &&
        isTableSeparator(lines[index + 1])
      ) {
        const headers = splitTableRow(line);
        index += 2;
        const rows = [];
        while (
          index < lines.length &&
          lines[index].trim() &&
          lines[index].includes("|")
        ) {
          rows.push(splitTableRow(lines[index]));
          index += 1;
        }
        const head = headers
          .map((cell) => `<th>${inlineMarkdown(cell)}</th>`)
          .join("");
        const body = rows
          .map(
            (row) =>
              `<tr>${row
                .map((cell) => `<td>${inlineMarkdown(cell)}</td>`)
                .join("")}</tr>`,
          )
          .join("");
        html.push(
          `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`,
        );
        continue;
      }

      const unordered = line.match(/^\s{0,6}[-*+]\s+(.*)$/);
      const ordered = line.match(/^\s{0,6}\d+[.)]\s+(.*)$/);
      if (unordered || ordered) {
        const orderedList = Boolean(ordered);
        const items = [];
        while (index < lines.length) {
          const match = orderedList
            ? lines[index].match(/^\s{0,6}\d+[.)]\s+(.*)$/)
            : lines[index].match(/^\s{0,6}[-*+]\s+(.*)$/);
          if (!match) {
            break;
          }
          items.push(`<li>${inlineMarkdown(match[1])}</li>`);
          index += 1;
        }
        const tag = orderedList ? "ol" : "ul";
        html.push(`<${tag}>${items.join("")}</${tag}>`);
        continue;
      }

      const paragraph = [];
      while (index < lines.length && lines[index].trim()) {
        const current = lines[index];
        if (
          /^(#{1,6})\s+/.test(current) ||
          /^>\s?/.test(current) ||
          /^\s{0,6}([-*+]|\d+[.)])\s+/.test(current) ||
          /^(```+|~~~+)/.test(current) ||
          /^(?:-{3,}|\*{3,}|_{3,})$/.test(current.trim()) ||
          (current.includes("|") &&
            index + 1 < lines.length &&
            isTableSeparator(lines[index + 1]))
        ) {
          break;
        }
        paragraph.push(current);
        index += 1;
      }

      if (paragraph.length === 0) {
        // Defensive: always make progress on an unrecognised line.
        paragraph.push(line);
        index += 1;
      }

      html.push(
        `<p>${inlineMarkdown(paragraph.join("\n")).replace(/\n/g, "<br />")}</p>`,
      );
    }

    return html.join("");
  }

  return render;
})();