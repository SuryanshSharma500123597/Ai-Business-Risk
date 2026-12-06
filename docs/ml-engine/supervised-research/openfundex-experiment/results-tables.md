# OpenFundex experiment: test tables

Generated from `data/processed/supervised/openfundex/test-results.json`. Intervals are 95% company
bootstrap. Alert levels are total alert rates fixed on validation. PR-AUC is average precision.

## Main test: time split

13,325 rows, 4,552 companies, 112 bankruptcies; no-skill PR-AUC 0.0084.

| Model | PR-AUC | 95% | ROC-AUC | 95% | Brier | 95% | ECE | Mean predicted |
|---|---|---|---|---|---|---|---|---|
| Size only | 0.0106 | 0.008 to 0.013 | 0.624 | 0.586 to 0.662 | 0.00837 | 0.00677 to 0.00992 | 0.0065 | 0.0108 |
| Warning signs | 0.0236 | 0.017 to 0.031 | 0.786 | 0.750 to 0.820 | 0.00826 | 0.00671 to 0.00977 | 0.0028 | 0.0112 |
| Logistic Regression | 0.0124 | 0.009 to 0.018 | 0.607 | 0.559 to 0.651 | 0.00851 | 0.00693 to 0.01010 | 0.0050 | 0.0103 |
| HGB | 0.0452 | 0.033 to 0.066 | 0.842 | 0.807 to 0.876 | 0.00875 | 0.00724 to 0.01022 | 0.0051 | 0.0131 |
| CatBoost | 0.0546 | 0.041 to 0.080 | 0.881 | 0.854 to 0.906 | 0.00866 | 0.00722 to 0.01009 | 0.0075 | 0.0157 |

Brier score of a constant at the base rate: 0.00833.

### Threshold fixed for a 5% alert rate on validation

| Model | Alert rate | Recall (95%) | Precision (95%) | FPR (95%) | Specificity (95%) | TP/FP/FN/TN | Alerts per bankruptcy found |
|---|---|---|---|---|---|---|---|
| Size only | 0.029 | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 0.029 (0.026 to 0.033) | 0.971 (0.967 to 0.974) | 0/388/112/12825 | none found |
| Warning signs | 0.000 | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 1.000 (1.000 to 1.000) | 0/0/112/13213 | none found |
| Logistic Regression | 0.045 | 0.098 (0.046 to 0.156) | 0.018 (0.008 to 0.029) | 0.045 (0.040 to 0.050) | 0.955 (0.950 to 0.960) | 11/595/101/12618 | 55.1 |
| HGB | 0.077 | 0.455 (0.366 to 0.550) | 0.050 (0.037 to 0.063) | 0.074 (0.068 to 0.079) | 0.926 (0.921 to 0.932) | 51/973/61/12240 | 20.1 |
| CatBoost | 0.088 | 0.509 (0.417 to 0.598) | 0.049 (0.037 to 0.062) | 0.084 (0.077 to 0.090) | 0.916 (0.910 to 0.923) | 57/1112/55/12101 | 20.5 |

### Threshold fixed for a 10% alert rate on validation

| Model | Alert rate | Recall (95%) | Precision (95%) | FPR (95%) | Specificity (95%) | TP/FP/FN/TN | Alerts per bankruptcy found |
|---|---|---|---|---|---|---|---|
| Size only | 0.069 | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 0.069 (0.063 to 0.075) | 0.931 (0.925 to 0.937) | 0/914/112/12299 | none found |
| Warning signs | 0.055 | 0.214 (0.142 to 0.290) | 0.033 (0.021 to 0.046) | 0.054 (0.049 to 0.058) | 0.946 (0.942 to 0.951) | 24/709/88/12504 | 30.5 |
| Logistic Regression | 0.084 | 0.161 (0.096 to 0.231) | 0.016 (0.009 to 0.024) | 0.083 (0.076 to 0.090) | 0.917 (0.910 to 0.924) | 18/1102/94/12111 | 62.2 |
| HGB | 0.139 | 0.616 (0.527 to 0.709) | 0.037 (0.029 to 0.046) | 0.135 (0.127 to 0.142) | 0.865 (0.858 to 0.873) | 69/1780/43/11433 | 26.8 |
| CatBoost | 0.152 | 0.723 (0.638 to 0.806) | 0.040 (0.032 to 0.049) | 0.148 (0.139 to 0.156) | 0.852 (0.844 to 0.861) | 81/1949/31/11264 | 25.1 |

### PR-AUC differences

| Pair | Difference | 95% |
|---|---|---|
| HGB minus size_only | +0.0347 | +0.0232 to +0.0552 |
| HGB minus warning_signs | +0.0216 | +0.0115 to +0.0405 |
| HGB minus logistic | +0.0328 | +0.0208 to +0.0533 |
| CatBoost minus size_only | +0.0441 | +0.0302 to +0.0691 |
| CatBoost minus warning_signs | +0.0310 | +0.0182 to +0.0546 |
| CatBoost minus logistic | +0.0422 | +0.0282 to +0.0664 |

### Calibration (ten predicted-probability groups: mean predicted / observed)

| Model | Groups, lowest to highest |
|---|---|
| Size only | 0.0056/0.0053; 0.0077/0.0150; 0.0087/0.0165; 0.0096/0.0090; 0.0103/0.0158; 0.0111/0.0075; 0.0118/0.0090; 0.0127/0.0030; 0.0139/0.0030; 0.0162/0.0000 |
| Warning signs | 0.0038/0.0004; 0.0071/0.0042; 0.0132/0.0104; 0.0338/0.0328 |
| Logistic Regression | 0.0001/0.0000; 0.0015/0.0030; 0.0035/0.0090; 0.0054/0.0098; 0.0073/0.0075; 0.0092/0.0135; 0.0113/0.0090; 0.0140/0.0083; 0.0184/0.0105; 0.0321/0.0135 |
| HGB | 0.0033/0.0008; 0.0035/0.0007; 0.0039/0.0008; 0.0044/0.0023; 0.0052/0.0015; 0.0065/0.0038; 0.0081/0.0023; 0.0108/0.0090; 0.0164/0.0180; 0.0692/0.0450 |
| CatBoost | 0.0001/0.0008; 0.0003/0.0000; 0.0007/0.0000; 0.0015/0.0008; 0.0027/0.0000; 0.0046/0.0015; 0.0077/0.0053; 0.0139/0.0083; 0.0283/0.0203; 0.0975/0.0473 |

## Secondary diagnostic: companies separated

2,727 rows, 929 companies, 19 bankruptcies; no-skill PR-AUC 0.0070.

| Model | PR-AUC | 95% | ROC-AUC | 95% | Brier | 95% | ECE | Mean predicted |
|---|---|---|---|---|---|---|---|---|
| Size only | 0.0108 | 0.007 to 0.018 | 0.677 | 0.592 to 0.758 | 0.00694 | 0.00407 to 0.01033 | 0.0067 | 0.0115 |
| Warning signs | 0.0268 | 0.014 to 0.050 | 0.844 | 0.777 to 0.905 | 0.00686 | 0.00408 to 0.01014 | 0.0052 | 0.0121 |
| Logistic Regression | 0.0117 | 0.007 to 0.023 | 0.655 | 0.536 to 0.761 | 0.00696 | 0.00408 to 0.01034 | 0.0045 | 0.0109 |
| HGB | 0.0175 | 0.010 to 0.035 | 0.767 | 0.668 to 0.841 | 0.00839 | 0.00548 to 0.01179 | 0.0110 | 0.0142 |
| CatBoost | 0.0483 | 0.026 to 0.097 | 0.893 | 0.826 to 0.939 | 0.00784 | 0.00516 to 0.01086 | 0.0088 | 0.0153 |

Brier score of a constant at the base rate: 0.00692.

### Threshold fixed for a 5% alert rate on validation

| Model | Alert rate | Recall (95%) | Precision (95%) | FPR (95%) | Specificity (95%) | TP/FP/FN/TN | Alerts per bankruptcy found |
|---|---|---|---|---|---|---|---|
| Size only | 0.031 | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 0.031 (0.023 to 0.040) | 0.969 (0.960 to 0.977) | 0/84/19/2624 | none found |
| Warning signs | 0.000 | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 1.000 (1.000 to 1.000) | 0/0/19/2708 | none found |
| Logistic Regression | 0.050 | 0.053 (0.000 to 0.182) | 0.007 (0.000 to 0.025) | 0.049 (0.039 to 0.060) | 0.951 (0.940 to 0.961) | 1/134/18/2574 | 135.0 |
| HGB | 0.061 | 0.158 (0.000 to 0.348) | 0.018 (0.000 to 0.042) | 0.060 (0.049 to 0.072) | 0.940 (0.928 to 0.951) | 3/163/16/2545 | 55.3 |
| CatBoost | 0.059 | 0.421 (0.200 to 0.652) | 0.050 (0.020 to 0.086) | 0.056 (0.046 to 0.068) | 0.944 (0.932 to 0.954) | 8/153/11/2555 | 20.1 |

### Threshold fixed for a 10% alert rate on validation

| Model | Alert rate | Recall (95%) | Precision (95%) | FPR (95%) | Specificity (95%) | TP/FP/FN/TN | Alerts per bankruptcy found |
|---|---|---|---|---|---|---|---|
| Size only | 0.067 | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) | 0.067 (0.054 to 0.082) | 0.933 (0.918 to 0.946) | 0/182/19/2526 | none found |
| Warning signs | 0.057 | 0.263 (0.077 to 0.500) | 0.032 (0.007 to 0.062) | 0.056 (0.045 to 0.068) | 0.944 (0.932 to 0.955) | 5/151/14/2557 | 31.2 |
| Logistic Regression | 0.091 | 0.158 (0.000 to 0.348) | 0.012 (0.000 to 0.027) | 0.090 (0.075 to 0.106) | 0.910 (0.894 to 0.925) | 3/245/16/2463 | 82.7 |
| HGB | 0.111 | 0.263 (0.077 to 0.471) | 0.016 (0.003 to 0.031) | 0.110 (0.096 to 0.127) | 0.890 (0.873 to 0.904) | 5/299/14/2409 | 60.8 |
| CatBoost | 0.128 | 0.684 (0.462 to 0.875) | 0.037 (0.019 to 0.059) | 0.124 (0.107 to 0.141) | 0.876 (0.859 to 0.893) | 13/335/6/2373 | 26.8 |

### PR-AUC differences

| Pair | Difference | 95% |
|---|---|---|
| HGB minus size_only | +0.0067 | +0.0002 to +0.0212 |
| HGB minus warning_signs | -0.0092 | -0.0252 to +0.0047 |
| HGB minus logistic | +0.0058 | -0.0048 to +0.0195 |
| CatBoost minus size_only | +0.0374 | +0.0159 to +0.0834 |
| CatBoost minus warning_signs | +0.0215 | -0.0013 to +0.0651 |
| CatBoost minus logistic | +0.0365 | +0.0139 to +0.0811 |

### Calibration (ten predicted-probability groups: mean predicted / observed)

| Model | Groups, lowest to highest |
|---|---|
| Size only | 0.0106/0.0037; 0.0111/0.0183; 0.0113/0.0147; 0.0114/0.0073; 0.0115/0.0110; 0.0116/0.0073; 0.0117/0.0037; 0.0118/0.0037; 0.0119/0.0000; 0.0121/0.0000 |
| Warning signs | 0.0033/0.0000; 0.0068/0.0018; 0.0140/0.0071; 0.0418/0.0352 |
| Logistic Regression | 0.0014/0.0000; 0.0049/0.0000; 0.0074/0.0074; 0.0090/0.0073; 0.0102/0.0074; 0.0112/0.0000; 0.0121/0.0110; 0.0134/0.0074; 0.0154/0.0183; 0.0242/0.0110 |
| HGB | 0.0060/0.0000; 0.0076/0.0036; 0.0079/0.0000; 0.0080/0.0000; 0.0085/0.0112; 0.0093/0.0254; 0.0119/0.0110; 0.0665/0.0183 |
| CatBoost | 0.0000/0.0000; 0.0001/0.0000; 0.0003/0.0000; 0.0007/0.0000; 0.0015/0.0037; 0.0029/0.0000; 0.0055/0.0037; 0.0105/0.0000; 0.0248/0.0183; 0.1065/0.0440 |

## Breakdowns (chosen model, 5% threshold)

### sector

| Group | Rows | Bankruptcies | Alerts | FPR | Recall | Precision | PR-AUC |
|---|---|---|---|---|---|---|---|
| agriculture | 100 | 1 | 22 | 0.212 | - | - | - |
| construction | 193 | 3 | 8 | 0.037 | - | - | - |
| manufacturing | 7108 | 65 | 644 | 0.086 | 0.538 | 0.054 | 0.061 |
| mining and oil | 673 | 4 | 33 | 0.049 | - | - | - |
| retail | 747 | 8 | 75 | 0.095 | - | - | - |
| services | 3028 | 20 | 307 | 0.099 | 0.450 | 0.029 | 0.051 |
| transport and utilities | 1125 | 8 | 71 | 0.059 | - | - | - |
| wholesale | 351 | 3 | 9 | 0.023 | - | - | - |

### filing year

| Group | Rows | Bankruptcies | Alerts | FPR | Recall | Precision | PR-AUC |
|---|---|---|---|---|---|---|---|
| 2022 | 3715 | 23 | 243 | 0.063 | 0.391 | 0.037 | 0.064 |
| 2023 | 3628 | 42 | 341 | 0.090 | 0.405 | 0.050 | 0.058 |
| 2024 | 3241 | 31 | 288 | 0.083 | 0.677 | 0.073 | 0.085 |
| 2025 | 2741 | 16 | 297 | 0.105 | - | - | - |

### size quintile of train

| Group | Rows | Bankruptcies | Alerts | FPR | Recall | Precision | PR-AUC |
|---|---|---|---|---|---|---|---|
| 1 | 1606 | 7 | 63 | 0.039 | - | - | - |
| 2 | 2724 | 47 | 349 | 0.124 | 0.362 | 0.049 | 0.046 |
| 3 | 3018 | 36 | 415 | 0.131 | 0.694 | 0.060 | 0.098 |
| 4 | 2826 | 18 | 251 | 0.085 | - | - | - |
| 5 | 3151 | 4 | 91 | 0.028 | - | - | - |

### warning signs

| Group | Rows | Bankruptcies | Alerts | FPR | Recall | Precision | PR-AUC |
|---|---|---|---|---|---|---|---|
| 0 | 4526 | 2 | 0 | 0.000 | - | - | - |
| 1 | 2856 | 12 | 120 | 0.041 | - | - | - |
| 2 | 4327 | 45 | 571 | 0.129 | 0.400 | 0.032 | 0.040 |
| 3 | 883 | 29 | 340 | 0.375 | 0.690 | 0.059 | 0.080 |
| 4 | 733 | 24 | 138 | 0.173 | 0.625 | 0.109 | 0.104 |

### zero or two plus signs

| Group | Rows | Bankruptcies | Alerts | FPR | Recall | Precision | PR-AUC |
|---|---|---|---|---|---|---|---|
| one | 2856 | 12 | 120 | 0.041 | - | - | - |
| two+ | 5943 | 98 | 1049 | 0.170 | 0.541 | 0.051 | 0.057 |
| zero | 4526 | 2 | 0 | 0.000 | - | - | - |

### Companies unseen in train: 4,955 rows, 55 bankruptcies

| Model | PR-AUC |
|---|---|
| Size only | 0.0117 |
| Warning signs | 0.0233 |
| Logistic Regression | 0.0173 |
| HGB | 0.0506 |
| CatBoost | 0.0559 |

## Permutation importance (drop in PR-AUC, chosen model)

| Feature | Validation | Test |
|---|---|---|
| size | 0.1540 | 0.0260 |
| equity | 0.0831 | 0.0222 |
| profitability | 0.0753 | 0.0074 |
| current_liabilities | 0.0660 | 0.0081 |
| working_capital | 0.0517 | 0.0067 |
| margin | 0.0491 | 0.0051 |
| liquidity | 0.0434 | -0.0019 |
| cash | 0.0233 | 0.0039 |
| operating_profitability | 0.0212 | 0.0036 |
| cash_flow | 0.0182 | 0.0044 |
| receivables | 0.0123 | 0.0021 |
| turnover | 0.0120 | 0.0007 |
| accumulated_earnings | 0.0030 | 0.0027 |
| payables | 0.0001 | 0.0007 |

## Leakage and removal checks

| Variant | ROC-AUC | PR-AUC |
|---|---|---|
| Missing-value flags only | 0.500 | 0.0084 |
| Without size | 0.849 | 0.0405 |
| Without equity | 0.849 | 0.0382 |
| Without profitability | 0.876 | 0.0523 |
