# Playwright MCP demo

Playwright scripts that log in to the course campus and post to the forum
thread, used to compare a CLI agent and a browser agent in Exercise 2.

## Setup

Set the course credentials in the environment before running a script:

```bash
export MOODLE_USERNAME="your-username"
export MOODLE_PASSWORD="your-password"
npm install
node authenticate-and-respond.js
```

`opencode.json` configures the local LiteLLM proxy. Replace
`replace-with-your-litellm-key` with your proxy key (or remove the `apiKey`
field if your proxy does not need one).

Never commit a real password or API key. The repository's `.gitignore` keeps
`node_modules/` and local `.env` files out of version control.
