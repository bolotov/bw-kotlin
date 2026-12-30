from ctypes import (
    c_int8,
    c_int16,
    c_int32,
    c_int64,
    c_uint8,
    c_uint16,
    c_uint32,
    c_uint64,
)

TYPE_MAP: dict[type, str] = {
    # are used in the inference process and then mapped to actual kotlin types
    # using map_type function of KotlinInference
    bool: "Boolean",
    int: "Int",
    float: "Double",
    bytes: "ByteArray",
    str: "String",
    c_int8: "Byte",
    c_int16: "Short",
    c_int32: "Int",
    c_int64: "Long",
    c_uint8: "UByte",
    c_uint16: "UShort",
    c_uint32: "UInt",
    c_uint64: "ULong",
}

CONTAINER_TYPE_MAP: dict[str, str] = {
    "List": "Array",
    "Dict": "Dict",
    "Set": "Set",
    "Optional": "Nothing",
    "Generator": "Sequence",
    "Iterator": "Sequence",
}

WIDTH_RANK = {
    "Boolean": 0,
    "Byte": 1,
    "UByte": 2,
    "Short": 3,
    "UShort": 4,
    "Int": 5,
    "UInt": 6,
    "Long": 7,
    "ULong": 8,
    "Float": 9,
    "Double": 10,
}
