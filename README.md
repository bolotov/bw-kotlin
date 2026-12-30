# Kotlin Transpiler for [band-wagon](https://github.com/bolotov/band-wagon)

Transpiles Python AST to idiomatic Kotlin code.

## Entry-Point & Script Strategy
- **Pattern B (Explicit Entry)**: Script targets emitted with `fun main()`.

## LanguageTraits Configuration
- `static_separator`: `"."`
- `import_separator`: `"."`
- `list_methods`: `{"append": "add"}`

## Build & Tooling
- Compiler: `kotlinc` / `gradle`
- Formatter: `ktlint`
