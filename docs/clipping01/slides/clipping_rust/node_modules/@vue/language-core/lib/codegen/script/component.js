"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.generateComponent = generateComponent;
const codeFeatures_1 = require("../codeFeatures");
const names_1 = require("../names");
const utils_1 = require("../utils");
const merge_1 = require("../utils/merge");
function* generateComponent(options, ctx, scriptSetup, scriptSetupRanges) {
    yield `(await import('${options.vueCompilerOptions.lib}')).defineComponent({${utils_1.newLine}`;
    if (scriptSetupRanges.defineExpose) {
        yield `setup: () => ${names_1.names.exposed},${utils_1.newLine}`;
    }
    const emitOptionCodes = [...generateEmitsOption(options, scriptSetupRanges)];
    yield* emitOptionCodes;
    yield* generatePropsOption(options, ctx, scriptSetup, scriptSetupRanges, !!emitOptionCodes.length);
    if (options.vueCompilerOptions.target >= 3.5
        && options.vueCompilerOptions.inferComponentDollarRefs
        && options.templateAndStyleTypes.has(names_1.names.TemplateRefs)) {
        yield `__typeRefs: ${(0, utils_1.asType)((0, utils_1.typeAliasRef)(names_1.names.TemplateRefs, options.scriptLang), options.scriptLang)},${utils_1.newLine}`;
    }
    if (options.vueCompilerOptions.target >= 3.5
        && options.vueCompilerOptions.inferComponentDollarEl
        && options.templateAndStyleTypes.has(names_1.names.RootEl)) {
        yield `__typeEl: ${(0, utils_1.asType)((0, utils_1.typeAliasRef)(names_1.names.RootEl, options.scriptLang), options.scriptLang)},${utils_1.newLine}`;
    }
    yield `})`;
}
function* generateEmitsOption(options, scriptSetupRanges) {
    const typeCodes = options.vueCompilerOptions.target >= 3.5
        && !scriptSetupRanges.defineEmits?.arg
        && !scriptSetupRanges.defineEmits?.hasUnionTypeArg
        ? [...generateTypeEmitsOption(options, scriptSetupRanges)]
        : [];
    const runtimeCodes = !typeCodes.length
        ? [...generateRuntimeEmitsOption(options, scriptSetupRanges)]
        : [];
    if (typeCodes.length) {
        yield `__typeEmits: ${(0, utils_1.asType)(typeCodes.join(` & `), options.scriptLang)},${utils_1.newLine}`;
    }
    else if (runtimeCodes.length) {
        yield `emits: `;
        yield* (0, merge_1.generateSpreadMerge)(...runtimeCodes);
        yield `,${utils_1.newLine}`;
    }
}
function* generateTypeEmitsOption(options, scriptSetupRanges) {
    if (scriptSetupRanges.defineModel.length) {
        yield (0, utils_1.typeAliasRef)(names_1.names.ModelEmit, options.scriptLang);
    }
    if (scriptSetupRanges.defineEmits?.typeArg) {
        yield names_1.names.Emit;
    }
}
function* generateRuntimeEmitsOption(options, scriptSetupRanges) {
    if (scriptSetupRanges.defineModel.length) {
        yield (0, utils_1.asType)(`${names_1.names.NormalizeEmits}<typeof ${names_1.names.modelEmit}>`, options.scriptLang);
    }
    if (scriptSetupRanges.defineEmits) {
        yield (0, utils_1.asType)(`${names_1.names.NormalizeEmits}<typeof ${scriptSetupRanges.defineEmits.name ?? names_1.names.emit}>`, options.scriptLang);
    }
}
function* generatePropsOption(options, ctx, scriptSetup, scriptSetupRanges, hasEmitsOption) {
    const typeCodes = options.vueCompilerOptions.target >= 3.5 && !scriptSetupRanges.defineProps?.arg
        ? [...generateTypePropsOption(options, ctx, hasEmitsOption)]
        : [];
    // the instance type of a component gives the props that have defaults through the runtime option, also next to
    // `__typeProps`
    const runtimeCodes = ctx.propDefaults || !typeCodes.length
        ? [...generateRuntimePropsOption(options, ctx, scriptSetup, scriptSetupRanges, hasEmitsOption, !!typeCodes.length)]
        : [];
    if (typeCodes.length) {
        yield `__typeProps: `;
        yield* (0, merge_1.generateSpreadMerge)(...typeCodes);
        yield `,${utils_1.newLine}`;
    }
    if (runtimeCodes.length) {
        yield `props: `;
        yield* (0, merge_1.generateSpreadMerge)(...runtimeCodes);
        yield `,${utils_1.newLine}`;
    }
}
function* generateTypePropsOption(options, ctx, hasEmitsOption) {
    if (options.templateAndStyleTypes.has(names_1.names.InheritedAttrs)) {
        yield (0, utils_1.asType)(getInheritedAttrsType(options, ctx, hasEmitsOption), options.scriptLang);
    }
    if (ctx.generatedTypes.has(names_1.names.PublicProps)) {
        yield (0, utils_1.asType)((0, utils_1.typeAliasRef)(names_1.names.PublicProps, options.scriptLang), options.scriptLang);
    }
}
function* generateRuntimePropsOption(options, ctx, scriptSetup, scriptSetupRanges, hasEmitsOption, hasTypeProps) {
    if (!hasTypeProps && options.templateAndStyleTypes.has(names_1.names.InheritedAttrs)) {
        const attrsType = getInheritedAttrsType(options, ctx, hasEmitsOption);
        const propsType = ctx.localTypes.TypePropsToOption(`${names_1.names.PickNotAny}<${ctx.localTypes.OmitIndexSignature(attrsType)}, {}>`);
        yield (0, utils_1.asType)(propsType, options.scriptLang);
    }
    // a runtime `defineProps` argument alone types the props of a 3.6 component, but not its models
    if (!hasTypeProps
        && ctx.generatedTypes.has(names_1.names.PublicProps)
        && (options.vueCompilerOptions.target < 3.6
            || (scriptSetupRanges.defineModel.length && scriptSetupRanges.defineProps?.arg))) {
        yield (0, utils_1.asType)(ctx.localTypes.TypePropsToOption((0, utils_1.typeAliasRef)(names_1.names.PublicProps, options.scriptLang)), options.scriptLang);
    }
    if (scriptSetupRanges.defineProps?.arg) {
        const { arg } = scriptSetupRanges.defineProps;
        yield* (0, utils_1.generateSfcBlockSection)(scriptSetup, arg.start, arg.end, codeFeatures_1.codeFeatures.navigation);
    }
    // last, so that a prop with a default takes its option from it
    if (ctx.propDefaults) {
        const { props, defaults } = ctx.propDefaults;
        yield (0, utils_1.asType)(ctx.localTypes.WithDefaults(props.join(' & '), defaults.join(' & ')), options.scriptLang);
    }
}
// A declared prop or emit is not an attribute. Merged into the props option next to the declared props, an
// optional attribute of the same name would otherwise widen the declared prop into a union of both types.
function getInheritedAttrsType(options, ctx, hasEmitsOption) {
    const inheritedAttrs = (0, utils_1.typeAliasRef)(names_1.names.InheritedAttrs, options.scriptLang);
    const declared = [
        ...hasEmitsOption ? [names_1.names.EmitProps] : [],
        ...ctx.generatedTypes.has(names_1.names.PublicProps) ? [names_1.names.PublicProps] : [],
    ].map(name => `keyof ${(0, utils_1.typeAliasRef)(name, options.scriptLang)}`);
    return declared.length
        ? `Omit<${inheritedAttrs}, ${declared.join(` | `)}>`
        : inheritedAttrs;
}
//# sourceMappingURL=component.js.map