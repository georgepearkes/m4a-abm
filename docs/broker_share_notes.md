# NAICS 524210 health share: derivation notes

## 1. Economic Census product lines (NAPCS)
Source files (public, no login), saved untouched in data/raw/census/ and read with `python -I`:
- 2022: https://www2.census.gov/programs-surveys/economic-census/data/2022/sector00/EC2200NAPCSINDPRD.zip ; basic: .../2022/sector52/EC2252BASIC.zip
- 2017: https://www2.census.gov/programs-surveys/economic-census/data/2017/sector00/EC1700NAPCSINDPRD.zip ; basic: .../2017/sector52/EC1752BASIC.zip
(The api.census.gov ecnnapcsind endpoint requires a key; not used. The old ecnlines dataset does not exist.)
Filters: GEO_ID 0100000US, NAICS 524210, all establishments. $ thousands.

| NAPCS line | 2017 $K | 2017 % | 2022 $K | 2022 % |
|---|---|---|---|---|
| Total revenue | 137,747,649 | 100 | 194,292,060 | 100 |
| Insurance brokerage and agency services (all) | 132,161,528 | 95.9 | 190,787,137 | 98.2 |
| Life and accident | 11,646,973 | 8.5 | 13,036,797 | 6.7 |
| **Health and medical** | **19,363,930** | **14.1** | **24,066,431** | **12.4** |
| P&C personal | 42,863,334 | 31.1 | 55,037,240 | 28.3 |
| P&C commercial | 42,699,176 | 31.0 | 58,272,850 | 30.0 |
| Annuity | 3,101,588 | 2.3 | 3,389,843 | 1.7 |
| Title | 3,588,018 | 2.6 | 4,394,822 | 2.3 |
| Other insurance | 8,898,509 | 6.5 | 32,589,154 | 16.8 |
| Consulting for insurance | 2,174,540 | 1.6 | 825,080 | 0.4 |
| TPA of health/welfare plans | 219,504 | 0.2 | 268,076 | 0.1 |

Establishments reporting a health line: 64,395 of 136,587 (47%) in 2017; 58,952 of 137,034 (43%) in 2022. Among those, health revenue was 19.4/69.1 = 28% of their receipts (2017), so most are multi-line.
Basic stats: 2017 payroll $48.3B, employees 733,127; 2022 payroll $66.3B, employees 833,835. Payroll/revenue = 35.1% (2017), 34.1% (2022). Revenue per employee $188k / $233k.

Medicare: no split. Medicare Advantage, Medigap and Part D commissions sit inside "Health and medical". Corroboration: Brown/JAMA IM (2026) https://www.brown.edu/news/2026-05-18/medicare-advantage-brokers : MA broker payments about $3.9B (2014) to about $10B (2022); 74% of commissions are renewals. $10B is about 5% of 2022 524210 revenue, about 40% of the health line (upper-ish, includes FMO/call-center payments). MedPAC (Mar 2025) agent background: https://medpac.gov/wp-content/uploads/2024/08/Medicare-agents-MedPAC-03.25sec.pdf (MA renewal max $313, PDP $55 per enrollee).
Other counts found (weak, different scopes): NABIP says 100,000+ members (all benefits/health agents, association claim); CMS Marketplace registered agents 48,069 (PY19); BLS insurance sales agents 568,800 (2024), 62% in agencies. No official count of MA-certified agents or state A&H producer totals found; SNL/IBISWorld not accessed (paywalled).

Recommendation: health_share = 12.4% (2022), range 10-19%. Revenue share is not a job share.

## 2. PERI (Pollin, Heintz, Arno, Wicks-Lim, Ash, Nov 2018)
PDF: https://peri.umass.edu/images/publication/Medicare-For-All-12-5-18.pdf (saved data/raw/peri/). Appendix 6 pp.154-156; text on p.~112-113.
- Table A6.1 counts 7 six-digit NAICS: 524210 agencies/brokerages; 524114 direct health carriers; 524292 TPA; 524298 other related; 524291 claims adjusting; 524130 reinsurance; 525120 health and welfare funds.
- 5 of 7 are mixed-line; PERI applies 40% = direct health carriers 366,609 / all direct carriers 911,183 (QCEW 2017) to them.
- Table A6.3: agencies 803,609 x 40% = 321,444; carriers 366,609 (100%); TPA 190,022 -> 76,009; other related 81,154 -> 32,462; claims 61,628 -> 24,651; reinsurance 27,316 -> 10,926; welfare funds 2,221. Total 834,322.
- 834,322 - 87,400 (80% of the 13.1% aged 60+, retire with bridge) = 746,600 displaced, assumed 100% job loss in insurance industry. 724,700 under 60, 21,900 aged 60+ staying.
- 936,000 is separate: administrative staff at provider sites (1.6M insurance-related admin staff x 65% reduction = ~1.06M redundant, less 122,000 retirees = ~936,000 displaced). Brokers not in it.
- The study also includes just-transition support $ (Table 33).
PERI's broker figure (321k of 803k) is 3x the health revenue share, proxied by carrier headcount rather than agency product data.

Other estimates: no broker-specific split found from EPI (disputes net job loss, argues transition), AHIP/NAHU (no number located; NAHU/NABIP advocacy opposes single payer; Independent Insurance Agents & Brokers notes commission cuts https://www.independentagent.com/?p=8330), or Jayapal bill analyses. IPI (opposed) cites 825,000 agents/brokers total, without a health split. U Michigan estimates quote PERI's 747k.

## 3. Job-loss elasticity
Definition: e = (% of 524210 jobs lost) / (% of 524210 revenue lost to health line).
Considerations:
- Labor share ~34-35% of revenue (payroll only; ~40% with benefits) so revenue loss maps to payroll loss with room for margin absorption: owners/producers take profit/ownership comp not in payroll, so cuts can fall more on margin: pushes e below 1.
- Multi-line dominance (43-47% of establishments have a health line; ~28% of their receipts) lets agencies redeploy CSRs/producers to P&C, and P&C lines grew 2017-22: e < 1.
- Health agency work is service-heavy (low per-policy commission, enrollment, renewals, open-enrollment staffing; MedPAC renewal commission $55-313): jobs per commission dollar above average: e > 1 for specialists/benefits brokers and Medicare agents, who close.
- Single-payer ends the product wholesale, so specialists' health revenue goes to zero, not partial.
Parameter: central 0.8, low 0.5, high 1.1. Not empirically estimated; no study of producer specialization found. Central output: about 10% of jobs (about 100k of 1.0M) vs PERI 40% (about 400k of 1.0M).

## Confidence
Health revenue share: high on the measure (official), moderate on mapping to jobs. Medicare split: not available. Elasticity: low (judgment).
