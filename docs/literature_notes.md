# Literature parameter notes

Companion to `data/processed/literature_params.yaml` (61 keys, 8 sections). Tags: [V] checked when compiled against the source or a reliable secondary; [S] secondary summary only; [M] from memory, not re-verified. Direct fetches of cbo.gov, urban.org and the JAMA abstract failed (403/404/paywall); CBO numbers come through Blahous (Mercatus 2021) and CBO's blog summary. Re-pull CBO WP 2020-08 Tables 1-2 for the exact Option 1 and 2 values.

## Rationale by key

### prices
- **hospital_commercial_to_medicare 2.54.** RAND Round 5.1 (2022 data): 254% overall, inpatient 254-255%, outpatient 279-289%. Low 2.0 matches older KFF/CBO-2020 values (CBO 2.03 in 2020, 2.45 in 2030); high 2.89 is outpatient. [V]
- **physician_commercial_to_medicare 1.43.** KFF 2020 review. Specialty and procedure variation is large. [M]
- **hospital_medicaid_to_medicare 0.80.** No clean published ratio. Base Medicaid FFS ~0.7-0.8, supplemental payments push it to ~1. Calibrate. [M]
- **physician_medicaid_to_medicare 0.72.** Urban/KFF 2019 fee index (primary care 0.67, other 0.77-0.78). [V]
- **ma_to_traditional_medicare 1.14.** MedPAC: 120% (2025), 114% (2026), 122% (2024). Gap shrank because the upcoding estimate was revised. [V]
- **drug_net_price_reduction 0.25.** IRA cycle 1: 22% net; cycle 2: 44% net; CBO options 7-30%; RAND 10%. IRA drugs are unrepresentative, so 25% is a judgement. [V]

### margins and costs
- **hospital margin aggregate 6.5%, median 3%.** MedPAC all-payer margin 2.7% (FY22), 5.1% (FY23), ~6.5% (FY24, snippet). The median is far below the aggregate; IQR -4% to +10%. [V/M]
- **Medicare margin -12.1%.** MedPAC -13% (2023), -12.1% (2024). Efficient hospitals ~-2%. Payment/cost ~0.87. [V]
- **labor share 0.56; physician overhead 0.45; uncompensated care 0.04.** All [M]; the hospitals loader (HCRIS) should override the first and third.

### admin
- **insurer admin+profit 13% of premiums.** MLR floors 85%/80% give 15%/20% ceilings; observed ~12-17%. Himmelstein: insurer overhead 7.9% of NHE. [V/M]
- **Medicare admin 2%; single-payer admin 4%.** Mercatus Table 3: Medicare FFS 2%, all Medicare 8%, Medicaid 8%, Canada/Australia 3%, UK/Sweden/Denmark 2%. Assumptions: CBO 1.5-1.6%, Thorpe/Blahous 4.7%, RAND 5.3%, Urban 6%. [V]
- **BIR shares.** Physician practices ~13% of revenue (Tseng 2018: 3-25% by service, primary care 14.5%; earlier 10-14%) [V via secondary, abstract only]. Hospital BIR 8% is a rough bridge [M, low confidence]; Himmelstein/Jiwani should be re-read.
- **total admin share 27%.** Himmelstein 34.2% of 2017 NHE (broad definition, Canada 17%); McKinsey ~$950B in 2019, ~25% of NHE, 28% of it saveable. [V]

### utilization
- **HIE elasticity -0.2.** Manning 1987; Aron-Dine et al. 2013 suggest -0.1 to -0.2. Moving from ~20% coinsurance to 0 implies +20-30% in the cost-shared slice, more than studies assume for the net. [M]
- **Oregon +25% spending; ED +40%; admissions +30%.** ED and admissions confirmed through summaries; the +25% total is from memory. [V/M]
- **Medicare at 65.** Card-Dobkin-Maestas not re-fetched; treat as cross-check. [M]
- **Study assumptions.** CBO: demand +$591B (Opt 3) / +$661B (Opt 4), 46% / 62% met, utilization added $272B / $407B [V]. RAND: +2.2% Medicare, +2.6% commercial, +25% uninsured, 50% of new demand unmet [V]. Urban: NHE +21% in 2020 (+13% 10-yr) [S]. Mercatus: demand +11-12%, all met [V]. PERI: little net utilization, NHE falls [M].
- **supply_constrained met share 0.50.** Range 0.14 to 1.0. Blahous shows that halving CBO's assumed admin time savings cuts delivered new care to ~14% (lower-bound rates).

### labor
- **ESI pass-through 0.8, 3 years.** Gruber 1994 and Baicker-Chandra 2006 near full; heterogeneity and wage rigidity lower it and slow it. [M]
- **Job lock.** Mobility +15% (Madrian 1994 ~25%, later smaller); early retirement hazard +30% (Gruber-Madrian 30-80%); self-employment +10% (Fairlie et al.). [M, low confidence]
- **Displacement.** PERI: 746,600 insurance workers (table also shows 936,000); Pollin: ~1.8M insurance + provider admin; Jayapal: ~1M; EPI: net effect small. [V via secondary]
- **Transition.** 1% of annual cost for 5 years (Jayapal 2019); 2025 bill has a temporary-worker-assistance section, set-aside unverified. [V via secondary]
- **Supply.** RN wage elasticity 0.3 market level (Staiger-Spetz-Phibbs); physician supply +1.5%/yr limited by GME (~43k PGY-1 slots, +1,200 Medicare slots from 2021/2023 laws); RN ~170k new US-educated graduates per year [M].

### households
- **MPC.** Transitory: 0.65 / 0.45 / 0.25 for Q1 / Q3 / Q5; permanent ~0.95. Jappelli-Pistaferri 0.5 average, Parker, Fagereng et al. [M]
- **Uninsured 27M (8.0%).** Census CPS 2024; rising thereafter. [V]
- **Underinsured 23%; forgone care 7% (NHIS) vs 38-43% (KFF/CF).** Definition drives it. [M]

### coverage
- **Undocumented 14.0M.** Pew 2023 (record; 2022 revised to 11.8M); DHS ~11M. Likely lower now. [V]
- **LTC.** Nursing facilities/CCRC $211B (2023), Medicaid 30.4% of that; Medicaid 61% of all LTSS. LTSS benefit adds ~$0.6T federal in 2030 (CBO Opt 5 minus Opt 4, inferred). [V via secondary]

### fiscal
- CBO: NHE -$0.7T to +$0.3T; federal subsidies +$1.5T to +$3.0T in 2030. [V]
- 10-year federal: Urban $34.0T (2020-29), Mercatus $32.6T (2022-31, Medicare rates), RAND 2019 $2.41T in one year, PERI NHE -9.6%/-11.9%, Yale/Galvani -13.1% ($458B). [S]

## Benchmarks (validation targets)

| Study | Provider payment | Cost sharing | LTC | Utilization | Admin | Drugs | Delta national spend | New federal cost | Jobs |
|---|---|---|---|---|---|---|---|---|---|
| CBO 2020 Opt 3 (2030) | Hosp 123%, phys 111% of Medicare | none | no | demand +$591B, $272B met | payer admin 1.5-1.6% | -30% | about -$0.7T (inferred as lowest) | +$1.77T (2030) | - |
| CBO 2020 Opt 4 | Hosp 142%, phys 120% | none | no | demand +$661B, $407B met | 1.5-1.6% | -7% | negative (-$0.7T to +$0.3T range) | +$2.40T (2030) | - |
| CBO 2020 Opt 5 | Hosp 142% | low | yes | constrained | as above | - | +$0.3T | +$3.0T (2030) | - |
| CBO 2020 Opt 1-2 | 123-142% | substantial | no | lower | - | - | negative | +$1.5T to ~1.8T (2030) | - |
| RAND 2019 (2019) | Hosp 124%, phys 107% | none | partial (home care +200%) | +2.2%/+2.6%/+25% uninsured; 50% unmet | -27.3% (to 6% plans) | -10.9% | +1.8% (+$69B); +9.8% unconstrained | +$2.41T/yr (federal 221%) | - |
| Urban 2019 | Hosp 115%, others 100% | none | no | demand up, no constraint | plans 6% | - | +21% (2020), $52T to $59T over 10yr | +$34.0T (2020-29) | - |
| Mercatus 2018 (Blahous) | Medicare rates (low) to current (high) | none | no | +11-12% demand, all met | plans 4.7% | -12% | +$684B demand (2030) | +$32.6T (2022-31) low; $3.97T-$4.73T in 2030 | - |
| PERI 2018 | Medicare-based | none | no | modest | large savings | yes | -9.6% annual, -11.9% 10-yr | not retrieved | 746,600 insurance jobs (1.8M with provider admin) |
| Yale/Galvani 2020 | Medicare rates | none | - | fewer avoidable ED/hosp | -$102B per paper | yes | -13.1% (-$458B, 2017 base) | n/a | - |

[S] for Urban, PERI and Galvani detail; CBO Opt 1/2 values are inferred from the range.

## Biggest disagreements (scenario dimensions)
1. **Provider payment rates**: Medicare (-60% for hospital commercial) vs 115-142% of Medicare. Swings federal cost by $1-2T per year.
2. **Supply-constrained vs fully met demand**: CBO/RAND vs Urban/Mercatus; Blahous shows delivered care could be as low as 14%.
3. **Payer admin cost**: 1.5% (CBO) to 6% (Urban); provider-side BIR cuts of 30% vs CBO's 80% nurse admin-time cut.
4. **Drug price cut**: 7% to 30% (and 44% in latest IRA cycle for selected drugs).
5. **LTSS inclusion** (+$0.6T federal) and **undocumented coverage** (11-14M).
6. **Wage pass-through** and speed; **job loss** 0.75M to 1.8M versus provider-side hiring offsets.
7. **Moral hazard size**: HIE elasticity -0.2 implies much larger demand increases than study assumptions of 2-12%.
