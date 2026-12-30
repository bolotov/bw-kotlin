import ast
import functools
import re
from typing import Callable, Any

from bw.base_types import DispatcherFn, DispatchTable


class KotlinTranspilerPlugins:
    _usings: set[str]

    def __init__(self):
        self._usings = set()

    def visit_range(self, node: ast.Call, vargs: list[str]) -> str:
        if len(node.args) == 1:
            return f"(0 until {vargs[0]})"
        elif len(node.args) == 2:
            return f"({vargs[0]} until {vargs[1]})"
        elif len(node.args) == 3:
            return f"({vargs[0]} until {vargs[1]} step {vargs[2]})"

        raise Exception(
            f"encountered range() call with unknown parameters: range({vargs})"
        )

    def visit_print(self, node: ast.Call, vargs: list[str]) -> str:
        def _format(arg: str) -> str:
            if arg.isdigit():
                return arg
            if re.match(r"'.*'", arg) or re.match(r'".*"', arg):
                return arg[1:-1]
            else:
                return f"${arg}"

        vargs_str = " ".join([f"{_format(arg)}" for arg in vargs])
        return f'println("{vargs_str}")'

    def visit_min_max(
        self, node: ast.Call, vargs: list[str], is_max: bool
    ) -> str:
        min_max = "max" if is_max else "min"
        self._usings.add(f"kotlin.math.{min_max}")
        # self is the transpiler instance
        self.typename_from_annotation(node.args[0])
        if hasattr(node.args[0], "container_type"):
            return f"maxOf({vargs[0]})"
        else:
            all_vargs = ", ".join(vargs)
            return f"{min_max}({all_vargs})"

    @staticmethod
    def visit_cast(node: ast.Call, vargs: list[str], cast_to: str) -> str:
        if not vargs:
            if cast_to == "Double":
                return "0.0"
        return f"{vargs[0]}.to{cast_to}()"

    def visit_floor(self, node: ast.Call, vargs: list[str]) -> str:
        self._usings.add("kotlin.math.floor")
        return f"floor({vargs[0]}).toInt()"

    def visit_len(self, node: ast.Call, vargs: list[str]) -> str:
        # Kotlin: string uses .length, collections use .size
        arg = node.args[0]
        from bw.inference import get_inferred_type
        inferred = get_inferred_type(arg)
        if inferred and getattr(inferred, "id", None) == "str":
            return f"{vargs[0]}.length"
        return f"{vargs[0]}.size"


# small one-liners are inlined here as lambdas
SMALL_DISPATCH_MAP: DispatchTable = {
    "str": lambda n, vargs: f"{vargs[0]}.toString()" if vargs else '""',
    "int": lambda n, vargs: f"{vargs[0]}.toInt()" if vargs else "0",
    "float": functools.partial(
        KotlinTranspilerPlugins.visit_cast, cast_to="Double"
    ),
    "bool": lambda n, vargs: f"({vargs[0]} != 0)" if vargs else "false",
    "reversed": lambda n, vargs: f"{vargs[0]}.reversed()",
}

SMALL_USINGS_MAP: dict[str, str] = {}

DISPATCH_MAP: DispatchTable = {
    "max": functools.partial(
        KotlinTranspilerPlugins.visit_min_max, is_max=True
    ),
    "min": functools.partial(
        KotlinTranspilerPlugins.visit_min_max, is_max=False
    ),
    "range": KotlinTranspilerPlugins.visit_range,
    "xrange": KotlinTranspilerPlugins.visit_range,
    "print": KotlinTranspilerPlugins.visit_print,
    "floor": KotlinTranspilerPlugins.visit_floor,
    "len": KotlinTranspilerPlugins.visit_len,
}

MODULE_DISPATCH_TABLE: dict[str, str] = {}

DECORATOR_DISPATCH_TABLE: DispatchTable = {}
CLASS_DISPATCH_TABLE: DispatchTable = {}
ATTR_DISPATCH_TABLE: DispatchTable = {
    "sys.argv": lambda self, node, value, attr: '(arrayOf("") + argv)',
    "items": lambda self, node, value, attr: f"{value}.entries",
    "keys": lambda self, node, value, attr: f"{value}.keys",
    "values": lambda self, node, value, attr: f"{value}.values",
    "split": lambda self, node, value, attr: f"{value}.split",
    "take": lambda self, node, value, attr: f"{value}.take",
    "drop": lambda self, node, value, attr: f"{value}.drop",
    "distinct": lambda self, node, value, attr: f"{value}.distinct()",
    "sum": lambda self, node, value, attr: f"{value}.sum()",
    "first": lambda self, node, value, attr: f"{value}.first()",
    "last": lambda self, node, value, attr: f"{value}.last()",
}

CONSTANTS_MAP = {
    None: "null",
    True: "true",
    False: "false",
    Ellipsis: "/* ... */",
}


# key: any callable (various signatures) -> value: (Dispatcher, bool)
FUNC_DISPATCH_TABLE: dict[Any, tuple[DispatcherFn, bool]] = {
    "sys.exit": (
        lambda self, node, vargs: f"kotlin.system.exitProcess({vargs[0]})",
        True,
    ),
}
