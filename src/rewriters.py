import ast

from bw.ast_utils import get_id
from bw.ast_helpers import create_ast_block, get_scopes
from bw.ast_predicates import is_list


class KotlinPrintRewriter(ast.NodeTransformer):
    def __init__(self, transpiler):
        super().__init__()
        self.transpiler = transpiler
        self._temp = 0

    def _get_temp(self) -> str:
        self._temp += 1
        return f"__tmp{self._temp}"

    def visit_Call(self, node: ast.Call) -> ast.Call | ast.AST:
        fname = self.visit(node.func)

        if (
            get_id(fname) == "print"
            and len(node.args) == 1
            and not (
                isinstance(node.args[0], ast.Name)
                or isinstance(node.args[0], ast.Constant)
            )
        ):
            tmp = ast.Name(id=self._get_temp(), lineno=node.lineno)
            ret = create_ast_block(
                body=[
                    ast.Assign(
                        targets=[tmp], value=node.args[0], lineno=node.lineno
                    ),
                    node,
                ],
                at_node=node,
            )
            node.args[0] = tmp
            self.transpiler.meta(ret).body_vars = {tmp}
            return ret

        return node


class KotlinBitOpRewriter(ast.NodeTransformer):
    BITOPS_DICT: dict[type, str] = {
        ast.BitAnd: "and",
        ast.BitOr: "or",
        ast.BitXor: "xor",
    }
    BITOPS = tuple(BITOPS_DICT.keys())

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        left = node.left
        right = node.right
        op = node.op

        if isinstance(op, self.BITOPS):
            attr = self.BITOPS_DICT[type(op)]
            ret = ast.Call(
                func=ast.Attribute(value=left, attr=attr, ctx=ast.Load()),
                args=[right],
                keywords=[],
            )
            ret.lineno = node.lineno
            ret.col_offset = node.col_offset
            ast.fix_missing_locations(ret)
            return ret
        return node


class KotlinStringJoinRewriter(ast.NodeTransformer):
    """
    Transforms Python-style string join to Kotlin-idiomatic joinToString().

    Transforms: "sep".join(list) → list.joinToString("sep")

    This is necessary because Python uses the separator as the receiver
    (method owner), while Kotlin uses the collection as the receiver with
    separator as the first argument.
    """

    def __init__(self, transpiler):
        super().__init__()
        self.transpiler = transpiler

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)

        node_func = getattr(node, "func")
        # Check if this is a .join() call
        if isinstance(node_func, ast.Attribute) and node_func.attr == "join":
            # Check if receiver is a string constant (the separator in Python)
            node_func_value = getattr(node_func, "value")
            if (
                node_func_value
                and isinstance(node_func_value, ast.Constant)
                and isinstance(node_func_value.value, str)
                and len(node.args) >= 1
            ):

                # Transform: list becomes receiver, separator becomes
                # first positional argument
                new_call = ast.Call(
                    func=ast.Attribute(
                        value=node.args[0],  # The list/iterable
                        attr="joinToString",  # Kotlin method for joining
                        ctx=ast.Load(),
                    ),
                    args=[
                        node_func_value
                    ],  # The separator string as first argument
                    keywords=[],
                )

                # Preserve AST properties
                new_call.lineno = node.lineno
                new_call.col_offset = node.col_offset
                new_call.func.lineno = node.lineno
                new_call.func.col_offset = node.col_offset

                # Preserve scopes if available
                node_scopes = get_scopes(node)
                if node_scopes:
                    self.transpiler.meta(new_call).scopes = node_scopes

                ast.fix_missing_locations(new_call)
                return new_call

        return node


class KotlinSplitRewriter(ast.NodeTransformer):
    """
    Transforms Python-style string split to Kotlin-idiomatic split().

    Transforms: "string".split(sep) → "string".split(sep)

    Kotlin's split() method works similarly to Python,
    but we ensure proper argument passing.
    """

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        # Check if this is a .split() call on a string
        if isinstance(node.func, ast.Attribute) and node.func.attr == "split":
            # Kotlin split already works with positional arguments
            # Just ensure it's properly formed
            if len(node.args) >= 1:
                # No transformation needed because Kotlin split works just
                # like python split but we keep it for consistency and
                # potential future changes
                # FIXME: what can be improved about that?
                pass

        return node


class KotlinExtendRewriter(ast.NodeTransformer):
    """
    Transforms Python list.extend(other) to Kotlin-idiomatic addAll().

    Transforms: list.extend(other) → list.addAll(other)

    Kotlin uses addAll() method which mutates the list in-place.
    """

    def __init__(self, transpiler):
        super().__init__()
        self.transpiler = transpiler

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)

        # Check if this is a .extend() call on a list
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "extend"
            and is_list(node.func.value)
            and len(node.args) >= 1
        ):

            # Transform: list.extend(other) → list.addAll(other)
            new_call = ast.Call(
                func=ast.Attribute(
                    value=node.func.value,  # The list
                    attr="addAll",  # Kotlin method for extending
                    ctx=ast.Load(),
                ),
                args=node.args,  # Keep the original arguments
                keywords=[],
            )

            # Preserve AST properties
            new_call.lineno = node.lineno
            new_call.col_offset = node.col_offset
            new_call.func.lineno = node.lineno
            new_call.func.col_offset = node.col_offset

            # Preserve scopes if available
            node_scopes = get_scopes(node)
            if node_scopes:
                self.transpiler.meta(new_call).scopes = node_scopes
                self.transpiler.meta(new_call.func).scopes = node_scopes

            ast.fix_missing_locations(new_call)
            return new_call

        return node
