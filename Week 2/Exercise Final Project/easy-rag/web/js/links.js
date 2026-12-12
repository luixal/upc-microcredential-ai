/**
 * Safe links to the documents served under /static.
 *
 * The server always builds those URLs, but only paths that start with /static/
 * are turned into anchors, so a document title or an unexpected URL can never
 * make the page navigate somewhere else. Everything is rendered with
 * textContent.
 */
const uiLinks = (() => {
  function isStatic(url) {
    return typeof url === "string" && url.startsWith("/static/");
  }

  /**
   * A link to `url` labelled `text`, or a plain span when `url` is not a
   * /static path. New tab, no opener.
   */
  function create(url, text, className) {
    if (!isStatic(url)) {
      const span = document.createElement("span");
      span.className = className;
      span.textContent = text;
      return span;
    }

    const link = document.createElement("a");
    link.className = className;
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = text;
    return link;
  }

  return { isStatic, create };
})();
