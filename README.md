# congress-ai-weekly

Two weekly emails for the Federal Data Stories newsletter: what Congress did that might touch AI safety, and what it did that changes the federal workforce.

## Links

- AI safety in Congress: [topic page and sign-up](https://data-stories.abigailhaddad.com/congress-ai/), [how this is made](https://data-stories.abigailhaddad.com/congress-ai/#how)
- Federal workforce in Congress: [topic page and sign-up](https://data-stories.abigailhaddad.com/congress-workforce/), [how this is made](https://data-stories.abigailhaddad.com/congress-workforce/#how)

## How it works

- [Workflow](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/.github/workflows/weekly.yml): schedule, send gate and run options.
- Keyword screens: [AI safety](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/ai.py), [federal workforce](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/topics/hiring.py).
- What Claude is told, the labels and the limits: [AI safety](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-ai.yaml), [federal workforce](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/config/congress-workforce.yaml).
- [Fetching](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/week.py), [classification and checks](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/classify.py), [the email](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/render.py), [exploration sampling](https://github.com/abigailhaddad/congress-ai-weekly/blob/main/src/congress_ai/explore.py).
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
