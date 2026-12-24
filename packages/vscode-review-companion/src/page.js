"use strict";

// FR-5: the page tab's own document is a frame around the Studio page and
// nothing else. Its content security policy allows that one origin as a
// frame source and inline style for the frame's size.

/** @param {string} text */
function escapeAttribute(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

/**
 * @param {string} url the page URL, built from the checked setting and the checked key
 * @returns {string}
 */
function pageHtml(url) {
  const origin = new URL(url).origin;
  const csp = `default-src 'none'; frame-src ${origin}; style-src 'unsafe-inline'`;
  return [
    "<!DOCTYPE html>",
    '<html lang="en">',
    "<head>",
    '<meta charset="utf-8">',
    `<meta http-equiv="Content-Security-Policy" content="${escapeAttribute(csp)}">`,
    "<style>html,body{margin:0;padding:0;height:100%;overflow:hidden}iframe{border:0;width:100%;height:100%;display:block}</style>",
    "</head>",
    "<body>",
    `<iframe src="${escapeAttribute(url)}" title="CCT review page"></iframe>`,
    "</body>",
    "</html>",
  ].join("\n");
}

module.exports = { pageHtml };
