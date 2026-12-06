import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../core/format.dart';
import '../core/theme.dart';
import '../data/models.dart';

/// Composite score on a half circle with the four backend bands behind it.
class RiskGauge extends StatelessWidget {
  const RiskGauge({
    super.key,
    required this.score,
    required this.severity,
    this.range,
  });

  final double? score;
  final String? severity;
  final PossibleRange? range;

  @override
  Widget build(BuildContext context) {
    final tones = context.tones;
    return Semantics(
      label:
          'Composite risk score ${fmtScore(score)} out of 100, ${categoryText(severity, range)}. '
          'Higher means more risk.',
      excludeSemantics: true,
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 280),
          child: AspectRatio(
            aspectRatio: 1.75,
            child: CustomPaint(
              painter: _GaugePainter(
                score: score,
                active: tones.severity(severity),
                bands: [tones.low, tones.moderate, tones.high, tones.critical],
              ),
              child: Align(
                alignment: Alignment.bottomCenter,
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(fmtScore(score), style: context.type.displayLarge),
                      Text(
                        categoryText(severity, range),
                        style: context.type.titleSmall?.copyWith(
                          color: tones.severity(severity),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _GaugePainter extends CustomPainter {
  _GaugePainter({
    required this.score,
    required this.active,
    required this.bands,
  });

  final double? score;
  final Color active;
  final List<Color> bands;

  @override
  void paint(Canvas canvas, Size size) {
    final radius = math.min(size.width / 2, size.height) - 8;
    final rect = Rect.fromCircle(
      center: Offset(size.width / 2, radius + 8),
      radius: radius,
    );
    const gap = 0.025;
    final paint = Paint()..style = PaintingStyle.stroke;
    for (var i = 0; i < 4; i++) {
      canvas.drawArc(
        rect,
        math.pi + i * math.pi / 4 + gap / 2,
        math.pi / 4 - gap,
        false,
        paint
          ..color = bands[i].withValues(alpha: 0.25)
          ..strokeWidth = 10,
      );
    }
    final value = score;
    if (value == null) return;
    final sweep = math.pi * (value.clamp(0, 100) / 100);
    canvas.drawArc(
      rect,
      math.pi,
      sweep,
      false,
      paint
        ..color = active
        ..strokeWidth = 10,
    );
    final angle = math.pi + sweep;
    final direction = Offset(math.cos(angle), math.sin(angle));
    canvas.drawLine(
      rect.center + direction * (radius - 13),
      rect.center + direction * (radius + 8),
      paint
        ..color = active
        ..strokeWidth = 3,
    );
  }

  @override
  bool shouldRepaint(_GaugePainter old) =>
      old.score != score || old.active != active;
}

typedef Series = ({
  String name,
  Color color,
  List<double?> values,
  bool dashed,
});

/// Lines over a shared x axis. Touch to read the exact values of one point.
class LineChart extends StatefulWidget {
  const LineChart({
    super.key,
    required this.series,
    required this.labels,
    required this.axisTitle,
  });

  final List<Series> series;
  final List<String> labels;
  final String axisTitle;

  @override
  State<LineChart> createState() => _LineChartState();
}

class _LineChartState extends State<LineChart> {
  int? _selected;

  @override
  Widget build(BuildContext context) {
    final count = widget.labels.length;
    final all = [for (final s in widget.series) ...s.values.nonNulls];
    if (count < 2 || all.isEmpty) {
      return Text(
        'Not enough points for a chart.',
        style: context.type.bodySmall,
      );
    }
    final index = (_selected ?? count - 1).clamp(0, count - 1);
    void select(double x, double width) => setState(
      () => _selected = (x / width * (count - 1)).round().clamp(0, count - 1),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(widget.axisTitle, style: context.type.bodySmall),
        const SizedBox(height: 4),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text(
              'Top ${fmtCompact(all.reduce(math.max))}',
              style: context.type.bodySmall,
            ),
            Text(
              'Bottom ${fmtCompact(all.reduce(math.min))}',
              style: context.type.bodySmall,
            ),
          ],
        ),
        LayoutBuilder(
          builder: (context, constraints) => GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTapDown: (d) => select(d.localPosition.dx, constraints.maxWidth),
            onHorizontalDragUpdate: (d) =>
                select(d.localPosition.dx, constraints.maxWidth),
            child: SizedBox(
              height: 170,
              child: CustomPaint(
                size: Size.infinite,
                painter: _LinePainter(
                  widget.series,
                  count,
                  index,
                  context.tones.border,
                ),
              ),
            ),
          ),
        ),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text(widget.labels.first, style: context.type.bodySmall),
            Text(widget.labels.last, style: context.type.bodySmall),
          ],
        ),
        const SizedBox(height: 8),
        Text(
          '${widget.labels[index]} (touch the chart to move)',
          style: context.type.bodySmall,
        ),
        for (final s in widget.series)
          Row(
            children: [
              Container(width: 14, height: s.dashed ? 2 : 4, color: s.color),
              const SizedBox(width: 8),
              Expanded(child: Text(s.name, style: context.type.bodySmall)),
              Text(
                fmtNumber(index < s.values.length ? s.values[index] : null, 0),
                style: context.type.labelLarge?.copyWith(fontFeatures: tabular),
              ),
            ],
          ),
      ],
    );
  }
}

class _LinePainter extends CustomPainter {
  _LinePainter(this.series, this.count, this.selected, this.grid);

  final List<Series> series;
  final int count, selected;
  final Color grid;

  @override
  void paint(Canvas canvas, Size size) {
    final all = [for (final s in series) ...s.values.nonNulls];
    var low = all.reduce(math.min);
    var high = all.reduce(math.max);
    if (high == low) {
      high += 1;
      low -= 1;
    }
    double x(int i) => size.width * i / (count - 1);
    double y(double v) =>
        4 + (size.height - 8) * (1 - (v - low) / (high - low));

    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..color = grid;
    for (var i = 0; i <= 4; i++) {
      final dy = 4 + (size.height - 8) * i / 4;
      canvas.drawLine(Offset(0, dy), Offset(size.width, dy), paint);
    }
    canvas.drawLine(
      Offset(x(selected), 0),
      Offset(x(selected), size.height),
      paint,
    );

    for (final s in series) {
      paint
        ..color = s.color
        ..strokeWidth = 2;
      Offset? previous;
      for (var i = 0; i < s.values.length && i < count; i++) {
        final value = s.values[i];
        // A missing point breaks the line; it is never drawn as zero.
        if (value == null) {
          previous = null;
          continue;
        }
        final point = Offset(x(i), y(value));
        if (previous != null) {
          s.dashed
              ? _dashed(canvas, previous, point, paint)
              : canvas.drawLine(previous, point, paint);
        }
        previous = point;
        if (i == selected) {
          canvas.drawCircle(point, 4, Paint()..color = s.color);
        }
      }
    }
  }

  void _dashed(Canvas canvas, Offset from, Offset to, Paint paint) {
    final length = (to - from).distance;
    if (length == 0) return;
    final step = (to - from) / length;
    for (var d = 0.0; d < length; d += 10) {
      canvas.drawLine(
        from + step * d,
        from + step * math.min(d + 6, length),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(_LinePainter old) =>
      old.series != series || old.selected != selected;
}

/// Horizontal bars. Negative values grow left of a centre line when any value is negative.
class BarList extends StatelessWidget {
  const BarList({super.key, required this.bars, this.digits = 2});

  final List<({String name, double? value, Color color, String? note})> bars;
  final int digits;

  @override
  Widget build(BuildContext context) {
    final values = [for (final b in bars) b.value ?? 0.0];
    final largest = values.fold(0.0, (m, v) => math.max(m, v.abs()));
    final signed = values.any((v) => v < 0);
    return Column(
      children: [
        for (final bar in bars)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(child: Text(bar.name)),
                    Text(
                      bar.value == null
                          ? 'Not available'
                          : fmtNumber(bar.value, digits),
                      style: context.type.labelLarge?.copyWith(
                        fontFeatures: tabular,
                      ),
                    ),
                  ],
                ),
                if (bar.note != null)
                  Text(bar.note!, style: context.type.bodySmall),
                const SizedBox(height: 4),
                ExcludeSemantics(
                  child: LayoutBuilder(
                    builder: (context, constraints) {
                      final room = signed
                          ? constraints.maxWidth / 2
                          : constraints.maxWidth;
                      final value = bar.value ?? 0;
                      final width = largest == 0
                          ? 0.0
                          : room * value.abs() / largest;
                      return SizedBox(
                        height: 8,
                        child: Stack(
                          children: [
                            Positioned.fill(
                              child: ColoredBox(
                                color: context.tones.surfaceHigh,
                              ),
                            ),
                            Positioned(
                              left: !signed
                                  ? 0
                                  : (value < 0 ? room - width : room),
                              width: width,
                              top: 0,
                              bottom: 0,
                              child: ColoredBox(color: bar.color),
                            ),
                          ],
                        ),
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}
