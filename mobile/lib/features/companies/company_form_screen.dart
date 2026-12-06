import 'package:material_ui/material_ui.dart';

import '../../data/models.dart';
import '../../core/format.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import 'company_screen.dart';

/// Frozen generator limits (backend/data_engine/contracts.py SyntheticCompanyConfig).
const periodLimits = {'monthly': (12, 36), 'annual': (3, 10)};

/// Creates a company, or edits the name and description of an existing one.
class CompanyFormScreen extends StatefulWidget {
  const CompanyFormScreen({super.key, this.company});

  final CompanyDetail? company;

  @override
  State<CompanyFormScreen> createState() => _CompanyFormScreenState();
}

class _CompanyFormScreenState extends State<CompanyFormScreen> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.company?.name);
  late final _description = TextEditingController(
    text: widget.company?.description,
  );
  final _periods = TextEditingController(text: '24');
  final _growth = TextEditingController(text: '0.5');
  final _seed = TextEditingController(text: '1001');
  String _sector = 'manufacturing';
  String _currency = 'INR';
  String _origin = 'manual';
  String _size = 'medium';
  String _health = 'stable';
  String _frequency = 'monthly';
  String _concentration = 'moderate';
  String? _error;

  bool get _editing => widget.company != null;

  @override
  void dispose() {
    for (final c in [_name, _description, _periods, _growth, _seed]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() => _error = null);
    if (!_form.currentState!.validate()) return;
    final repo = AppScope.of(context).repo;
    final navigator = Navigator.of(context);
    final description = _description.text.trim();
    if (_editing) {
      await repo.updateCompany(widget.company!.id, {
        'name': _name.text.trim(),
        'description': description.isEmpty ? null : description,
      });
      navigator.pop();
      return;
    }
    final created = await repo.createCompany({
      'name': _name.text.trim(),
      'sector': _sector,
      'currency': _currency,
      if (description.isNotEmpty) 'description': description,
      'data_origin': _origin,
      if (_origin == 'synthetic')
        'generator_config': {
          'size': _size,
          'health': _health,
          'periods': int.parse(_periods.text),
          'frequency': _frequency,
          'growth_drift_monthly_pct': double.parse(_growth.text),
          'concentration': _concentration,
          'seed': int.parse(_seed.text),
        },
    });
    await navigator.pushReplacement(
      MaterialPageRoute(builder: (_) => CompanyScreen(companyId: created.id)),
    );
  }

  Widget _choice(
    String name,
    String value,
    List<String> options,
    ValueChanged<String> onChanged, {
    String Function(String)? show,
  }) {
    return DropdownButtonFormField<String>(
      key: Key('choice-$name'),
      initialValue: value,
      isExpanded: true,
      decoration: InputDecoration(labelText: name),
      items: [
        for (final o in options)
          DropdownMenuItem(value: o, child: Text((show ?? label)(o))),
      ],
      onChanged: (v) => setState(() => onChanged(v!)),
    );
  }

  @override
  Widget build(BuildContext context) {
    final (min, max) = periodLimits[_frequency]!;
    return Scaffold(
      appBar: AppBar(title: Text(_editing ? 'Edit company' : 'Add company')),
      body: Form(
        key: _form,
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 12,
            children: [
              if (!_editing)
                SegmentedButton<String>(
                  segments: const [
                    ButtonSegment(value: 'manual', label: Text('My figures')),
                    ButtonSegment(value: 'synthetic', label: Text('Synthetic')),
                  ],
                  selected: {_origin},
                  onSelectionChanged: (v) => setState(() => _origin = v.first),
                ),
              if (!_editing && _origin == 'synthetic')
                const Notice(
                  text:
                      'Generated, invented financials for demonstration. The same settings and '
                      'seed always give the same data.',
                ),
              TextFormField(
                key: const Key('company-name'),
                controller: _name,
                maxLength: 255,
                decoration: const InputDecoration(
                  labelText: 'Name',
                  counterText: '',
                ),
                validator: (v) =>
                    (v ?? '').trim().isEmpty ? 'Enter a company name.' : null,
              ),
              if (!_editing) ...[
                _choice(
                  'Sector',
                  _sector,
                  const ['manufacturing', 'retail', 'services_saas'],
                  (v) => _sector = v,
                  show: sectorLabel,
                ),
                _choice(
                  'Currency',
                  _currency,
                  const ['INR', 'USD', 'EUR'],
                  (v) => _currency = v,
                  show: (v) => v,
                ),
              ],
              TextFormField(
                controller: _description,
                maxLength: 1000,
                minLines: 1,
                maxLines: 4,
                decoration: const InputDecoration(
                  labelText: 'Description (optional)',
                ),
              ),
              if (!_editing && _origin == 'synthetic') ...[
                _choice('Size', _size, const [
                  'small',
                  'medium',
                  'large',
                ], (v) => _size = v),
                _choice('Financial health', _health, const [
                  'healthy',
                  'stable',
                  'stressed',
                ], (v) => _health = v),
                _choice('Frequency', _frequency, const ['monthly', 'annual'], (
                  v,
                ) {
                  _frequency = v;
                  _periods.text = v == 'monthly' ? '24' : '5';
                }),
                _choice('Customer concentration', _concentration, const [
                  'dispersed',
                  'moderate',
                  'concentrated',
                ], (v) => _concentration = v),
                TextFormField(
                  controller: _periods,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: 'Number of periods ($min to $max)',
                  ),
                  validator: (v) {
                    final n = int.tryParse(v ?? '');
                    return n == null || n < min || n > max
                        ? 'Enter $min to $max.'
                        : null;
                  },
                ),
                TextFormField(
                  controller: _growth,
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                    signed: true,
                  ),
                  decoration: const InputDecoration(
                    labelText: 'Monthly growth drift, % (-3 to 3)',
                  ),
                  validator: (v) {
                    final n = double.tryParse(v ?? '');
                    return n == null || n < -3 || n > 3
                        ? 'Enter -3 to 3.'
                        : null;
                  },
                ),
                TextFormField(
                  controller: _seed,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Seed'),
                  validator: (v) => (int.tryParse(v ?? '') ?? -1) < 0
                      ? 'Enter a whole number, 0 or more.'
                      : null,
                ),
              ],
              if (_error != null) Notice(text: _error!, tone: NoticeTone.error),
              BusyButton(
                label: _editing ? 'Save changes' : 'Create company',
                onPressed: _submit,
                onError: (e) => setState(() => _error = describeError(e)),
              ),
              const SizedBox(height: 24),
            ],
          ),
        ),
      ),
    );
  }
}
