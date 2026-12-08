"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.hyphenateTag = void 0;
exports.hyphenateAttr = hyphenateAttr;
exports.normalizeAttributeValue = normalizeAttributeValue;
exports.getElementTagOffsets = getElementTagOffsets;
exports.getWrittenTagOffsets = getWrittenTagOffsets;
exports.getStartEnd = getStartEnd;
exports.getNodeText = getNodeText;
const shared_1 = require("@vue/shared");
var shared_2 = require("@vue/shared");
Object.defineProperty(exports, "hyphenateTag", { enumerable: true, get: function () { return shared_2.hyphenate; } });
function hyphenateAttr(str) {
    let hyphencase = (0, shared_1.hyphenate)(str);
    // fix https://github.com/vuejs/core/issues/8811
    if (str.length && str[0] !== str[0].toLowerCase()) {
        hyphencase = '-' + hyphencase;
    }
    return hyphencase;
}
function normalizeAttributeValue(node) {
    const { source, start } = node.loc;
    if ((source.startsWith('"') && source.endsWith('"'))
        || (source.startsWith("'") && source.endsWith("'"))) {
        return [source.slice(1, -1), start.offset + 1];
    }
    return [source, start.offset];
}
/**
 * The offsets in the content of `template` of the tag of `node` where the source writes it: of its start tag, and of
 * its end tag if it has one. None when the source does not write the tag, as the `div` that Pug adds to `.foo`.
 */
function getElementTagOffsets(node, template) {
    const startTagOffset = template.content.indexOf(node.tag, node.loc.start.offset);
    if (startTagOffset < 0) {
        return [];
    }
    if (!node.isSelfClosing && template.lang === 'html') {
        const endTagOffset = node.loc.start.offset + node.loc.source.lastIndexOf(node.tag);
        if (endTagOffset > startTagOffset) {
            return [startTagOffset, endTagOffset];
        }
    }
    return [startTagOffset];
}
/**
 * The offsets of the tag of `node`, an element whose tag the source always writes: a component, a `<template>` or a
 * `<slot>`. Throws when the source does not write it.
 */
function getWrittenTagOffsets(node, template) {
    const offsets = getElementTagOffsets(node, template);
    if (!offsets.length) {
        throw new Error(`The template does not write the tag '${node.tag}' of the element at ${node.loc.start.offset}.`);
    }
    return offsets;
}
function getStartEnd(ts, node, ast) {
    return {
        node,
        start: ts.getTokenPosOfNode(node, ast),
        end: node.end,
    };
}
function getNodeText(ts, node, ast) {
    const { start, end } = getStartEnd(ts, node, ast);
    return ast.text.slice(start, end);
}
//# sourceMappingURL=shared.js.map