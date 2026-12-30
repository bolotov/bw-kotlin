from ..src.transpiler import KotlinTranspiler


def test_kotlin_type_map():
    kt = KotlinTranspiler()
    assert int in kt._type_map
    assert kt._type_map[int] == "Int"
