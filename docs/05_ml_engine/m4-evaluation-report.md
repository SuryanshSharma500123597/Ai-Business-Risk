# Stage 3 M4: anomaly-method evaluation report

Synthetic data only. This says nothing about real-world detection, and an anomaly is not financial distress.

- Protocol: SHA-256 `af778026f82eaca9cff8b89b2acfcbc793eb928acdbcdd0d936262077881b23c`.
- Code commit: `bc3e9e7ffa261482901de17d535ffa98feea6fb4`.
- Hashed files with uncommitted changes: none.
- Versions: python 3.12.10, numpy 2.5.3, pandas 3.0.6, scikit-learn 1.9.1.
- Clarifications and deviations are recorded in [m4-protocol-freeze-record.md](m4-protocol-freeze-record.md).

## Verdict (36 months, six injected scenarios pooled)

**Isolation Forest better.**

No verdict changes the application. Isolation Forest stays the main detector, labelled experimental and off by default, until the owner decides otherwise.

## 36 months (primary)

630 series, 0 failed. Periods removed from month 9 onwards for an incomplete row: 187, of which labelled: 3.

### Injected series (share of labelled periods: 0.108)

| Measure | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| precision | 0.604 (n=540) | 0.165 (n=540) | 0.439 [0.428, 0.450] |
| recall | 0.972 (n=540) | 0.999 (n=540) | -0.027 [-0.040, -0.016] |
| f1 | 0.743 (n=540) | 0.282 (n=540) | 0.461 [0.450, 0.473] |
| fpr | 0.078 (n=540) | 0.629 (n=540) | -0.551 [-0.570, -0.532] |
| pr_auc | 0.956 (n=540) | 0.642 (n=540) | 0.315 [0.293, 0.335] |
| event_detected | 1.000 (n=540) | 1.000 (n=540) | 0.000 [0.000, 0.000] |
| delay_months | 0.000 (n=540) | 0.000 (n=540) | 0.000 [0.000, 0.000] |
| false_flags_after_share | 0.435 (n=540) | 0.101 (n=540) | 0.334 [0.304, 0.366] |

### Clean series

| Measure | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| flagged_share | 0.164 (n=90) | 0.671 (n=90) | -0.508 [-0.529, -0.487] |
| any_flag | 1.000 (n=90) | 1.000 (n=90) | 0.000 [0.000, 0.000] |

### By scenario (descriptive only)

**clean, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.164 (n=90) | 0.671 (n=90) |
| any_flag | 1.000 (n=90) | 1.000 (n=90) |

**cost_mild, injected** (labelled share 0.109)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.609 (n=90) | 0.163 (n=90) |
| recall | 0.985 (n=90) | 1.000 (n=90) |
| f1 | 0.752 (n=90) | 0.280 (n=90) |
| fpr | 0.078 (n=90) | 0.638 (n=90) |
| pr_auc | 0.976 (n=90) | 0.645 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.494 (n=90) | 0.101 (n=90) |

**cost_strong, injected** (labelled share 0.109)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.618 (n=90) | 0.164 (n=90) |
| recall | 1.000 (n=90) | 1.000 (n=90) |
| f1 | 0.763 (n=90) | 0.281 (n=90) |
| fpr | 0.076 (n=90) | 0.633 (n=90) |
| pr_auc | 0.997 (n=90) | 0.640 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.567 (n=90) | 0.100 (n=90) |

**margin_mild, injected** (labelled share 0.109)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.615 (n=90) | 0.172 (n=90) |
| recall | 1.000 (n=90) | 1.000 (n=90) |
| f1 | 0.761 (n=90) | 0.293 (n=90) |
| fpr | 0.077 (n=90) | 0.600 (n=90) |
| pr_auc | 0.982 (n=90) | 0.662 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.561 (n=90) | 0.097 (n=90) |

**margin_strong, injected** (labelled share 0.109)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.617 (n=90) | 0.170 (n=90) |
| recall | 1.000 (n=90) | 1.000 (n=90) |
| f1 | 0.762 (n=90) | 0.290 (n=90) |
| fpr | 0.076 (n=90) | 0.607 (n=90) |
| pr_auc | 0.989 (n=90) | 0.645 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.567 (n=90) | 0.096 (n=90) |

**receivable_mild, injected** (labelled share 0.108)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.569 (n=90) | 0.157 (n=90) |
| recall | 0.900 (n=90) | 0.993 (n=90) |
| f1 | 0.696 (n=90) | 0.270 (n=90) |
| fpr | 0.083 (n=90) | 0.658 (n=90) |
| pr_auc | 0.866 (n=90) | 0.613 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.152 (n=90) | 0.102 (n=90) |

**receivable_strong, injected** (labelled share 0.108)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.594 (n=90) | 0.163 (n=90) |
| recall | 0.944 (n=90) | 1.000 (n=90) |
| f1 | 0.728 (n=90) | 0.279 (n=90) |
| fpr | 0.079 (n=90) | 0.639 (n=90) |
| pr_auc | 0.929 (n=90) | 0.647 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.269 (n=90) | 0.110 (n=90) |

### By sector (descriptive only)

**manufacturing, injected** (labelled share 0.107)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.600 (n=180) | 0.165 (n=180) |
| recall | 0.987 (n=180) | 0.998 (n=180) |
| f1 | 0.746 (n=180) | 0.282 (n=180) |
| fpr | 0.079 (n=180) | 0.620 (n=180) |
| pr_auc | 0.972 (n=180) | 0.663 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.000 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.439 (n=180) | 0.102 (n=180) |

**manufacturing, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.171 (n=30) | 0.673 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**retail, injected** (labelled share 0.107)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.596 (n=180) | 0.161 (n=180) |
| recall | 0.944 (n=180) | 1.000 (n=180) |
| f1 | 0.729 (n=180) | 0.277 (n=180) |
| fpr | 0.078 (n=180) | 0.640 (n=180) |
| pr_auc | 0.930 (n=180) | 0.635 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.000 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.447 (n=180) | 0.105 (n=180) |

**retail, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.155 (n=30) | 0.658 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**services_saas, injected** (labelled share 0.111)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.615 (n=180) | 0.169 (n=180) |
| recall | 0.983 (n=180) | 0.998 (n=180) |
| f1 | 0.756 (n=180) | 0.288 (n=180) |
| fpr | 0.077 (n=180) | 0.627 (n=180) |
| pr_auc | 0.968 (n=180) | 0.628 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.000 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.419 (n=180) | 0.096 (n=180) |

**services_saas, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.166 (n=30) | 0.683 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

### By health (descriptive only)

**healthy, injected** (labelled share 0.107)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.590 (n=180) | 0.163 (n=180) |
| recall | 0.965 (n=180) | 0.998 (n=180) |
| f1 | 0.732 (n=180) | 0.280 (n=180) |
| fpr | 0.081 (n=180) | 0.629 (n=180) |
| pr_auc | 0.952 (n=180) | 0.642 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.000 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.412 (n=180) | 0.103 (n=180) |

**healthy, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.167 (n=30) | 0.662 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**stable, injected** (labelled share 0.107)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.604 (n=180) | 0.164 (n=180) |
| recall | 0.978 (n=180) | 1.000 (n=180) |
| f1 | 0.746 (n=180) | 0.281 (n=180) |
| fpr | 0.078 (n=180) | 0.626 (n=180) |
| pr_auc | 0.971 (n=180) | 0.650 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.000 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.448 (n=180) | 0.102 (n=180) |

**stable, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.163 (n=30) | 0.671 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**stressed, injected** (labelled share 0.111)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.617 (n=180) | 0.167 (n=180) |
| recall | 0.972 (n=180) | 0.998 (n=180) |
| f1 | 0.753 (n=180) | 0.286 (n=180) |
| fpr | 0.076 (n=180) | 0.633 (n=180) |
| pr_auc | 0.946 (n=180) | 0.634 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.000 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.444 (n=180) | 0.098 (n=180) |

**stressed, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.162 (n=30) | 0.681 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

## 24 months (secondary)

630 series, 0 failed. Periods removed from month 9 onwards for an incomplete row: 95, of which labelled: 1.

### Injected series (share of labelled periods: 0.190)

| Measure | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| precision | 0.866 (n=540) | 0.315 (n=540) | 0.550 [0.525, 0.575] |
| recall | 0.844 (n=540) | 0.999 (n=540) | -0.155 [-0.183, -0.128] |
| f1 | 0.853 (n=540) | 0.474 (n=540) | 0.378 [0.349, 0.406] |
| fpr | 0.030 (n=540) | 0.546 (n=540) | -0.516 [-0.546, -0.486] |
| pr_auc | 0.919 (n=540) | 0.784 (n=540) | 0.136 [0.113, 0.159] |
| event_detected | 0.993 (n=540) | 1.000 (n=540) | -0.007 [-0.017, 0.000] |
| delay_months | 0.039 (n=536; 4 not defined) | 0.000 (n=540) | 0.039 [0.015, 0.067] |
| false_flags_after_share | 0.463 (n=175; 365 not defined) | 0.248 (n=540) | 0.215 [0.102, 0.322] |

### Clean series

| Measure | Isolation Forest | Rule | Difference (95% interval) |
|---|---|---|---|
| flagged_share | 0.164 (n=90) | 0.619 (n=90) | -0.455 [-0.484, -0.426] |
| any_flag | 1.000 (n=90) | 1.000 (n=90) | 0.000 [0.000, 0.000] |

### By scenario (descriptive only)

**clean, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.164 (n=90) | 0.619 (n=90) |
| any_flag | 1.000 (n=90) | 1.000 (n=90) |

**cost_mild, injected** (labelled share 0.190)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.867 (n=90) | 0.312 (n=90) |
| recall | 0.852 (n=90) | 1.000 (n=90) |
| f1 | 0.858 (n=90) | 0.471 (n=90) |
| fpr | 0.031 (n=90) | 0.552 (n=90) |
| pr_auc | 0.932 (n=90) | 0.798 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.011 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.581 (n=31; 59 not defined) | 0.239 (n=90) |

**cost_strong, injected** (labelled share 0.190)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.946 (n=90) | 0.314 (n=90) |
| recall | 0.937 (n=90) | 1.000 (n=90) |
| f1 | 0.941 (n=90) | 0.473 (n=90) |
| fpr | 0.013 (n=90) | 0.549 (n=90) |
| pr_auc | 0.982 (n=90) | 0.791 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.885 (n=13; 77 not defined) | 0.241 (n=90) |

**margin_mild, injected** (labelled share 0.190)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.939 (n=90) | 0.334 (n=90) |
| recall | 0.933 (n=90) | 1.000 (n=90) |
| f1 | 0.936 (n=90) | 0.496 (n=90) |
| fpr | 0.014 (n=90) | 0.504 (n=90) |
| pr_auc | 0.976 (n=90) | 0.809 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 0.938 (n=16; 74 not defined) | 0.243 (n=90) |

**margin_strong, injected** (labelled share 0.190)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.952 (n=90) | 0.329 (n=90) |
| recall | 0.944 (n=90) | 1.000 (n=90) |
| f1 | 0.947 (n=90) | 0.491 (n=90) |
| fpr | 0.011 (n=90) | 0.512 (n=90) |
| pr_auc | 0.983 (n=90) | 0.788 (n=90) |
| event_detected | 1.000 (n=90) | 1.000 (n=90) |
| delay_months | 0.000 (n=90) | 0.000 (n=90) |
| false_flags_after_share | 1.000 (n=13; 77 not defined) | 0.239 (n=90) |

**receivable_mild, injected** (labelled share 0.189)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.694 (n=90) | 0.294 (n=90) |
| recall | 0.650 (n=90) | 0.993 (n=90) |
| f1 | 0.668 (n=90) | 0.449 (n=90) |
| fpr | 0.066 (n=90) | 0.594 (n=90) |
| pr_auc | 0.778 (n=90) | 0.736 (n=90) |
| event_detected | 0.967 (n=90) | 1.000 (n=90) |
| delay_months | 0.149 (n=87; 3 not defined) | 0.000 (n=90) |
| false_flags_after_share | 0.169 (n=59; 31 not defined) | 0.255 (n=90) |

**receivable_strong, injected** (labelled share 0.190)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.796 (n=90) | 0.309 (n=90) |
| recall | 0.748 (n=90) | 1.000 (n=90) |
| f1 | 0.767 (n=90) | 0.467 (n=90) |
| fpr | 0.045 (n=90) | 0.565 (n=90) |
| pr_auc | 0.864 (n=90) | 0.779 (n=90) |
| event_detected | 0.989 (n=90) | 1.000 (n=90) |
| delay_months | 0.079 (n=89; 1 not defined) | 0.000 (n=90) |
| false_flags_after_share | 0.314 (n=43; 47 not defined) | 0.272 (n=90) |

### By sector (descriptive only)

**manufacturing, injected** (labelled share 0.188)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.895 (n=180) | 0.319 (n=180) |
| recall | 0.881 (n=180) | 0.998 (n=180) |
| f1 | 0.887 (n=180) | 0.478 (n=180) |
| fpr | 0.024 (n=180) | 0.535 (n=180) |
| pr_auc | 0.947 (n=180) | 0.810 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.011 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.569 (n=51; 129 not defined) | 0.258 (n=180) |

**manufacturing, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.169 (n=30) | 0.600 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**retail, injected** (labelled share 0.188)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.823 (n=180) | 0.311 (n=180) |
| recall | 0.793 (n=180) | 1.000 (n=180) |
| f1 | 0.805 (n=180) | 0.470 (n=180) |
| fpr | 0.038 (n=180) | 0.548 (n=180) |
| pr_auc | 0.886 (n=180) | 0.771 (n=180) |
| event_detected | 0.983 (n=180) | 1.000 (n=180) |
| delay_months | 0.079 (n=177; 3 not defined) | 0.000 (n=180) |
| false_flags_after_share | 0.479 (n=72; 108 not defined) | 0.245 (n=180) |

**retail, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.152 (n=30) | 0.635 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**services_saas, injected** (labelled share 0.194)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.879 (n=180) | 0.315 (n=180) |
| recall | 0.858 (n=180) | 0.998 (n=180) |
| f1 | 0.866 (n=180) | 0.475 (n=180) |
| fpr | 0.028 (n=180) | 0.554 (n=180) |
| pr_auc | 0.925 (n=180) | 0.770 (n=180) |
| event_detected | 0.994 (n=180) | 1.000 (n=180) |
| delay_months | 0.028 (n=179; 1 not defined) | 0.000 (n=180) |
| false_flags_after_share | 0.337 (n=52; 128 not defined) | 0.242 (n=180) |

**services_saas, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.170 (n=30) | 0.620 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

### By health (descriptive only)

**healthy, injected** (labelled share 0.188)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.875 (n=180) | 0.316 (n=180) |
| recall | 0.865 (n=180) | 1.000 (n=180) |
| f1 | 0.869 (n=180) | 0.475 (n=180) |
| fpr | 0.028 (n=180) | 0.545 (n=180) |
| pr_auc | 0.925 (n=180) | 0.802 (n=180) |
| event_detected | 0.983 (n=180) | 1.000 (n=180) |
| delay_months | 0.034 (n=177; 3 not defined) | 0.000 (n=180) |
| false_flags_after_share | 0.461 (n=51; 129 not defined) | 0.259 (n=180) |

**healthy, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.175 (n=30) | 0.627 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**stable, injected** (labelled share 0.188)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.900 (n=180) | 0.310 (n=180) |
| recall | 0.889 (n=180) | 0.998 (n=180) |
| f1 | 0.893 (n=180) | 0.468 (n=180) |
| fpr | 0.022 (n=180) | 0.549 (n=180) |
| pr_auc | 0.945 (n=180) | 0.775 (n=180) |
| event_detected | 1.000 (n=180) | 1.000 (n=180) |
| delay_months | 0.022 (n=180) | 0.000 (n=180) |
| false_flags_after_share | 0.351 (n=47; 133 not defined) | 0.234 (n=180) |

**stable, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.156 (n=30) | 0.604 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

**stressed, injected** (labelled share 0.194)

| Measure | Isolation Forest | Rule |
|---|---|---|
| precision | 0.822 (n=180) | 0.320 (n=180) |
| recall | 0.779 (n=180) | 0.998 (n=180) |
| f1 | 0.796 (n=180) | 0.480 (n=180) |
| fpr | 0.040 (n=180) | 0.544 (n=180) |
| pr_auc | 0.887 (n=180) | 0.774 (n=180) |
| event_detected | 0.994 (n=180) | 1.000 (n=180) |
| delay_months | 0.061 (n=179; 1 not defined) | 0.000 (n=180) |
| false_flags_after_share | 0.532 (n=77; 103 not defined) | 0.252 (n=180) |

**stressed, clean**

| Measure | Isolation Forest | Rule |
|---|---|---|
| flagged_share | 0.160 (n=30) | 0.624 (n=30) |
| any_flag | 1.000 (n=30) | 1.000 (n=30) |

## Limitations

- The anomalies are simple step changes made by this project's own generator.
- Three anomaly types, one at a time, one length of 3 months.
- No real company data, so no claim about real-world detection.
- Isolation Forest is fitted on the whole series and so sees later periods; the rule uses earlier periods only.
- Isolation Forest flags about one sixth of the periods it is fitted on by design.
- The rule's PR-AUC ranks by the largest absolute Z-score and does not fully represent flags raised by the IQR test alone.
- Tied ranking scores are ordered by period, earliest first.
- delay_months and false_flags_after_share are averaged only over the series where each is defined, so the two methods' averages, and their difference, can cover different series.
