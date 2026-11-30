# congress-ai-weekly

Weekly emails for the Federal Data Stories newsletter on what Congress did about AI, the federal workforce, permitting reform, nuclear energy, and transparency, ethics and congressional capacity (government transparency and ethics, and Congress's own capacity to govern, in one email).

## Links

- AI news in Congress: [topic page and sign-up](https://data-stories.abigailhaddad.com/congress-ai/), [how this is made](https://data-stories.abigailhaddad.com/congress-ai/#how)
- Federal workforce in Congress: [topic page and sign-up](https://data-stories.abigailhaddad.com/congress-workforce/), [how this is made](https://data-stories.abigailhaddad.com/congress-workforce/#how)
- Transparency, ethics and congressional capacity: [topic page and sign-up](https://data-stories.abigailhaddad.com/congress-transparency/), [how this is made](https://data-stories.abigailhaddad.com/congress-transparency/#how), [methods page](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/methods/congress-transparency.md)

Not on the hub yet:

- Permitting reform in Congress: [how this is made](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/methods/congress-permitting.md)
- Nuclear energy in Congress: [how this is made](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/methods/congress-nuclear.md)

## How it works

- [Workflow](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/.github/workflows/weekly.yml): schedule (which topics it runs), send gate and run options.
- Keyword screens: [AI news](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/ai.py), [federal workforce](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/hiring.py), [permitting](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/permitting.py), [nuclear energy](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/nuclear.py), [transparency, ethics and congressional capacity](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/transparency.py).
- What Claude is told, the labels and the limits, and each topic's name: [AI news](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-ai.yaml), [federal workforce](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-workforce.yaml), [permitting](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-permitting.yaml), [nuclear energy](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-nuclear.yaml), [transparency, ethics and congressional capacity](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-transparency.yaml) (with the committees whose meetings always reach Claude).
- The email's words: [all topics](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/text.yaml); plain-English actions and Coming up are shared with tracker-weekly in [congress-common](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/text.yaml), and the footer line with every topic in [topic-mail](https://github.com/abigailhaddad/topic-mail/blob/main/src/topic_mail/text.yaml).
- [Fetching](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/week.py) (with [CRS reports](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/crs.py), a listed bill's [CBO estimate](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/cbo.py), and for the topics that list them in their settings [GAO legal decisions](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/gao.py) and [ethics committee releases](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/ethics.py)), [classification and checks](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/classify.py), [the email](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/render.py), [exploration sampling](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/explore.py).
- Everything kept each week: [full lists](https://github.com/abigailhaddad/congress-ai-weekly/tree/main/lists).

## Running locally

```bash
pip install -e ".[test]" && pytest -q
export CONGRESS_API_KEY=...   # api.data.gov key, also used for GovInfo
export ANTHROPIC_API_KEY=...
congress-ai --topic congress-ai --mode dry-run --out out/
```

## License

[MIT](LICENSE).
