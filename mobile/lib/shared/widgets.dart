import 'package:material_ui/material_ui.dart';

import '../core/api_client.dart';
import '../core/format.dart';
import '../core/theme.dart';
import '../data/models.dart';
import 'scope.dart';

/// Loads data, with loading, error, retry and pull-to-refresh handled in one place. Reloads after
/// anything is changed through the repository. The builder returns the list of page children.
class Loader<T> extends StatefulWidget {
  const Loader({
    super.key,
    required this.load,
    required this.builder,
    this.padding,
  });

  final Future<T> Function() load;
  final List<Widget> Function(BuildContext context, T data, VoidCallback reload)
  builder;
  final EdgeInsets? padding;

  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  T? _data;
  Object? _error;
  bool _loading = true;
  int _request = 0;
  ValueNotifier<int>? _revision;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_revision == null) {
      _revision = AppScope.of(context).repo.revision..addListener(_load);
      _load();
    }
  }

  @override
  void dispose() {
    _revision?.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    final request = ++_request;
    if (mounted) setState(() => _loading = true);
    try {
      final data = await widget.load();
      if (!mounted || request != _request) return;
      setState(() {
        _data = data;
        _error = null;
        _loading = false;
      });
    } catch (error) {
      if (!mounted || request != _request) return;
      setState(() {
        _error = error;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    if (data == null) {
      return _loading
          ? const LoadingView()
          : Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(24),
                child: ErrorView(error: _error!, onRetry: _load),
              ),
            );
    }
    // The progress line sits outside the page, so a reload never shifts the page's children.
    return Column(
      children: [
        SizedBox(
          height: 2,
          child: _loading ? const LinearProgressIndicator(minHeight: 2) : null,
        ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _load,
            child: PageBody(
              padding: widget.padding,
              children: [
                if (_error != null)
                  Notice(
                    tone: NoticeTone.error,
                    text:
                        'Could not refresh: ${describeError(_error!)} Showing the last loaded data.',
                  ),
                ...widget.builder(context, data, _load),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

/// A scrolling page with even spacing, kept readable on wide screens. Every child stays built, so
/// typed values and results are not lost when they scroll out of view.
class PageBody extends StatelessWidget {
  const PageBody({super.key, required this.children, this.padding});

  final List<Widget> children;
  final EdgeInsets? padding;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final side = constraints.maxWidth > 680
          ? (constraints.maxWidth - 648) / 2
          : 16.0;
      return SingleChildScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
        padding: padding ?? EdgeInsets.fromLTRB(side, 12, side, 32),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 12,
          children: children,
        ),
      );
    },
  );
}

String describeError(Object error) =>
    error is ApiException ? error.describe() : 'Something went wrong.';

class LoadingView extends StatelessWidget {
  const LoadingView({super.key, this.label = 'Loading'});

  final String label;

  @override
  Widget build(BuildContext context) => Semantics(
    label: label,
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final height in const [96.0, 56.0, 56.0])
            Container(
              height: height,
              margin: const EdgeInsets.only(bottom: 12),
              decoration: BoxDecoration(
                color: context.tones.surfaceHigh,
                borderRadius: BorderRadius.circular(12),
              ),
            ),
          const LinearProgressIndicator(minHeight: 2),
        ],
      ),
    ),
  );
}

class ErrorView extends StatelessWidget {
  const ErrorView({super.key, required this.error, this.onRetry});

  final Object error;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final offline =
        error is ApiException && (error as ApiException).isConnection;
    return MessageView(
      icon: offline ? Icons.cloud_off_outlined : Icons.error_outline,
      title: offline ? 'Server not reachable' : 'Could not load this',
      message: describeError(error),
      action: onRetry == null
          ? null
          : FilledButton(onPressed: onRetry, child: const Text('Retry')),
    );
  }
}

class MessageView extends StatelessWidget {
  const MessageView({
    super.key,
    required this.icon,
    required this.title,
    this.message,
    this.action,
  });

  final IconData icon;
  final String title;
  final String? message;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 24, horizontal: 8),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 36, color: context.tones.muted),
        const SizedBox(height: 12),
        Text(
          title,
          style: context.type.titleMedium,
          textAlign: TextAlign.center,
        ),
        if (message != null) ...[
          const SizedBox(height: 6),
          Text(
            message!,
            style: context.type.bodySmall,
            textAlign: TextAlign.center,
          ),
        ],
        if (action != null) ...[const SizedBox(height: 16), action!],
      ],
    ),
  );
}

enum NoticeTone { info, warn, error }

/// A caveat or problem, marked by a left rule and an icon (never colour alone).
class Notice extends StatelessWidget {
  const Notice({
    super.key,
    required this.text,
    this.tone = NoticeTone.info,
    this.title,
  });

  final String text;
  final String? title;
  final NoticeTone tone;

  @override
  Widget build(BuildContext context) {
    final color = switch (tone) {
      NoticeTone.info => context.colors.primary,
      NoticeTone.warn => context.tones.moderate,
      NoticeTone.error => context.tones.critical,
    };
    return Container(
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        border: Border(left: BorderSide(color: color, width: 3)),
      ),
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            tone == NoticeTone.info
                ? Icons.info_outline
                : Icons.warning_amber_rounded,
            size: 18,
            color: color,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (title != null) Text(title!, style: context.type.labelLarge),
                Text(
                  text,
                  style: context.type.bodySmall?.copyWith(
                    color: context.colors.onSurface,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// A sheet: surface, thin border, optional heading with a short description.
class Section extends StatelessWidget {
  const Section({
    super.key,
    this.title,
    this.subtitle,
    this.trailing,
    required this.children,
    this.onTap,
  });

  final String? title, subtitle;
  final Widget? trailing;
  final List<Widget> children;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: context.colors.surface,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(16),
      side: BorderSide(color: context.tones.border),
    ),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (title != null) ...[
              Row(
                children: [
                  Expanded(
                    child: Semantics(
                      header: true,
                      child: Text(title!, style: context.type.titleMedium),
                    ),
                  ),
                  ?trailing,
                ],
              ),
              if (subtitle != null)
                Text(subtitle!, style: context.type.bodySmall),
              const SizedBox(height: 12),
            ],
            ...children,
          ],
        ),
      ),
    ),
  );
}

/// Label on the left, figure on the right.
class FigureRow extends StatelessWidget {
  const FigureRow(this.name, this.value, {super.key, this.note});

  final String name, value;
  final String? note;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 6),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(name),
              if (note != null) Text(note!, style: context.type.bodySmall),
            ],
          ),
        ),
        const SizedBox(width: 12),
        Flexible(
          child: Text(
            value,
            textAlign: TextAlign.right,
            style: context.type.labelLarge?.copyWith(fontFeatures: tabular),
          ),
        ),
      ],
    ),
  );
}

class Tag extends StatelessWidget {
  const Tag(this.text, {super.key, this.color});

  final String text;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final tone = color ?? context.tones.muted;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
      decoration: BoxDecoration(
        color: tone.withValues(alpha: 0.16),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        text,
        style: context.type.bodySmall?.copyWith(
          color: tone,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}

/// The API's severity word in its colour. The word is always shown.
class SeverityChip extends StatelessWidget {
  const SeverityChip(this.severity, {super.key});

  final String? severity;

  @override
  Widget build(BuildContext context) => severity == null
      ? const Tag('Not available')
      : Tag(label(severity!), color: context.tones.severity(severity));
}

const _statusWords = {
  'needs_review': 'Needs review',
  'awaiting_confirmation': 'Awaiting confirmation',
  'not_breached': 'Not breached',
  'unevaluable': 'Cannot be evaluated',
};

class StatusTag extends StatelessWidget {
  const StatusTag(this.status, {super.key});

  final String status;

  @override
  Widget build(BuildContext context) => Tag(
    _statusWords[status] ?? label(status),
    color: switch (status) {
      'completed' || 'validated' || 'not_breached' => context.tones.low,
      'needs_review' || 'awaiting_confirmation' => context.tones.moderate,
      'failed' || 'breached' => context.tones.critical,
      'running' || 'pending' => context.colors.primary,
      _ => context.tones.muted,
    },
  );
}

/// A score 0-100 on a track broken at the band boundaries 25, 50 and 75.
class ScoreScale extends StatelessWidget {
  const ScoreScale(this.score, {super.key, this.severity});

  final double? score;
  final String? severity;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: SizedBox(
      height: 10,
      child: CustomPaint(
        size: Size.infinite,
        painter: _ScalePainter(
          score,
          context.tones.severity(severity),
          context.tones.border,
        ),
      ),
    ),
  );
}

class _ScalePainter extends CustomPainter {
  _ScalePainter(this.score, this.color, this.track);

  final double? score;
  final Color color, track;

  @override
  void paint(Canvas canvas, Size size) {
    const gap = 3.0;
    final segment = (size.width - 3 * gap) / 4;
    final paint = Paint();
    for (var i = 0; i < 4; i++) {
      final left = i * (segment + gap);
      final rect = Rect.fromLTWH(left, 3, segment, 4);
      canvas.drawRect(rect, paint..color = track);
      final value = score;
      if (value == null) continue;
      final filled = ((value - i * 25) / 25).clamp(0.0, 1.0);
      if (filled > 0) {
        canvas.drawRect(
          Rect.fromLTWH(left, 3, segment * filled, 4),
          paint..color = color,
        );
      }
    }
  }

  @override
  bool shouldRepaint(_ScalePainter old) =>
      old.score != score || old.color != color || old.track != track;
}

/// One dimension or factor: name, severity, score and its place on the scale.
class ScoreRow extends StatelessWidget {
  const ScoreRow({
    super.key,
    required this.name,
    required this.score,
    this.range,
    this.severity,
    this.note,
    this.onTap,
  });

  final String name;
  final double? score;
  final String? severity, note;
  final PossibleRange? range;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => InkWell(
    onTap: onTap,
    child: Semantics(
      label:
          '$name, score ${fmtScore(score)} out of 100, ${categoryText(severity, range)}',
      excludeSemantics: true,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(name, style: context.type.titleSmall),
                      Text(
                        categoryText(severity, range),
                        style: context.type.bodySmall?.copyWith(
                          color: context.tones.severity(severity),
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 10),
                Text(
                  fmtScore(score),
                  softWrap: false,
                  style: context.type.titleMedium?.copyWith(
                    fontSize: 20,
                    fontFeatures: tabular,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            ScoreScale(score, severity: severity),
            if (rangeText(range) case final text?)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(text, style: context.type.bodySmall),
              ),
            if (note != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(note!, style: context.type.bodySmall),
              ),
          ],
        ),
      ),
    ),
  );
}

/// A tappable row that opens another screen.
class LinkRow extends StatelessWidget {
  const LinkRow({
    super.key,
    required this.icon,
    required this.title,
    this.subtitle,
    this.trailing,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String? subtitle;
  final Widget? trailing;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => ListTile(
    contentPadding: EdgeInsets.zero,
    leading: Icon(icon, color: context.colors.primary),
    title: Text(title, style: context.type.titleSmall),
    subtitle: subtitle == null
        ? null
        : Text(subtitle!, style: context.type.bodySmall),
    trailing: trailing ?? const Icon(Icons.chevron_right),
    enabled: onTap != null,
    onTap: onTap,
  );
}

/// A button that disables itself and shows progress while its request is in flight, so a slow
/// server cannot receive the same submission twice.
class BusyButton extends StatefulWidget {
  const BusyButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.outlined = false,
    this.onError,
  });

  final String label;
  final Future<void> Function()? onPressed;
  final bool outlined;

  /// Shows the error elsewhere; by default it appears in a snack bar.
  final void Function(Object error)? onError;

  @override
  State<BusyButton> createState() => _BusyButtonState();
}

class _BusyButtonState extends State<BusyButton> {
  bool _busy = false;

  Future<void> _run() async {
    setState(() => _busy = true);
    try {
      await widget.onPressed!();
    } catch (error) {
      if (!mounted) return;
      if (widget.onError != null) {
        widget.onError!(error);
      } else {
        toast(context, describeError(error));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final action = _busy || widget.onPressed == null ? null : _run;
    final child = _busy
        ? const SizedBox.square(
            dimension: 18,
            child: CircularProgressIndicator(strokeWidth: 2),
          )
        : Text(widget.label, textAlign: TextAlign.center);
    return widget.outlined
        ? OutlinedButton(onPressed: action, child: child)
        : FilledButton(onPressed: action, child: child);
  }
}

Future<bool> confirmDialog(
  BuildContext context, {
  required String title,
  required String message,
  required String action,
  bool destructive = false,
}) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: destructive
                ? FilledButton.styleFrom(
                    backgroundColor: context.colors.error,
                    foregroundColor: context.colors.onError,
                  )
                : null,
            onPressed: () => Navigator.pop(context, true),
            child: Text(action),
          ),
        ],
      ),
    ) ??
    false;

/// Seven sides, one per risk dimension: the product mark shared with the website.
class BrandMark extends StatelessWidget {
  const BrandMark({super.key, this.size = 28});

  final double size;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size.square(size), painter: _MarkPainter());
}

class _MarkPainter extends CustomPainter {
  static const _points = [
    Offset(10, 0.5),
    Offset(17.4, 4.1),
    Offset(19.3, 12.1),
    Offset(14.1, 18.6),
    Offset(5.9, 18.6),
    Offset(0.7, 12.1),
    Offset(2.6, 4.1),
  ];

  @override
  void paint(Canvas canvas, Size size) {
    final path = Path()
      ..addPolygon([for (final p in _points) p * (size.width / 20)], true);
    canvas.drawPath(path, Paint()..color = brandAmber);
  }

  @override
  bool shouldRepaint(_MarkPainter old) => false;
}
