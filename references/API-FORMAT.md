# Reading `signature-format 4.0`

The API files look like this:

```
package androidx.compose.material3 {
  public final class ButtonKt {
    method @KotlinOnly @androidx.compose.runtime.Composable public static void Button(kotlin.jvm.functions.Function0<kotlin.Unit> onClick, optional androidx.compose.ui.Modifier modifier, ...);
    method @BytecodeOnly @androidx.compose.runtime.Composable public static void Button(kotlin.jvm.functions.Function0<kotlin.Unit!>, ..., androidx.compose.runtime.Composer?, int, int);
  }
}
```

What the parser (`scripts/lib/apiparse.py`) does with it:

- **Composables are `@Composable public static` methods** inside `<File>Kt` classes. `Button` lives
  in `ButtonKt`, which maps 1:1 to the source file `Button.kt` (used for KDoc lookup).
- **Two rows per composable.** `@KotlinOnly` is the clean signature humans write (named params,
  `optional` = has a default). `@BytecodeOnly` is the desugared twin with `Composer`/`int` noise —
  **dropped**. We keep only KotlinOnly.
- **`optional`** in the API format means "has a default value" → rendered as `= …`.
- **Experimental** = any method annotation whose simple name starts with `Experimental`
  (`ExperimentalMaterial3Api`, `ExperimentalMaterial3ExpressiveApi`,
  `ExperimentalMaterial3AdaptiveApi`, …). Each becomes a required `@OptIn(...::class)`.
- **Deprecated** = an `@Deprecated` annotation.
- **`kotlin.jvm.functions.FunctionN<A,…,R>`** is rendered back to Kotlin lambda form `(A,…) -> R`,
  and java primitive names (`boolean`, `int`) are normalized to Kotlin (`Boolean`, `Int`).
- **PascalCase names are components**; camelCase `@Composable` functions (e.g. `rememberFooState`)
  are classified as helpers and excluded from the component census.

The parser is deliberately tolerant of unknown annotations — new ones pass through without breaking
extraction, so upstream additions don't require code changes.
