# Spot check, week of 2026-11-16 (checked 2026-11-27)

Three bills from the dry run's screened set, compared field by field with GPO's BILLSTATUS XML
(govinfo.gov/bulkdata/BILLSTATUS, saved here), a separate system from the api.congress.gov calls the
pipeline makes. The congress.gov web pages return 403 to non-browser clients, so they were not fetched.

| item | field | BILLSTATUS | pipeline | match |
|---|---|---|---|---|
| H.R. 7834 | title | Safe Cloud Storage Act | Safe Cloud Storage Act | yes |
| | sponsor | Rep. Lee, Laurel M. [R-FL-15] | Rep. Laurel Lee (R-FL) | yes |
| | introduced | 2026-03-05 | 2026-03-05 | yes |
| | actions Nov 16–22 | 3: passed Senate without amendment by UC (Nov 16, two entries); message sent to the House (Nov 17) | same 3, same text | yes |
| S. 3741 | title | Biosecurity Modernization and Innovation Act of 2026 | same | yes |
| | sponsor | Sen. Cotton, Tom [R-AR] | Sen. Tom Cotton (R-AR) | yes |
| | introduced | 2026-01-29 | 2026-01-29 | yes |
| | actions Nov 16–22 | 4 entries, 3 distinct: ordered reported with an ANS (Nov 18); reported by Sen. Cruz (Nov 20); placed on calendar No. 728 (Nov 20) | the 3 distinct (duplicate dropped by design) | yes |
| H.R. 11064 | title | Data Center Community Empowerment Act of 2026 | same | yes |
| | sponsor | Rep. Liccardo, Sam T. [D-CA-16] | Rep. Sam Liccardo (D-CA) | yes |
| | introduced | 2026-11-18 | 2026-11-18 | yes |
| | actions Nov 16–22 | 3 entries, 2 distinct: introduced; referred to Energy and Commerce | the 2 distinct | yes |

Order of same-day actions differs from BILLSTATUS (the email sorts by date and time); the content matches.

Record: "AI Chips" (CREC-2026-11-16-pt1-PgS5674-2, 172 Cong. Rec. S5674; and CREC-2026-11-20-pt1-PgS5829-3,
S5829). GovInfo's MODS lists one speaking member, Charles E. Schumer, party D, state NY; the section is a
continuation of his remarks with no speaker line of its own. The first version of the attribution code
returned no speaker for it; it now attributes such sections to the sole listed speaking member (test added).
