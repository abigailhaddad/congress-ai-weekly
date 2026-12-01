Each Wednesday, what Congress did last week about government transparency and ethics (FOIA, records, whistleblowers, inspectors general, ethics, lobbying) and its own capacity (funding, staff, support agencies, rules, oversight): bills, hearings and floor remarks, plus GAO decisions and ethics committee releases.

- Data: [Congress.gov](https://api.congress.gov) for bills, actions and hearings; [GovInfo](https://www.govinfo.gov) for bill text and the Congressional Record.
- Keyword screen: [screen file](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/transparency.py), plus a small random sample from outside it; some committees' meetings always pass.
- Claude: [prompt, labels and limits](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-transparency.yaml); [subject line](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/subject.py).
- Checks: [quote, description and label checks](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/classify.py).
- CRS reports: the week's reports from [Congress.gov](https://api.congress.gov), screened and checked like any item ([crs.py](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/crs.py)).
- CBO estimates: a listed bill's newest estimate, from Congress.gov and [CBO's feed](https://www.cbo.gov/publications/all/rss.xml) ([cbo.py](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/cbo.py)).
- GAO legal decisions: [GAO decisions](https://www.gao.gov/rss/reportslegal.xml) other than bid protests and major-rule reports, checked like any item ([gao.py](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/gao.py)).
- Ethics committees: [House](https://ethics.house.gov/press-releases/) and [Senate](https://www.ethics.senate.gov/public/index.cfm/news) releases, checked like any item ([ethics.py](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/ethics.py)).
- Full lists: [everything kept each week, with quotes](https://github.com/abigailhaddad/congress-ai-weekly/tree/main/lists/congress-transparency).
