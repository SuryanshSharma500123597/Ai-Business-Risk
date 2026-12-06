// Tokens from the mobile design system: navy surfaces, blue accent, risk colours for severity
// only. Layout follows a rating report: one large score, a scale broken at 25/50/75, ruled rows.

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

const brandNavy = Color(0xFF0B1736);
const brandAmber = Color(0xFFE0A02A);
const chartViolet = Color(0xFF8B7CF6);

class Tones extends ThemeExtension<Tones> {
  const Tones({
    required this.low,
    required this.moderate,
    required this.high,
    required this.critical,
    required this.surfaceHigh,
    required this.border,
    required this.muted,
  });

  final Color low, moderate, high, critical, surfaceHigh, border, muted;

  Color severity(String? value) => switch (value?.toLowerCase()) {
    'low' => low,
    'moderate' => moderate,
    'high' => high,
    'critical' => critical,
    _ => muted,
  };

  @override
  Tones copyWith() => this;

  @override
  Tones lerp(Tones? other, double t) => t < 0.5 || other == null ? this : other;
}

extension ThemeShortcuts on BuildContext {
  Tones get tones => Theme.of(this).extension<Tones>()!;
  ColorScheme get colors => Theme.of(this).colorScheme;
  TextTheme get type => Theme.of(this).textTheme;
}

const tabular = [FontFeature.tabularFigures()];

/// Transparent system bars with icons that contrast with the theme.
SystemUiOverlayStyle systemBars(Brightness brightness) {
  final icons = brightness == Brightness.dark
      ? Brightness.light
      : Brightness.dark;
  return SystemUiOverlayStyle(
    statusBarColor: Colors.transparent,
    statusBarIconBrightness: icons,
    systemNavigationBarColor: Colors.transparent,
    systemNavigationBarIconBrightness: icons,
    systemNavigationBarContrastEnforced: false,
  );
}

ThemeData buildTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final background = Color(dark ? 0xFF0A1224 : 0xFFF4F6FB);
  final surface = Color(dark ? 0xFF111C34 : 0xFFFFFFFF);
  final surfaceHigh = Color(dark ? 0xFF182644 : 0xFFEAEFF8);
  final border = Color(dark ? 0xFF27375C : 0xFFDCE3F0);
  final primary = Color(dark ? 0xFF5B9DFF : 0xFF1D5FD1);
  final onPrimary = Color(dark ? 0xFF06122B : 0xFFFFFFFF);
  final text = Color(dark ? 0xFFE8EEF9 : 0xFF0F1A30);
  final muted = Color(dark ? 0xFF9FB0CD : 0xFF56647F);
  final tones = Tones(
    low: Color(dark ? 0xFF4CC382 : 0xFF1E7B4F),
    moderate: Color(dark ? 0xFFE0A93A : 0xFF8A5A06),
    high: Color(dark ? 0xFFF08A55 : 0xFFB4480F),
    critical: Color(dark ? 0xFFF2666B : 0xFFB91F27),
    surfaceHigh: surfaceHigh,
    border: border,
    muted: muted,
  );

  final scheme = (dark ? const ColorScheme.dark() : const ColorScheme.light())
      .copyWith(
        primary: primary,
        onPrimary: onPrimary,
        secondary: primary,
        onSecondary: onPrimary,
        secondaryContainer: primary.withValues(alpha: 0.18),
        onSecondaryContainer: text,
        surface: surface,
        onSurface: text,
        onSurfaceVariant: muted,
        surfaceContainerHighest: surfaceHigh,
        surfaceContainerHigh: surfaceHigh,
        surfaceContainer: surface,
        surfaceContainerLow: surface,
        outline: border,
        outlineVariant: border,
        error: tones.critical,
        onError: dark ? const Color(0xFF200405) : Colors.white,
      );

  final base = ThemeData(
    brightness: brightness,
    colorScheme: scheme,
    useMaterial3: true,
  );
  final type = base.textTheme
      .apply(bodyColor: text, displayColor: text)
      .copyWith(
        displayLarge: TextStyle(
          fontSize: 44,
          fontWeight: FontWeight.w700,
          color: text,
          height: 1,
          letterSpacing: -1,
          fontFeatures: tabular,
        ),
        headlineSmall: TextStyle(
          fontSize: 24,
          fontWeight: FontWeight.w600,
          color: text,
        ),
        titleMedium: TextStyle(
          fontSize: 17,
          fontWeight: FontWeight.w600,
          color: text,
        ),
        titleSmall: TextStyle(
          fontSize: 14,
          fontWeight: FontWeight.w600,
          color: text,
        ),
        bodyLarge: TextStyle(fontSize: 16, height: 1.4, color: text),
        bodyMedium: TextStyle(fontSize: 14, height: 1.4, color: text),
        bodySmall: TextStyle(fontSize: 12.5, height: 1.4, color: muted),
        labelLarge: TextStyle(
          fontSize: 14,
          fontWeight: FontWeight.w600,
          color: text,
        ),
      );

  OutlineInputBorder field(Color color, [double width = 1]) =>
      OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: color, width: width),
      );
  const buttonShape = RoundedRectangleBorder(
    borderRadius: BorderRadius.all(Radius.circular(12)),
  );

  return base.copyWith(
    scaffoldBackgroundColor: background,
    textTheme: type,
    extensions: [tones],
    appBarTheme: AppBarTheme(
      systemOverlayStyle: systemBars(brightness),
      backgroundColor: background,
      foregroundColor: text,
      elevation: 0,
      scrolledUnderElevation: 0,
      titleTextStyle: type.titleMedium?.copyWith(fontSize: 19),
    ),
    dividerTheme: DividerThemeData(color: border, thickness: 1, space: 1),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: surfaceHigh,
      enabledBorder: field(border),
      border: field(border),
      focusedBorder: field(primary, 2),
      errorBorder: field(tones.critical),
      focusedErrorBorder: field(tones.critical, 2),
      helperMaxLines: 3,
      errorMaxLines: 3,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(64, 48),
        shape: buttonShape,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(64, 48),
        shape: buttonShape,
        side: BorderSide(color: border),
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: surface,
      indicatorColor: primary.withValues(alpha: 0.18),
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: surfaceHigh,
      contentTextStyle: type.bodyMedium,
    ),
  );
}
