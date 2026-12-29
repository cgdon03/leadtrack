# Contributing

Bug reports and fixes are welcome.

```
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

- A fix comes with a test that fails without it.
- Customers in tests and demo data are invented: `example.com` addresses and 555 numbers.
- No accounts, no uploads, no build step.
- Keep it small. A new dependency needs a good reason.

Tools, including AI tools, are fine. Say so in the pull request, and only send what you have run and understand.

By sending a change you agree that it is published under the MIT licence.
