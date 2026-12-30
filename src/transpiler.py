import ast
from typing import Sequence, Any

from bw.ast_helpers import (
    get_id,
    get_scopes,
    find_variable_definition,
)
from bw.ast_predicates import (
    is_void_function,
    is_mutable,
    is_list,
    defined_before,
)
from bw.base_types import LanguageTraits
from bw.clike import CommonTranspiler
from bw.uninferable import resolve_type_str
from .inference import (
    WIDTH_RANK,
    TYPE_MAP,
    CONTAINER_TYPE_MAP,
    get_inferred_kotlin_type,
)
from .keywords import KEYWORDS
from .plugins import (
    ATTR_DISPATCH_TABLE,
    CLASS_DISPATCH_TABLE,
    CONSTANTS_MAP,
    DISPATCH_MAP,
    FUNC_DISPATCH_TABLE,
    MODULE_DISPATCH_TABLE,
    SMALL_DISPATCH_MAP,
    SMALL_USINGS_MAP,
)
from .symbols import SYMBOLS


class KotlinTranspiler(CommonTranspiler):
    _type_map = TYPE_MAP
    _container_type_map = CONTAINER_TYPE_MAP
    _symbols = SYMBOLS
    _constants_map = CONSTANTS_MAP
    _default_type = ""
    _traits = LanguageTraits(
        list_methods={"append": "+="},
        enum_separator=".",
    )
    _generator_strategy = "native"

    def __init__(self):
        super().__init__()
        self._statement_separator = ""
        self._temp = 0
        self.indent_count = 0  # How many times was this or that indented
        self._dispatch_map = DISPATCH_MAP
        self._small_dispatch_map = SMALL_DISPATCH_MAP
        self._small_usings_map = SMALL_USINGS_MAP
        self._func_dispatch_table = FUNC_DISPATCH_TABLE
        self._attr_dispatch_table = ATTR_DISPATCH_TABLE
        self._class_dispatch_table = CLASS_DISPATCH_TABLE
        self._main_signature_arg_names = ["argv"]

    def usings(self) -> str:
        """Generate Kotlin import statements."""
        usings = self.get_usings()
        uses = "\n".join(f"import {mod}" for mod in usings)
        return uses

    def _get_temp(self):
        self._temp += 1
        return f"__tmp{self._temp}"

    def _check_keyword(self, name: str) -> tuple[str, bool]:
        if name in KEYWORDS:
            return name + "_", True
        if name == "_":
            return self._get_temp(), True
        return name, False

    def visit_In_comparison(self, node: ast.AST) -> str:
        node_left = getattr(node, "left", None)
        left = self.visit(node_left)
        node_comparators = getattr(node, "comparators")[0]
        right = self.visit(node_comparators)
        return f"{left} in {right}"

    def _is_entry_point(self, node: ast.FunctionDef) -> bool:
        return node.name == "main" or bool(self.meta(node).python_main)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> str:
        """
        Transpiles Python function definition to Kotlin 'fun'.
        Features: Expression Body, Generics (T0, RT), Access Modifiers,
        and idiomatic 'main' signature hack.
        """
        # For now Kotlin nesting addition:
        body_indent = self.indent + self.indent

        # 1. EARLY EXIT FOR ENTRY POINTS (Clean & Isolated)
        if self._is_entry_point(node):
            modifiers: list[str] = []
            if node.name.startswith("_") and not node.name.startswith("__"):
                modifiers.append("private")
            mod_prefix = f"{' '.join(modifiers)} " if modifiers else ""

            header = f"{mod_prefix}fun main(args: Array<String>)"

            # PRESERVE LOGIC: Support one-liner expression main
            if len(node.body) == 1 and isinstance(node.body[0], ast.Return):
                return_stmt = node.body[0]
                return_stmt_value = getattr(return_stmt, "value", None)
                if return_stmt_value is not None:
                    expr = self.visit(return_stmt_value)
                    return f"{header} = {expr}\n\n"

            body_lines: list[str] = list(
                filter(None, map(self.visit, node.body))
            )
            body = f"\n{body_indent}".join(body_lines)
            return f"{header} {{\n{body_indent}{body}\n{self.indent}}}\n\n"

        # -------------------------------------------------------------------------
        # NORMAL FUNCTION LOGIC (No more 'main' hacks mixed in here!)
        # -------------------------------------------------------------------------

        # 2. Arguments & Generics Logic
        # Typenames and args are extracted safely from visit_arguments
        typenames, args = self.visit_arguments(node.args)
        start_idx = 1 if self.meta(node).self_type and args else 0
        arg_pairs = list(zip(typenames, args))[start_idx:]

        type_decls: list[str] = []
        args_list: list[str] = []
        t_index = 0

        for tn, arg in arg_pairs:
            if tn == "T":
                new_tn = f"T{t_index}"
                type_decls.append(new_tn)
                args_list.append(f"{arg}: {new_tn}")
                t_index += 1
            else:
                args_list.append(f"{arg}: {tn}")

        # 3. Return Type Logic
        return_type_str = ""
        if not is_void_function(node):
            # Prefer inferred annotation from Logic Store
            typename = self.typename_from_annotation(node)
            if typename == "" or typename == "auto":
                if node.returns:
                    typename = self.typename_from_annotation(node, attr="returns")

            if typename and typename != "" and typename != "auto":
                return_type_str = f": {typename}"

            if not return_type_str:
                return_type_str = ": RT"
                type_decls.append("RT")

        # 4. Template and Modifiers
        template = f"<{', '.join(type_decls)}>" if type_decls else ""
        modifiers = []
        if node.name.startswith("_") and not node.name.startswith("__"):
            modifiers.append("private")
        if self.meta(node).is_override:
            modifiers.append("override")
        mod_prefix = f"{' '.join(modifiers)} " if modifiers else ""

        header = f"{mod_prefix}fun {template}{node.name}({', '.join(args_list)}){return_type_str}"

        # 5. ONE-LINER LOGIC (Expression Body)
        if (
                len(node.body) == 1
                and isinstance(node.body[0], ast.Return)
        ):
            return_node = node.body[0]
            node_value = getattr(return_node, "value", None)
            if node_value is not None:
                expr = self.visit(node_value)
                return f"{header} = {expr}\n\n"

        # 6. BLOCK BODY LOGIC
        body_lines = [stmt for n in node.body if (stmt := self.visit(n))]
        body = f"\n{body_indent}".join(body_lines)

        # 7. GENERATOR HANDLING (sequence { ... })
        if self.meta(node).is_generator:
            return f"{header} = sequence {{\n{body_indent}{body}\n{self.indent}}}\n\n"

        # Properly close the brace aligned back to the base context indentation
        return f"{header} {{\n{body_indent}{body}\n{self.indent}}}\n\n"

    def visit_Return(self, node: ast.Return) -> str:
        """Transpiles 'return' statements with smart type casting."""
        node_value = getattr(node, "value", None)
        if not node_value:
            return "return"

        ret = self.visit(node_value)

        # 1. Find the NEAREST function definition (innermost scope)
        reversed_node_scopes = reversed(get_scopes(node))
        fn_def = next(
            (
                s
                for s in reversed_node_scopes
                if isinstance(s, ast.FunctionDef)
            ),
            None,
        )

        if fn_def and node_value is not None:
            return_type = self.typename_from_annotation(fn_def, attr="returns")
            value_type = get_inferred_kotlin_type(node_value)

            # 2. Add 'as Type' only if:
            # - types are known and different
            # - return_type is not our generic placeholder 'RT'
            # - value is not null (null doesn't need explicit 'as' in most cases here)
            if (
                    return_type
                    and value_type
                    and return_type != value_type
                    and return_type != "RT"
                    and value_type != "null"
            ):
                return f"return {ret} as {return_type}"

        return f"return {ret}"

    def visit_arg(self, node: ast.arg) -> tuple[str | None, str]:
        this_id = get_id(node)
        if this_id == "self":
            return None, "self"
        id_to_check = this_id if this_id is not None else ""
        ret_id, _ = self._check_keyword(id_to_check)
        typename: str | None = "T"
        if self.meta(node).annotation:
            typename = self.typename_from_annotation(node)
        return typename, ret_id

    def visit_Lambda(self, node: ast.Lambda) -> str:
        _, args = self.visit_arguments(node.args)
        args_string = ", ".join(args)
        body = self.visit(node.body)
        return f"{{ {args_string} -> {body} }}"

    def visit_Call(self, node: ast.Call) -> str:
        fname = self.visit(node.func)
        vargs: list[str] = []

        if (
                isinstance(node.func, ast.Attribute)
                and is_list(node.func.value)
                and node.func.attr == "append"
        ):
            list_id = self.visit(node.func.value)
            arg = self.visit(node.args[0])
            return f"{list_id} += {arg}"

        # Idiomatic Kotlin: separator.join(list) -> list.joinToString(separator)
        if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "join"
                and node.args
        ):
            mylist = self.visit(node.args[0])
            separator = self.visit(node.func.value)
            return f"{mylist}.joinToString({separator})"

        if node.args:
            vargs += [self.visit(a) for a in node.args]
        if node.keywords:
            vargs += [self.visit(kw.value) for kw in node.keywords]

        ret = self._dispatch(node, fname, vargs)
        if ret is not None:
            return ret
        if vargs:
            args = ", ".join(vargs)
        else:
            args = ""

        if fname.endswith("+="):
            return f"{fname} {args}"

        return f"{fname}({args})"

    def visit_For(self, node: ast.For) -> str:
        target = self.visit(node.target)
        it = self.visit(node.iter)
        buf = [f"for ({target} in {it}) {{"]
        buf.extend([self.visit(c) for c in node.body])
        buf.append("}")
        return "\n".join(buf)

    def visit_Name(self, node: ast.Name) -> str:
        if node.id == "None":
            return "null"
        node_id, changed = self._check_keyword(node.id)
        if changed:
            return node_id
        return super().visit_Name(node)

    def render_bytes(self, value: bytes) -> str:
        # Kotlin bytes representation
        bytes_str = f"b\"{value.decode('latin1')}\""
        return bytes_str.replace("'", '"')

    def _make_block(self, node: Any) -> str:
        """
        Generate a brace-enclosed block of statements.
        Handles both a list of nodes and a single container node.
        """
        body_nodes = node if isinstance(node, list) else getattr(node, "body", [])
        body_lines = [self.visit(child) for child in body_nodes if child not in {"", None}]

        buf = ["{"]
        for line in body_lines:
            buf.append(self.do_indent(line))
        buf.append("}")

        # If it's a synthetic block node, wrap in 'if (true)' to create a valid statement scope in Kotlin
        if not isinstance(node, list) and self.meta(node).rewritten:
            return "if (true) " + "\n".join(buf)

        return "\n".join(buf)

    def visit_If(self, node: ast.If, use_parens: bool = True) -> str:
        node_meta = self.meta(node)
        body_vars = {
            vid for v in (node_meta.body_vars or []) if (vid := get_id(v)) is not None
        }
        or_else_vars = {
            vid for v in (node_meta.orelse_vars or []) if (vid := get_id(v)) is not None
        }
        node_meta.common_vars = body_vars.intersection(or_else_vars)
        return super().visit_If(node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> str:
        if isinstance(node.op, ast.USub):
            operand = self.visit(node.operand)
            if isinstance(node.operand, (ast.Call, ast.Constant)):
                return f"-{operand}"
            return f"-({operand})"
        return super().visit_UnaryOp(node)

    def visit_Compare(self, node) -> str:
        if isinstance(node.ops[0], ast.In):
            return self.visit_In_comparison(node)

        node_right = node.comparators[0]
        left_type = self.typename_from_annotation(node.left)
        right_type = self.typename_from_annotation(node_right)

        left = self.visit(node.left)
        op = self.visit(node.ops[0])
        right = self.visit(node_right)

        left_rank = WIDTH_RANK.get(left_type or "", -1)
        right_rank = WIDTH_RANK.get(right_type or "", -1)

        if left_rank > right_rank != -1:
            right = f"{right}.to{left_type}()"
        elif right_rank > left_rank != -1:
            left = f"{left}.to{right_type}()"

        return f"{left} {op} {right}"

    def visit_BinOp_common(self, node: ast.BinOp) -> str:
        if isinstance(node.op, ast.Pow):
            return f"pow({self.visit(node.left)}, {self.visit(node.right)})"

        left = self.visit(node.left)
        op = self.visit(node.op)
        right = self.visit(node.right)

        left_type = self.typename_from_annotation(node.left)
        right_type = self.typename_from_annotation(node.right)

        left_rank = WIDTH_RANK.get(resolve_type_str(left_type), -1)
        right_rank = WIDTH_RANK.get(resolve_type_str(right_type), -1)

        if left_rank > right_rank:
            right = f"{right}.to{left_type}()"
        elif right_rank > left_rank:
            left = f"{left}.to{right_type}()"

        # Multiplication and division binds tighter
        # (has higher precedence) than addition and subtraction.
        # To visually communicate this we omit spaces
        # when multiplying and dividing.
        if isinstance(node.op, (ast.Mult, ast.Div)):
            return f"({left}{op}{right})"
        else:
            return f"({left} {op} {right})"

    def visit_BinOp(self, node: ast.BinOp) -> str:
        if (
                isinstance(node.left, ast.List)
                and isinstance(node.op, ast.Mult)
                and isinstance(node.right, ast.Constant)
                and isinstance(node.right.value, (int, float))
        ):
            num = node.right.value
            elt = self.visit(node.left.elts[0])
            return f"Array({num}) {{ {elt} }}"
        return self.visit_BinOp_common(node)

    def _render_field(self, name: str, typename: str, node: ast.ClassDef) -> str:
        this_is_mutable = is_mutable(get_scopes(node), name)
        mut = "var" if this_is_mutable else "val"
        return f"{mut} {name}: {typename}"

    def _render_class_template(
        self, node: ast.ClassDef, fields: list[str], body: list[str]
    ) -> str:
        is_dataclass = self.meta(node).is_dataclass or False
        if is_dataclass:
            joined_fields = ", ".join(fields)
            body_joined = "\n".join(body)
            return f"data class {node.name}({joined_fields}) {{\n{body_joined}\n}}\n"
        else:
            joined_fields = "\n".join(fields)
            body_joined = "\n".join(body)
            return f"class {node.name} {{\n{joined_fields}\n\n {body_joined}\n}}\n"

    @staticmethod
    def _visit_enum(
            node: ast.ClassDef, typename: str, fields: list[tuple[str, str]]
    ) -> str:
        fields_list: list[str] = []

        for field, value in fields:
            fields_list += [f"""\
                {field}({value}),
            """]
        fields_str = "".join(fields_list)
        return f"enum class {node.name}(val value: {typename}) {{\n{fields_str}\n}}"

    def visit_StrEnum(self, node: ast.ClassDef) -> str:
        fields = self._prepare_enum_fields(node, auto_style="member_name")
        return self._visit_enum(node, "String", fields)

    def visit_IntEnum(self, node: ast.ClassDef) -> str:
        fields = self._prepare_enum_fields(node, auto_style="index")
        return self._visit_enum(node, "Int", fields)

    def visit_IntFlag(self, node: ast.ClassDef) -> str:
        fields = self._prepare_enum_fields(node, auto_style="bitshift")
        return self._visit_enum(node, "Int", fields)

    def _import(self, name: str) -> str:
        return f"import {name};"

    def _import_from(
            self, module_name: str, names: Sequence[str], level: int = 0
    ) -> str:
        res = []
        for name in names:
            lookup = f"{module_name}.{name}"
            if lookup in MODULE_DISPATCH_TABLE:
                dispatch_val = MODULE_DISPATCH_TABLE[lookup]
                if isinstance(dispatch_val, (list, tuple)) and len(dispatch_val) >= 2:
                    kt_module_name, kt_name = dispatch_val[0], dispatch_val[1]
                else:
                    kt_module_name, kt_name = str(dispatch_val), name
                res.append(f"import {kt_module_name}.{kt_name}")
            else:
                res.append(f"import {module_name}.{name}")
        return "\n".join(res)

    def visit_List(self, node: ast.List) -> str:
        elements = [self.visit(e) for e in node.elts]
        elements_str = ", ".join(elements)
        # Idiomatic Kotlin: Use mutableListOf if we know it will be modified
        if self.meta(node).calls:
            return f"mutableListOf({elements_str})"
        return f"listOf({elements_str})"

    def visit_Set(self, node: ast.Set) -> str:
        elements = [self.visit(e) for e in node.elts]
        elements_str = ", ".join(elements)
        if self.meta(node).calls:
            return f"mutableSetOf({elements_str})"
        return f"setOf({elements_str})"

    def visit_Dict(self, node: ast.Dict) -> str:
        keys = [self.visit(k) for k in node.keys]
        values = [self.visit(v) for v in node.values]
        kv_pairs = ", ".join([f"{k} to {v}" for k, v in zip(keys, values)])
        if self.meta(node).calls:
            return f"mutableMapOf({kv_pairs})"
        return f"mapOf({kv_pairs})"

    def handle_comprehension_generator(
            self,
            generator: ast.comprehension,
            elt_expr: str,
            is_eager: bool = True,
    ) -> str:
        """
        Generate Kotlin code for a comprehension generator
        using .filter().map() chains.

        Kotlin idiom: `items.filter { predicate }.map { expression }`

        Args:
            generator: ast.comprehension with target, iter, ifs
            elt_expr: transpiled element expression (e.g., "it * 2")
            is_eager: True for List, False for Sequence

        Returns:
            str: Kotlin iterable chain code
        """
        target = self.visit(generator.target)
        iter_expr = self.visit(generator.iter)

        # Build the filter chain first (if any conditions exist)
        filters_code = iter_expr
        if generator.ifs:
            # Kotlin lambda uses implicit 'it' variable for
            # single-parameter lambdas
            # We need to replace the target variable with 'it'
            for fif in generator.ifs:
                condition = self.visit(fif)
                # Simple substitution: replace target
                # with 'it' in the condition
                condition_it = condition.replace(target, "it")
                filters_code += f".filter {{ {condition_it} }}"

        # Then add the map transformation
        elt_expr_it = elt_expr.replace(target, "it")
        map_code = f".map {{ {elt_expr_it} }}"

        return filters_code + map_code

    def _finalize_comprehension(
            self,
            code: str,
            collection_type: str,
            is_eager: bool = True,
    ) -> str:
        """
        Finalize Kotlin comprehension with collection materialization.

        Args:
            code: Intermediate chain code (e.g., "items.filter{...}.map{...}")
            collection_type: "list", "set", or "generator"
            is_eager: True for eager, False for lazy Sequence

        Returns:
            str: Final Kotlin code with .toList(), .toSet(), or left as Sequence
        """
        if collection_type == "list":
            if is_eager:
                return f"{code}.toList()"
            return f"{code}.asSequence()"

        elif collection_type == "set":
            return f"{code}.toSet()"

        elif collection_type == "generator":
            # GeneratorExp → lazy Sequence (don't materialize)
            if not code.endswith(".asSequence()"):
                return f"{code}.asSequence()"
            return code

        return code

    def visit_Subscript(self, node: ast.Subscript) -> str:
        # 1. Check if this node is used in an annotation context
        if self.meta(node).is_annotation:
            value = self.visit(node.value)
            index = self.visit(node.slice)
            if value in self._container_type_map:
                value = self._container_type_map[value]
            if value == "Tuple":
                return f"({index})"
            return f"{value}<{index}>"

        # 2. Regular subscript access (e.g. list[0], dict["key"])
        self.generic_typename_from_annotation(node.value)
        node_value_meta = self.meta(node.value)
        node_value_annotation = node_value_meta.annotation

        container_type = None
        if node_value_annotation is not None:
            container_type = self.meta(node_value_annotation).generic_container_type

        is_container_dict = (
                isinstance(container_type, (list, tuple))
                and len(container_type) > 0
                and container_type[0] == "Dict"
        )

        value = self.visit(node.value)
        index = self.visit(node.slice)
        if is_container_dict:
            return f"{value}[{index}]!!"
        else:
            return f"{value}[{index}]"

    def visit_Slice(self, node: ast.Slice) -> str:
        lower = ""
        if node.lower:
            lower = self.visit(getattr(node, "lower"))
        upper = ""
        if node.upper:
            upper = self.visit(getattr(node, "upper"))
        return f"{lower}..{upper}"

    def visit_Tuple(self, node: ast.Tuple) -> str:
        elements = ", ".join(self.visit(e) for e in node.elts)
        if hasattr(node, "is_annotation"):
            return elements
        return f"({elements})"

    def visit_Assert(self, node: ast.Assert) -> str:
        condition = self.visit(node.test)
        return f"assert({condition})"

    def visit_AnnAssign(self, node: ast.AnnAssign) -> str:
        target = self.visit(node.target)
        type_str = self.typename_from_annotation(node)
        val = self.visit(node.value) if node.value is not None else None
        if type_str == self._default_type:
            return f"var {target} = {val}"
        return f"var {target}: {type_str} = {val}"

    def _visit_AssignOne(self, node: ast.AST, target: ast.AST) -> str:
        # REFACTORED: Use match/case; Kotlin has good defensive coding already
        node_scopes = get_scopes(node)
        kw = "var" if is_mutable(node_scopes, get_id(target)) else "val"
        target_id: str = ""
        value_node = getattr(node, "value", None)
        value = self.visit(value_node) if value_node else ""

        match target:
            case ast.Tuple():
                # Tuple unpacking: var (x, y) = value
                elements = [self.visit(e) for e in target.elts]
                elements_str = ", ".join(elements)
                if value_node and isinstance(value_node, ast.Tuple):
                    value = f"Pair{value}"
                return f"{kw} ({elements_str}) = {value}"

            case ast.Subscript() | ast.Attribute():
                # Container/attribute assignment
                target_result = self.visit(target)
                return f"{target_result} = {value}"

            case ast.Name():
                # Variable assignment
                # Check if in If statement's common_vars
                last_node_scope = node_scopes[-1] if node_scopes else None
                if isinstance(last_node_scope, ast.If):
                    outer_if = last_node_scope
                    target_id = self.visit(target)
                    outer_if_common_vars = self.meta(outer_if).common_vars
                    if outer_if_common_vars and target_id in outer_if_common_vars:
                        return f"{kw} {target_id} = {value}"

                # Look up variable definition, empty string as last resort
                if target_id in {"", None}:
                    target_id = (get_id(target, default="")) or ""

                definition = find_variable_definition(node_scopes, target_id)

                if definition is not None and defined_before(definition, node):
                    # Variable already defined, reassign
                    target_result = self.visit(target)
                    return f"{target_result} = {value}"
                elif value_node and isinstance(value_node, ast.List):
                    # List literal initialization
                    list_elements: list[str]
                    list_elements = [self.visit(e) for e in value_node.elts]
                    elements_joined = ", ".join(list_elements)
                    target_result = self.visit(target)
                    return f"{kw} {target_result} = arrayOf({elements_joined})"
                else:
                    # New variable declaration
                    target_result = self.visit(target)
                    return f"{kw} {target_result} = {value}"

            case _:
                # Fallback
                target_result = self.visit(target)
                return f"{kw} {target_result} = {value}"

    def visit_Raise(self, node: ast.Raise) -> str:
        if node.exc is not None:
            exc = self.visit(node.exc)
            return f"throw Exception({exc})"
        return "throw Exception()"

    def visit_Yield(self, node: ast.Yield) -> str:
        value = self.visit(node.value) if node.value else "Unit"
        return f"yield({value})"

    def visit_YieldFrom(self, node: ast.YieldFrom) -> str:
        value = self.visit(node.value)
        return f"yieldAll({value})"

    def visit_Print(self, node: ast.Call) -> str:
        # Handle print() call: In Kotlin we use string templates
        vargs = [self.visit(arg) for arg in node.args]
        vargs_str = " ".join([f"${arg}" for arg in vargs])
        return f'println("{vargs_str}")'

    def visit_IfExp(self, node: ast.IfExp) -> str:
        body = self.visit(node.body)
        or_else = self.visit(node.orelse)
        test = self.visit(node.test)
        return f"if ({test}) {body} else {or_else}"
