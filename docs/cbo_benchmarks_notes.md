# CBO single-payer benchmarks: notes for model design

Companion to `data/processed/cbo_benchmarks.yaml` (every number there carries a page reference).

Sources (printed page numbers):
- **WP** = CBO Working Paper 2020-08 (Dec 2020), file `56811-Single-Payer.pdf`, 209 PDF pages. Budget, NHE, utilization. No macro results.
- **ECON** = CBO Working Paper 2022-02 (Feb 2022, J. Nelson), file `57637-Single-Payer-Systems.pdf`, 56 PDF pages. OLG macro model. No provider employment or health-sector detail. (Dated Feb 2022, not Dec 2020.)

All dollars nominal, calendar 2030. WP assumes enactment 2020, start 2025; ECON assumes start Jan 2021. ECON excludes financing (deficit-neutral by cutting government purchases).

## 1. The five options

| | Opt 1 | Opt 2 | Opt 3 | Opt 4 | Opt 5 |
|---|---|---|---|---|---|
| Payment rates | Higher | Lower | Lower | Higher | Higher |
| Cost sharing | Higher (7.5%) | Higher | None (Rx ~3%) | None | None |
| LTSS | No | No | No | No | Yes |

Payment rates, 2030, % of Medicare FFS (WP p.30-31, 36, 49 Exh 4-1):

| | Higher (1,4,5) | Lower (2,3) |
|---|---|---|
| Hospital | 142 (= 100% of all-payer avg; 58% of private) | 123 (87% of all-payer; 50% of private) |
| Physician/clinical | 120 (100% of all-payer; 75% of private) | 111 (93% of all-payer; 69% of private) |
| Other services | 100 (92% of all-payer) | 100 |
| Retail Rx net price vs current law | -6% all-payer avg (-7% existing brands) | -28% (-30% existing brands) |
| Growth 2025-30 | hospital +2.8%/yr, physician +1.6%/yr | frozen nominal |

Context: under current law private insurers pay hospitals 203% of Medicare in 2020, rising to 245% in 2030; physicians 125% rising to 161% (WP p.47-49). Hospitals face a larger cut than the "% of all-payer" figure suggests for any hospital with a high private share. Providers start at their own 2025 all-payer average and are compressed to one national schedule by 2030 (WP p.32-33), so winners and losers exist within each scenario.

Other common design: ~99% coverage (about 2M of 10M undocumented do not enroll); dental, vision, hearing covered; supplemental DSH/bad-debt payments eliminated; provider opt-out at ~3x Medicare (physician opt-out 0.7/1.3/1.8/1.3/1.3%); Medicaid retained for LTSS only in Options 1-4; payer admin 1.5-1.8% of spending (Opt 5: 102B incl. 21.7B LTSS).

## 2. 2030 budget and NHE (WP p.12, Exh 1-1; p.122, Exh 11-2)

Billions of dollars.

| | Current law | Opt 1 | Opt 2 | Opt 3 | Opt 4 | Opt 5 |
|---|---|---|---|---|---|---|
| Federal subsidies | 2,820 | 4,916 | 4,333 | 4,588 | 5,217 | 5,816 |
| Change | | +2,097 | +1,513 | +1,769 | +2,397 | +2,996 |
| Change, % GDP (ECON p.45) | | 6.8 | 4.9 | 5.7 | 7.7 | 9.7 |
| NHE | 6,631 | 6,473 | 5,888 | 5,981 | 6,589 | 6,922 |
| Change | | -158 | -743 | -650 | -42 | +290 |
| Change, % | | -2 | -11 | -10 | -1 | +4 |
| from payment rates | | -67 | -533 | -508 | -41 | -22 |
| from increased use of care | | +321 | +206 | +272 | +407 | +718 |
| from payer admin cuts | | -411 | -416 | -414 | -409 | -406 |
| OOP spending | 721 | 579 | 577 | 415 | 394 | 255 |
| OOP change % | | -20 | -20 | -42 | -45 | -65 |
| OOP + premiums change % (ECON p.46) | | -35.2 | -35.4 | -53.5 | -55.9 | -71.4 |
| Single payer share of NHE % | | 73 | 71 | 74 | 77 | 84 |
| Federal share of NHE % (incl. discretionary; 47 now) | | 80 | 78 | 81 | 83 | 87 |

Federal savings offsets (WP p.111): Medicare 1,343; employer-based tax subsidy 574; Medicaid/CHIP 736 -> 157 (Opt 1-4) or 0 (Opt 5); marketplace 79; FEHB 36; other 55 -> 8. Discretionary health 312 -> 240 (not in subsidies).

Personal health care spending by service (WP p.129, Exh 11-4), billions (current law 5,662):

| | Hospital | Physician/clinical | Rx | LTSS | Other | Total |
|---|---|---|---|---|---|---|
| Current law | 2,226 | 1,414 | 574 | 425 | 1,022 | 5,662 |
| Opt 1 | 2,355 | 1,547 | 602 | 425 | 986 | 5,915 |
| Opt 2 | 2,027 | 1,424 | 471 | 425 | 987 | 5,334 |
| Opt 3 | 2,039 | 1,457 | 499 | 425 | 1,006 | 5,426 |
| Opt 4 | 2,370 | 1,584 | 643 | 425 | 1,006 | 6,028 |
| Opt 5 | 2,370 | 1,584 | 643 | 756 | 1,006 | 6,359 |

Effect of payment rates alone on spending (Exh 12-1, p.131): hospital 0 / -12 / -12 / 0 / 0 %; physician +2 / -4 / -3 / +3 / +3 %; Rx -6 / -27 / -27 / -6 / -6 %; other -5 / -5 / -4 / -4 / -4 %.

Uninsured: 31M (9%) of 350M under current law; about 2M under every option.

## 3. Demand, supply, unmet demand (WP p.134-135, Exh 12-2)

Percent change vs current-law quantity (at option prices); dollars in brackets.

| | Opt 1 | Opt 2 | Opt 3 | Opt 4 | Opt 5 |
|---|---|---|---|---|---|
| Demand: lower OOP, already insured | 3.6 (200) | 4.0 (205) | 8.0 (412) | 8.2 (459) | 10.4 (585) |
| Demand: newly insured | 0.9 (48) | 0.9 (45) | 1.1 (56) | 1.1 (62) | 4.4 (248) |
| Demand: fewer restrictions | 2.5 (140) | 2.4 (123) | 2.4 (123) | 2.5 (140) | 2.5 (140) |
| **Total demand** | **6.9 (388)** | **7.3 (372)** | **11.5 (591)** | **11.8 (661)** | **17.3 (973)** |
| Supply: payment-rate change | -0.5 (-27) | -2.2 (-114) | -2.2 (-114) | -0.5 (-27) | -0.5 (-27) |
| Supply: provider admin spending saved | 1.4 (79) | 1.1 (55) | 1.1 (55) | 1.4 (79) | 1.4 (79) |
| Supply: clinician admin time saved | 1.3 (72) | 1.3 (64) | 1.2 (64) | 1.3 (72) | 1.3 (72) |
| Supply: fewer restrictions | 2.0 (110) | 1.9 (99) | 1.9 (99) | 1.9 (110) | 1.9 (110) |
| Supply: Rx demand met | 1.2 (65) | 1.0 (53) | 1.6 (81) | 1.9 (105) | 1.9 (105) |
| Supply: LTSS demand met | 0 | 0 | 0 | 0 | 5.5 (312) |
| Initial supply | 5.3 (298) | 3.1 (158) | 3.6 (186) | 6.0 (338) | 11.5 (650) |
| Provider response to initial gap | 0.3 (17) | 0.7 (38) | 1.4 (73) | 1.0 (58) | 1.0 (58) |
| Opt-out providers | 0.1 (6) | 0.2 (9) | 0.2 (13) | 0.2 (10) | 0.2 (10) |
| **Total supply (delivered care)** | **5.7 (321)** | **4.0 (206)** | **5.3 (272)** | **7.2 (407)** | **12.7 (718)** |
| **Unmet demand, pp** | **1.2 (68)** | **3.2 (166)** | **6.2 (319)** | **4.5 (254)** | **4.5 (254)** |
| Unmet share of demand increase (WP p.137; 2, 4, 5 derived) | 17% | 45% | 54% | 38% | 26% |

The delivered-care column is the quantity that drives NHE and federal spending. Unmet demand is a rise relative to current law, which already has unmet demand.

## 4. Macro results (ECON p.47, Table 6; p.45, Table 3), percent vs benchmark, no financing

| 2030 | Opt 1 | Opt 2 | Opt 3 | Opt 4 | Opt 5 |
|---|---|---|---|---|---|
| GDP (2021 / 2025 / 2030) | 0.4/0.6/1.1 | 0.4/0.9/1.8 | -0.2/0.2/1.1 | -0.3/-0.1/0.3 | -0.7/-0.7/-0.3 |
| Economywide productivity | 1.8 | 1.7 | 1.7 | 1.8 | 1.8 |
| After-tax wage rate | 11.5 | 11.4 | 11.7 | 11.8 | 11.5 |
| Nonhealth consumption per capita | 11.3 | 11.4 | 11.7 | 11.5 | 11.8 |
| Avg labor productivity | 1.3 | 2.6 | 2.8 | 1.5 | 0.4 |
| Capital stock | 1.4 | 1.5 | 1.0 | 0.8 | 0.3 |
| Hours per capita | -3.6 | -3.6 | -4.6 | -4.7 | -4.3 |
| Effective labor | -2.1 | -0.9 | -1.9 | -3.2 | -3.8 |
| Output per hour | 1.0 | 1.1 | 1.1 | 1.1 | 1.0 |
| Population | +0.1 | +0.1 | +0.1 | +0.1 | +0.1 |

Table 3 (% of baseline GDP, 2030): govt health spending 6.8 / 4.9 / 5.7 / 7.7 / 9.7; govt revenue +1.0 / 1.1 / 0.9 / 0.9 / 0.7; households' health expenses -3.3 / -3.3 / -3.8 / -3.9 / -4.5; noninvestment purchases -5.7 / -3.9 / -4.8 / -6.8 / -8.9.

Financing (Table 9, p.50; approximate sum of two CBO papers): Opt 2 GDP: alone +1.8, +labor tax -1.4, +flat income tax -1.2, +progressive income tax -2.8. Opt 5: alone -0.3, labor tax -7.5, flat income -6.7, progressive -10.4. Nonhealth consumption per capita: Opt 2 +2.3 to +3.1; Opt 5 -5.1 to -7.0. The financing-only drag is -3.0 to -4.5% GDP (5% of GDP in new revenue) and -6.3 to -10.1% (10% of GDP).

Opt 2 GDP decomposition (p.23, Fig 11; text says total +1.4, Table 6 says +1.8; source inconsistency): compensation to wages +1.2, OOP/premium reduction -3.0, admin +2.4, payment rates +0.9, health +0.5 percentage points. Consumption (+11.3): compensation 5.2, OOP/premium 4.0, admin 1.9, rates 0.2, health -0.1.

Distribution (Tables 7-8): lifetime hours fall most for young low/middle income (birth 2000-2020: -3% to -5%, Opt 5 middle -7.9%); bottom third in Opt 5 rises (+1.9%) because unpaid care becomes paid. Lifetime consumption +1% to +22%, largest for low income and young.

## 5. Methodological points for model design

**Quantity delivered is set by supply, not demand.** For hospital, physician/clinical, and other services, CBO assumes demand exceeds supply under every option, so delivered care = supply (p.15, p.73, p.133). Only drugs (supply = demand always) and Opt 5 LTSS are demand-determined. There is no explicit rationing mechanism; unmet demand shows up as congestion, delays, forgone care, opt-out private contracting, and care abroad (p.20, p.76, p.158).

**Supply function.** Provider supply responds to the change in the AVERAGE payment rate, symmetric and uniform across providers, so winners and losers net out (p.52-53). Point elasticities 0.20 hospital, 0.45 physician/other, 0 drugs (p.53). Hospital -13% average rate -> -2.6% supply; physician -7% -> -3.3% (p.70). The model then adds offsets: (a) provider admin money saved acts as a "shadow price" increase (hospital -2.6% -> -1.6%; physician -3.3% -> -0.8%) (p.69-71); (b) clinician admin time freed (physicians 10% of time, cut 48%; nurses 23%, cut 80%) converted into $12B / $51B of extra care (p.72-73); (c) fewer insurer restrictions raise supply about 2% (half of a 5% utilization jump, p.64-66); (d) providers close 15% (hospitals) / 20% (physicians, other) of the remaining demand-supply gap by expanding capacity (p.74). The net outcome: delivered care RISES in all five options (+4.0% to +12.7%), even Option 2 with a 13% hospital rate cut. The resulting rise in delivered care is the CBO claim most relevant to the employment question, but it is assembled from demand-side and administrative-efficiency assumptions, not from a labor model.

**Provider employment is not modeled.** WP gives no headcount for physicians, nurses, hospital staff, or billing staff. The qualitative treatment (p.54-55, p.159-160): some physicians/nurses might retire or cut hours under lower rates; replaced by new grads and NPs/PAs; hospitals might cut staffing, amenities, services and capital; "CBO does not anticipate major waves of hospital closures" because low-margin low-income-area hospitals gain and bad debt falls. Barriers to physician entry (residency caps, licensure) mean few new doctors by 2030. Practice patterns become less intensive (shorter visits, fewer follow-ups, NP/PA substitution, retail/urgent care). ECON notes the insurance industry (about 400,000 jobs in 2020) is nearly eliminated (p.26) but does not model the transition.

**Admin savings and labor reallocation.** Provider admin spending is 19% / 15% / 9% of net revenue (hospital / physician / other), cut 35% / 40% / 33% (p.69). Payer admin falls $406-416B. ECON converts total payer plus provider admin savings ($533-562B, ~1.8% of GDP) into an immediate, economywide TFP gain of that size; freed resources "flow from the health care sector to other sectors" with no adjustment cost (p.14, p.18). ECON acknowledges the effect "could occur more slowly" and be smaller (p.29), and that the transition may not yield efficiency gains (p.19). The provider-side admin dollar figure is not directly reported. Implied provider admin savings are about $125-150B ($533-562B minus payer cuts), but applying CBO's stated 19/15/9% shares and 35/40/33% cuts to current-law revenue gives about $260B. This mismatch is unreconciled (my calculation; check the WP data file at cbo.gov/publication/56811#data).

**Where hours fall.** All labor-market adjustment in ECON is household labor supply (wealth effect from lower premiums/OOP and higher after-tax wages from compensation shifting to taxable wages). Hours per capita fall 3.6-4.7% in 2030 and effective labor 0.9-3.8%. This is economywide, voluntary, and there is no involuntary unemployment or underemployment, no part-time/full-time structure, and no sectoral labor model (p.11, p.28). Health-sector labor demand is therefore outside ECON entirely, except the Option 5 HCBS channel (unpaid 1,400 hours per user becomes paid; +3.0% aggregate hours; supply fully meets demand at +7/8% wage).

**Payment cut pass-through in ECON.** The NHE reduction from lower payment rates ($508-530B) is split 50/50 between lower wages in the health sector and its supply chain, and higher productivity in providing care; the wage effect disappears as labor markets adjust, leaving productivity (p.14, p.17, p.21). Rate cuts phase in over 2021-2025. This is the only place ECON describes provider income streams: CBO assumes half of the cut is absorbed by wage reductions (not employment) in the short run, then by productivity (same output, fewer inputs) in the long run. Implicitly that means fewer labor hours per unit of health output for Options 2 and 3, which is the opposite of the claim that employment need not fall.

**Wait times and waiting.** CBO reports no wait-time numbers. Congestion is the 1.2-6.2 pp unmet-demand gap. Option 3 (low rates, zero cost sharing) is worst; Option 1 smallest. CBO expects access to improve for the uninsured and high-cost-sharing, and decline for people with low-cost-sharing private insurance in high-congestion areas (p.20, p.158).

**Opt-out.** Physician opt-out 0.7-1.8%, rate 2-3x Medicare, elasticity of supply 0.23. Opt-out OOP spending $57-124B (WP p.142).

**Cost sharing and administration.** Provider admin savings are assumed independent of cost sharing (savings from one billing system outweigh extra rationing costs, p.68). Admin savings would shrink if allocation mechanisms (scheduling platforms) were added (p.20, p.159).

**Long-run supply.** If rates are too low (Opt 2/3: frozen nominal 2025-30), fewer people enter health professions, hospitals might close, investment falls, drug R&D falls (new-drug lifetime revenues -10% under low scenario) (WP p.169-172). Not quantified.

**Uncertainty ranking (WP p.112-117).** Largest: provider supply response to payment rates and demand; then current-law private payment-rate growth; then demand responses; then admin. CBO aims at the middle of the distribution.

**Other items not modeled.** Start-up costs, transition disruption (Medicare PPS history: IPPS smooth, SNF/home health PPS disruptive), displaced admin workers (programs mentioned, p.165-166), state responses, job lock/business dynamism (positive, qualitative), consumption-tax financing.

## 6. Inconsistencies and cautions in the sources

- HCBS wage increase: 7% (ECON) vs 8% (WP). 4% would suffice for supply (WP p.106).
- Payment-rate NHE cut for Opt 2/3: ECON "$508-530B" vs WP -533 / -508.
- Cost-sharing description: WP p.9 says 7.5% is "three-quarters" of current-law average; WP p.37 says "about one-third less."
- Opt 2 GDP: ECON text +1.4%, Table 6 +1.8%; decomposition components sum to +2.0.
- ECON Table 1 is an image in the PDF; use WP Exh 1-1 for the same figures. ECON Table 3 column headers are partly garbled in text extraction (values recorded as printed).
- WP reports 2030 only; no earlier-year NHE path. ECON reports 2021/2025/2030.
