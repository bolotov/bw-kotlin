import ast

from bw.ast_helpers import recursive_expand, recursive_to_tuple
from bw.clike import CommonTranspiler
from bw.uninferable import resolve_type_str


def typename_from_annotation(
    transpiler: CommonTranspiler,
    node: ast.AST,
    attr: str = "annotation",
) -> str | None:
    # THIS was extracted here to avoid circular import problem
    # THS is used in both transpiler.py and plugins.py
    annotation_node = getattr(node, attr, None)

    if isinstance(annotation_node, ast.Subscript):
        if getattr(annotation_node.value, "id", None) == "Callable":
            raw_slice = annotation_node.slice

            expanded = recursive_expand(raw_slice)
            structure = recursive_to_tuple(expanded)

            if isinstance(structure, tuple) and len(structure) == 2:
                params, ret_type = structure
                # Ensure params is iterable
                # (for Callable[[int], str] -> (['int'], 'str'))
                args = (
                    ", ".join(transpiler._map_types(params))
                    if isinstance(params, (list, tuple))
                    else str(params)
                )
                return f"({args}) -> {transpiler._map_type(ret_type)}"

            return str(structure)

    return resolve_type_str(
        transpiler.typename_from_annotation(node, attr)
    )
