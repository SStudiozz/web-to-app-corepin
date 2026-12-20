#!/usr/bin/env python3
"""Downgrade generated shell-only Compose UI sources to Material3 1.3.x APIs."""
from pathlib import Path
import re, sys

root = Path(sys.argv[1])
files = list(root.rglob("*.kt"))
changed = 0

motion = """package com.webtoapp.ui.design

import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.Easing
import androidx.compose.animation.core.FiniteAnimationSpec
import androidx.compose.animation.core.TweenSpec
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.tween
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.setValue

object WtaMotion {
    val StandardEasing: Easing = CubicBezierEasing(0.2f, 0.0f, 0.0f, 1.0f)
    val EnterEasing: Easing = CubicBezierEasing(0.05f, 0.7f, 0.1f, 1.0f)
    val ExitEasing: Easing = CubicBezierEasing(0.3f, 0.0f, 0.8f, 0.15f)
    val EmphasizedEasing: Easing = StandardEasing

    const val DurationQuick = 100
    const val DurationMedium = 200
    const val DurationSlow = 300
    const val DurationDeliberate = 400

    var durationScale: Float by mutableFloatStateOf(1f)
        private set
    val motionEnabled: Boolean get() = durationScale > 0f

    internal fun applyScheme(scale: Float) { durationScale = scale.coerceAtLeast(0f) }

    fun <T> pressSpring(): FiniteAnimationSpec<T> =
        if (durationScale == 0f) snap() else spring(dampingRatio = 0.82f, stiffness = 520f / (durationScale * durationScale))
    fun <T> settleSpring(): FiniteAnimationSpec<T> =
        if (durationScale == 0f) snap() else spring(dampingRatio = 0.88f, stiffness = 380f / (durationScale * durationScale))
    fun <T> snapSpring(): FiniteAnimationSpec<T> =
        if (durationScale == 0f) snap() else tween((120 * durationScale).toInt(), easing = StandardEasing)
    fun <T> bouncySpring(): FiniteAnimationSpec<T> =
        if (durationScale == 0f) snap() else spring(dampingRatio = 0.68f, stiffness = 420f / (durationScale * durationScale))
    fun <T> fastSpatialSpec(): FiniteAnimationSpec<T> = pressSpring()
    fun <T> defaultSpatialSpec(): FiniteAnimationSpec<T> = settleSpring()
    fun <T> fastEffectsSpec(): FiniteAnimationSpec<T> = snapSpring()

    private fun <T> timed(duration: Int, delay: Int, easing: Easing): TweenSpec<T> =
        tween((duration * durationScale).toInt(), (delay * durationScale).toInt(), easing)

    fun <T> standardTween(durationMillis: Int = DurationMedium, delayMillis: Int = 0): FiniteAnimationSpec<T> =
        if (durationScale == 0f) snap() else timed(durationMillis, delayMillis, StandardEasing)
    fun <T> enterTween(durationMillis: Int = DurationMedium, delayMillis: Int = 0): FiniteAnimationSpec<T> =
        if (durationScale == 0f) snap() else timed(durationMillis, delayMillis, EnterEasing)
    fun <T> exitTween(durationMillis: Int = DurationQuick, delayMillis: Int = 0): FiniteAnimationSpec<T> =
        if (durationScale == 0f) snap() else timed(durationMillis, delayMillis, ExitEasing)
}
"""
typography_compat = """package com.webtoapp.ui.theme

import androidx.compose.material3.Typography
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.TextStyle

val Typography.displayLargeEmphasized: TextStyle get() = displayLarge.copy(fontWeight = FontWeight.Bold)
val Typography.displayMediumEmphasized: TextStyle get() = displayMedium.copy(fontWeight = FontWeight.Bold)
val Typography.displaySmallEmphasized: TextStyle get() = displaySmall.copy(fontWeight = FontWeight.Bold)
val Typography.headlineLargeEmphasized: TextStyle get() = headlineLarge.copy(fontWeight = FontWeight.Bold)
val Typography.headlineMediumEmphasized: TextStyle get() = headlineMedium.copy(fontWeight = FontWeight.Bold)
val Typography.headlineSmallEmphasized: TextStyle get() = headlineSmall.copy(fontWeight = FontWeight.Bold)
val Typography.titleLargeEmphasized: TextStyle get() = titleLarge.copy(fontWeight = FontWeight.Bold)
val Typography.titleMediumEmphasized: TextStyle get() = titleMedium.copy(fontWeight = FontWeight.SemiBold)
val Typography.titleSmallEmphasized: TextStyle get() = titleSmall.copy(fontWeight = FontWeight.SemiBold)
val Typography.bodyLargeEmphasized: TextStyle get() = bodyLarge.copy(fontWeight = FontWeight.Medium)
val Typography.bodyMediumEmphasized: TextStyle get() = bodyMedium.copy(fontWeight = FontWeight.Medium)
val Typography.bodySmallEmphasized: TextStyle get() = bodySmall.copy(fontWeight = FontWeight.Medium)
val Typography.labelLargeEmphasized: TextStyle get() = labelLarge.copy(fontWeight = FontWeight.SemiBold)
val Typography.labelMediumEmphasized: TextStyle get() = labelMedium.copy(fontWeight = FontWeight.SemiBold)
val Typography.labelSmallEmphasized: TextStyle get() = labelSmall.copy(fontWeight = FontWeight.SemiBold)
"""

for p in files:
    t = p.read_text(encoding="utf-8")
    original = t
    if p.name == "WtaMotion.kt":
        t = motion
    elif p.name == "Typography.kt":
        # Remove the 15 expressive Typography constructor arguments and the matching copy arguments.
        t = re.sub(r"(?m)^    (?:display|headline|title|body|label)(?:Large|Medium|Small)Emphasized = TextStyle\(.*?^\s{4}\),?\n", "", t, flags=re.S)
        t = re.sub(r"(?m)^\s*(?:display|headline|title|body|label)(?:Large|Medium|Small)Emphasized\s*=.*?,?\s*\n", "", t)
        t = t.replace("labelSmall = labelSmall.scaledBy(factor, family),\n    )", "labelSmall = labelSmall.scaledBy(factor, family)\n    )")
    # Compatibility shims for APIs added after Material3 1.3.x.
    if p.name == "WtaButton.kt":
        t = re.sub(r"(?s)^    val buttonShapes = if \(shape == null\).*?^    \)\n", "", t, flags=re.M)
        t = t.replace("shapes = buttonShapes,", "shape = shape ?: MaterialTheme.shapes.small,")
        t = t.replace("shapes = IconButtonDefaults.shapes(),", "")
        icon_start = t.find("    IconButton(")
        if icon_start >= 0:
            icon_end = t.find("    ) {", icon_start)
            if icon_end >= 0:
                block = t[icon_start:icon_end]
                block = block.replace("shape = MaterialTheme.shapes.small,\n", "")
                t = t[:icon_start] + block + t[icon_end:]
    elif p.name == "WtaControls.kt":
        t = t.replace("            horizontalArrangement = Arrangement.spacedBy(0.dp, Alignment.CenterHorizontally),\n", "")
        t = t.replace("            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),\n", "")
        t = t.replace("MaterialTheme.motionScheme.fastEffectsSpec()", "WtaMotion.fastEffectsSpec()")
        t = t.replace("val motion = MaterialTheme.motionScheme", "")
        t = t.replace("motion.fastEffectsSpec()", "WtaMotion.fastEffectsSpec()")
    elif p.name == "WtaFeedback.kt":
        t = t.replace("    val motion = MaterialTheme.motionScheme\n", "")
        t = t.replace("remember(input, motion,", "remember(input,")
        t = t.replace("motion.fastEffectsSpec(), motion.defaultEffectsSpec()", "WtaMotion.fastEffectsSpec(), WtaMotion.defaultSpatialSpec()")
    elif p.name == "WtaDisplay.kt":
        t = t.replace("WtaLoadingIndicator(", "WTA_LOADING_COMPAT(")
        t = t.replace("LoadingIndicator(", "CircularProgressIndicator(")
        t = t.replace("WTA_LOADING_COMPAT(", "WtaLoadingIndicator(")
        t = t.replace("import androidx.compose.material3.LoadingIndicator\n", "import androidx.compose.material3.CircularProgressIndicator\n")
    elif p.name == "WtaMenu.kt":
        t = """package com.webtoapp.ui.design

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.MenuDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.PopupProperties

@Composable
fun WtaDropdownMenu(
    expanded: Boolean,
    onDismissRequest: () -> Unit,
    modifier: Modifier = Modifier,
    offset: DpOffset = DpOffset(0.dp, 2.dp),
    properties: PopupProperties = PopupProperties(focusable = true),
    content: @Composable ColumnScope.() -> Unit
) {
    DropdownMenu(
        expanded = expanded,
        onDismissRequest = onDismissRequest,
        modifier = modifier.verticalScroll(rememberScrollState()),
        offset = offset,
        properties = properties
    ) {
        Column(content = content)
    }
}

@Composable
fun WtaDropdownMenuItem(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    leadingIcon: ImageVector? = null,
    destructive: Boolean = false,
    enabled: Boolean = true
) {
    val colors = if (destructive) {
        val error = MaterialTheme.colorScheme.error
        MenuDefaults.itemColors(textColor = error, leadingIconColor = error)
    } else MenuDefaults.itemColors()
    DropdownMenuItem(
        text = { Text(text) },
        onClick = rememberHapticClick(onClick),
        modifier = modifier,
        leadingIcon = leadingIcon?.let { icon ->
            { Icon(icon, null, Modifier.size(24.dp)) }
        },
        enabled = enabled,
        colors = colors
    )
}
"""
    elif p.name == "WtaTransitions.kt":
        t = t.replace("        val scheme = MaterialTheme.motionScheme\n", "")
        t = t.replace("scheme.defaultSpatialSpec()", "WtaMotion.defaultSpatialSpec()")
        t = t.replace("scheme.fastSpatialSpec()", "WtaMotion.fastSpatialSpec()")
        t = t.replace("scheme.fastEffectsSpec()", "WtaMotion.fastEffectsSpec()")
    elif p.name == "Typography.kt":
        # Material3 1.3 Typography.copy has only the standard 15 style parameters.
        t = re.sub(r"(?m)^        (?:display|headline|title|body|label)(?:Large|Medium|Small)Emphasized = .*?,\n", "", t)
    t = re.sub(r"\bmotion\.(defaultSpatialSpec|fastSpatialSpec|slowSpatialSpec|defaultEffectsSpec|fastEffectsSpec|slowEffectsSpec)\s*\(\)", r"WtaMotion.\1()", t)
    # Add the compatibility typography extension import wherever an emphasized style is referenced.
    if p.name != "Typography.kt" and re.search(r"typography\.[A-Za-z]+Emphasized", t):
        if "import com.webtoapp.ui.theme.*" not in t and "package com.webtoapp.ui.theme" not in t:
            t = t.replace("\n\n", "\n\nimport com.webtoapp.ui.theme.*\n", 1)
    if "WtaMotion." in t and "package com.webtoapp.ui.design" not in t and "import com.webtoapp.ui.design.WtaMotion" not in t:
        t = t.replace("\n\n", "\n\nimport com.webtoapp.ui.design.WtaMotion\n", 1)
    # Drop APIs introduced with Material3 Expressive.
    t = re.sub(r"(?m)^import androidx\.compose\.material3\.ExperimentalMaterial3ExpressiveApi\s*\n", "", t)
    t = re.sub(r"(?m)^@OptIn\(ExperimentalMaterial3ExpressiveApi::class\)\s*\n", "", t)
    t = t.replace("import androidx.compose.material3.MotionScheme\n", "")
    t = t.replace("import com.webtoapp.ui.design.motionSchemeFor\n", "")
    t = t.replace("val scheme = remember(durationScale) { motionSchemeFor(durationScale) }", "")
    t = t.replace("WtaMotion.applyScheme(durationScale, scheme)", "WtaMotion.applyScheme(durationScale)")
    t = re.sub(r"^\s*motionScheme\s*=\s*[^,\n]+,?\s*\n", "", t, flags=re.M)
    t = t.replace("val motion = MaterialTheme.motionScheme", "")
    t = t.replace("motion.fastSpatialSpec()", "WtaMotion.fastSpatialSpec()")
    t = t.replace("motion.defaultSpatialSpec()", "WtaMotion.defaultSpatialSpec()")
    t = t.replace("motion.fastEffectsSpec()", "WtaMotion.fastEffectsSpec()")
    t = re.sub(r"MaterialTheme\.motionScheme\.(defaultSpatialSpec|fastSpatialSpec|slowSpatialSpec|defaultEffectsSpec|fastEffectsSpec|slowEffectsSpec)\s*<([^>]+)>\s*\(\)", r"WtaMotion.\1<\2>()", t)
    t = re.sub(r"MaterialTheme\.motionScheme\.(defaultSpatialSpec|fastSpatialSpec|slowSpatialSpec|defaultEffectsSpec|fastEffectsSpec|slowEffectsSpec)\s*\(\)", r"WtaMotion.\1()", t)
    if "WtaMotion." in t and "package com.webtoapp.ui.design" not in t and "import com.webtoapp.ui.design.WtaMotion" not in t:
        t = t.replace("\n\n", "\n\nimport com.webtoapp.ui.design.WtaMotion\n", 1)
    # Older ColorScheme has no surfaceContainer family.
    for prop in ("surfaceContainerLowest", "surfaceContainerHighest", "surfaceContainerHigh", "surfaceContainerLow", "surfaceContainer"):
        t = t.replace("." + prop, ".surfaceVariant")
        t = re.sub(r"(?m)^\s*" + prop + r"\s*=\s*Color\([^\n]*\),?\s*\n", "", t)
    if t != original:
        p.write_text(t, encoding="utf-8")
        changed += 1

compat = root / "com/webtoapp/ui/theme/Material3CompatTypography.kt"
compat.parent.mkdir(parents=True, exist_ok=True)
compat.write_text(typography_compat, encoding="utf-8")
print(f"[shell-ui-compat] transformed {changed} Kotlin files; added emphasized typography compatibility extensions")
