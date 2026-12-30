import os
from bw.config import Config
from bw.language import LanguageSettings
from bw.rewriters import (
    ComplexDestructuringRewriter,
    DocStringToCommentRewriter,
    FStringJoinRewriter,
    ComprehensionRewriter, GeneratorRewriter,
    IgnoredAssignRewriter,
    InferredAnnAssignRewriter,
    LoopElseRewriter,
    PrintBoolRewriter,
    PythonMainRewriter,
    UnpackScopeRewriter,
    WithToBlockTransformer,
)
from typing import Mapping

from .inference import infer_kotlin_types
from .rewriters import (
    KotlinPrintRewriter,
    KotlinBitOpRewriter,
    KotlinStringJoinRewriter,
    KotlinSplitRewriter,
    KotlinExtendRewriter,
)
from .transpiler import KotlinTranspiler


def settings(
        config: Config | None = None,
        env: Mapping[str, str] = os.environ,
) -> LanguageSettings:
    # Build transpiler first to access its properties
    transpiler_inst = KotlinTranspiler()

    # -------------------------------------------------------------------------
    # MARKL️ REWRITERS (Declarative Pipeline)
    # -------------------------------------------------------------------------

    # 1. Standard structural rewriters (pre-inference)
    rewriters = (
        ComplexDestructuringRewriter(transpiler_inst),
        ComprehensionRewriter(transpiler_inst), GeneratorRewriter(transpiler_inst),
        PythonMainRewriter(transpiler_inst),
        FStringJoinRewriter(transpiler_inst),
        DocStringToCommentRewriter(transpiler_inst),
        WithToBlockTransformer(transpiler_inst),
        IgnoredAssignRewriter(transpiler_inst),
        KotlinBitOpRewriter(),
        KotlinStringJoinRewriter(transpiler_inst),
        KotlinSplitRewriter(),
        KotlinExtendRewriter(transpiler_inst),
    )

    # 2. Finalization rewriters (post-inference)
    post_rewriters = (
        PrintBoolRewriter(transpiler_inst),
        # Kotlin doesn't need StrStrRewriter
        UnpackScopeRewriter(transpiler_inst),
        LoopElseRewriter(transpiler_inst),
        InferredAnnAssignRewriter(transpiler_inst),
        KotlinPrintRewriter(transpiler_inst),
    )

    return LanguageSettings(
        transpiler=transpiler_inst,
        ext=".kt",
        display_name="Kotlin",
        formatter=(
            "jgo",
            "--log-level=DEBUG",
            "--add-opens",
            "java.base/java.lang=ALL-UNNAMED",
            "com.pinterest.ktlint:ktlint-cli",
            "--reporter=plain",
            "--format",
        ),
        rewriters=rewriters,
        transformers=(infer_kotlin_types,),
        post_rewriters=post_rewriters,
        linter=(
            "jgo",
            "--log-level=DEBUG",
            "--add-opens",
            "java.base/java.lang=ALL-UNNAMED",
            "com.pinterest.ktlint:ktlint-cli",
            "--reporter=plain",
        ),
        indent="    ",
    )
