"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.generatePropertyAccess = generatePropertyAccess;
const language_core_1 = require("@volar/language-core");
const utils_1 = require("../utils");
const stringLiteralKey_1 = require("../utils/stringLiteralKey");
const interpolation_1 = require("./interpolation");
function* generatePropertyAccess(options, ctx, code, offset, features) {
    if (code.startsWith('[') && code.endsWith(']')) {
        yield* (0, interpolation_1.generateInterpolation)(options, ctx, options.template, features, code, offset);
    }
    else if (utils_1.identifierRE.test(code)) {
        // the dot makes TypeScript check that the name exists; the source writes a name, not a property access, so
        // the error about how a property from an index signature must be accessed (TS4111) is not about the source
        yield `.`;
        yield [code, 'template', offset, {
                ...features,
                verification: features.verification && {
                    shouldReport: (source, errorCode) => String(errorCode) !== '4111' && (0, language_core_1.shouldReportDiagnostics)(features, source, errorCode),
                },
            }];
    }
    else {
        yield `[`;
        yield* (0, stringLiteralKey_1.generateStringLiteralKey)(code, offset, features);
        yield `]`;
    }
}
//# sourceMappingURL=propertyAccess.js.map