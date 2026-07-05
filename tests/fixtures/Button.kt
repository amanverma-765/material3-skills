/*
 * Copyright 2021 The Android Open Source Project (license header ignored by parser)
 */
package androidx.compose.material3

/**
 * [Material Design button](https://m3.material.io/components/buttons/overview)
 *
 * Buttons help people initiate actions, from sending an email, to sharing a
 * document, to liking a post.
 *
 * @sample androidx.compose.material3.samples.ButtonSample
 *
 * @param onClick called when this button is clicked
 * @param modifier the [Modifier] to be applied to this button
 * @param enabled controls the enabled state of this button. When `false`, this
 *   component will not respond to user input.
 * @param content the content of this button, typically a [Text]
 */
@Composable
fun Button(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    content: @Composable RowScope.() -> Unit,
) {
    // impl
}
