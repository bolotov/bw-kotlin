import ast

from bw.inference import (
    InferTypesTransformer,
    LanguageInferenceBase,
    get_type_info,
)
from bw.transpiler_base import TranspilerBase
from .type_maps import TYPE_MAP, CONTAINER_TYPE_MAP, WIDTH_RANK


class KotlinInference(LanguageInferenceBase):
    TYPE_MAP = TYPE_MAP
    CONTAINER_TYPE_MAP = CONTAINER_TYPE_MAP
    WIDTH_RANK = WIDTH_RANK
    REVERSE_TYPE_MAP = {v: k for k, v in TYPE_MAP.items()}


def get_inferred_kotlin_type(node: ast.AST) -> str | None:
    return KotlinInference.get_inferred_language_type(node)


class InferKotlinTypesTransformer(InferTypesTransformer):
    """Implements kotlin type inference logic as opposed to python type
    inference logic
    """

    def handle_overflow(
        self, op: ast.operator, left_id: str, right_id: str
    ) -> str:
        """Applying Kotlin's widening rules"""

        def widen(kotlin_id: str) -> str:
            if kotlin_id in {"Byte", "Short"}:
                return "Int"
            if kotlin_id in {"UByte", "UShort"}:
                return "UInt"
            return kotlin_id

        left_kotlin_id = widen(left_id)
        right_kotlin_id = widen(right_id)

        left_kotlin_rank = KotlinInference.WIDTH_RANK.get(left_kotlin_id, -1)
        right_kotlin_rank = KotlinInference.WIDTH_RANK.get(right_kotlin_id, -1)

        if left_kotlin_rank >= right_kotlin_rank:
            return left_kotlin_id
        else:
            return right_kotlin_id

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)

        left, _ = get_type_info(node.left)
        right, _ = get_type_info(node.right)

        # Map to language specific types
        left_lang = KotlinInference.map_type(left) if left else None
        right_lang = KotlinInference.map_type(right) if right else None

        # --- keep original explicit logic (best for type checkers) ---

        if left_lang is None and right_lang is None:
            return node

        if left_lang is None and right_lang is not None:
            self.meta(node).result_type = right_lang
            return node

        if right_lang is None and left_lang is not None:
            self.meta(node).result_type = left_lang
            return node

        # both exist
        if left_lang is not None and right_lang is not None:
            handled = self.handle_overflow(node.op, left_lang, right_lang)
            self.meta(node).result_type = handled
            return node

        return node  # defensive fallback (silences checker)


def infer_kotlin_types(
    node: ast.AST, transpiler: TranspilerBase | None = None
) -> ast.AST:
    visitor = InferKotlinTypesTransformer(transpiler)
    visitor.visit(node)
    return node
