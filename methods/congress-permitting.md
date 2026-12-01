Each Wednesday, what Congress did the previous week that changes how federal environmental review and permitting work (NEPA, the Permitting Council, deadlines, lawsuits over permits and the reviews beside them): bills, hearings and floor remarks.

- Data: [Congress.gov](https://api.congress.gov) for bills, actions and hearings; [GovInfo](https://www.govinfo.gov) for bill text and the Congressional Record.
- Keyword screen: [screen file](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/permitting.py), plus a small random sample from outside it.
- Claude: [prompt, labels and limits](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-permitting.yaml); [subject line](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/subject.py).
- Checks: [quote, description and label checks](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/classify.py).
- CRS reports: the week's reports from [Congress.gov](https://api.congress.gov), screened and checked like any item ([crs.py](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/crs.py)).
- CBO estimates: a listed bill's newest estimate, from Congress.gov and [CBO's feed](https://www.cbo.gov/publications/all/rss.xml) ([cbo.py](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/cbo.py)).
- Full lists: [everything kept each week, with quotes](https://github.com/abigailhaddad/congress-ai-weekly/tree/main/lists/congress-permitting).
