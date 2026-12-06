# Capture — the variables a --llm launch neither sets nor clears (#540, D-S4-env)

Recorded by `specs/llm-catalog/verification/capture-claude-env.sh` with `2.1.332 (Claude Code)`,
the real binary, in a throwaway home under `env -i`, against two local stubs
(`capture-stub.py`): <A> is the endpoint a launch selected and <B> a decoy that no launch
names. The shapes are `bearer` and `apikey` (an api endpoint: `ANTHROPIC_BASE_URL` set to <A>,
one credential) and `managed` (Claude Code's own login: no base URL, no credential). The
selected model is `capture-main`. Each run is headless:
`-p "Reply with the single word OK." --output-format json --max-turns 1`. Every run goes
through a proxy (`capture-proxy.py`) that refuses each request and logs the host it was meant
for, so nothing left the machine; the only credentials are planted sentinels.

## 1. `baseline` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 2. `extra-body` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-extra-body-model' | auth {'authorization': 'Bearer capture-planted-credential'} | body fields {'capture_marker': 'from-env'}
- <B> received nothing

## 3. `extra-body-quirk` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-extra-body-model' | auth {'authorization': 'Bearer capture-planted-credential'} | body fields {'capture_marker': 'from-env'}
- <B> received nothing

## 4. `profile-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 5. `profile-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing

## 6. `profile-missing` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 7. `profile-managed` (managed)

- exit 1
- <A> received no model request
- <B> received: POST /v1/oauth/token
- <B> received: POST /v1/oauth/token

## 8. `apibase-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 9. `apibase-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing

## 10. `apibase-stored-login` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 11. `managed-baseline` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing

## 12. `apibase-managed` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing

## Decisions

- `CLAUDE_CODE_EXTRA_BODY`: api=clear managed=clear
- `ANTHROPIC_PROFILE`: api=keep managed=keep
- `CLAUDE_CODE_API_BASE_URL`: api=keep managed=keep

- `CLAUDE_CODE_EXTRA_BODY` replaces the model the launch selected and adds body fields of its own,
  with or without the `rejects-dynamic-tools` quirk's `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`
  (runs 2 and 3). It is cleared on an api launch. A managed run cannot show it: the session stops at its
  first refused connection, before any request body, so clearing it on a managed launch is inferred from
  runs 2 and 3.
- `ANTHROPIC_PROFILE` does nothing while a credential is set, and an api launch always sets one
  (an api key, a bearer token, or the placeholder token for `none`): the launch reaches <A> with the
  selected model, a profile that does not exist raises no error, and <B> is never contacted (runs 4 to 6).
  A managed launch sets none, and the profile then decides the session: it went to the profile's
  `base_url` <B> and sent a token exchange there (run 7). That is what a profile does: it is one of Claude
  Code's own sign-in forms, and no run used a profile that points at Anthropic. It stays on both.
- `CLAUDE_CODE_API_BASE_URL` redirected nothing in either shape: not the model request, and not the
  traffic of a stored login with nonessential traffic on (runs 8 to 12). A managed session asked the
  proxy for the same hosts with and without it (runs 11 and 12). Both of those end at the first refused
  connection, so the managed evidence covers that connection only; the api runs complete. It stays.
