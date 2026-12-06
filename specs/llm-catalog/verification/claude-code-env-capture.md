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
- <B> received: POST /v1/oauth/token | body sentinels ['capture-identity-token']
- <B> received: POST /v1/oauth/token | body sentinels ['capture-identity-token']
- the session ended with: API Error: Token exchange failed with status 404: {"error":"not found"}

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
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 12. `apibase-managed` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 13. `identity-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 14. `identity-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing

## 15. `identity-cache-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 16. `organization-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 17. `configdir-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 18. `configdir-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing

## 19. `configdir-managed` (managed)

- exit 1
- <A> received no model request
- <B> received: POST /v1/oauth/token | body sentinels ['capture-identity-token']
- <B> received: POST /v1/oauth/token | body sentinels ['capture-identity-token']
- the session ended with: API Error: Token exchange failed with status 404: {"error":"not found"}

## 20. `profile-placeholder` (placeholder)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer none'}
- <B> received nothing

## 21. `identity-placeholder` (placeholder)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer none'}
- <B> received nothing

## 22. `configdir-placeholder` (placeholder)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer none'}
- <B> received nothing

## 23. `identity-stored-login` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 24. `identity-managed` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Failed to reach token endpoint https://api.anthropic.com/v1/oauth/token: Error [ERR_PROXY_TUNNEL]: Proxy refused to open a tunnel: 403 Forbidden

## 25. `managed-nologin` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: Not logged in · Please run /login

## 26. `identity-managed-notoken` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: API Error: oidc_federation config requires an identity token (set authentication.identity_token, ANTHROPIC_IDENTITY_TOKEN_FILE, or ANTHROPIC_IDENTITY_TOKEN)

## 27. `identity-managed-stored-login` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: API Error: oidc_federation config requires an identity token (set authentication.identity_token, ANTHROPIC_IDENTITY_TOKEN_FILE, or ANTHROPIC_IDENTITY_TOKEN)

## 28. `identity-managed-stored-login-pair` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: API Error: oidc_federation config requires an identity token (set authentication.identity_token, ANTHROPIC_IDENTITY_TOKEN_FILE, or ANTHROPIC_IDENTITY_TOKEN)

## 29. `identity-managed-stored-login-rule` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 30. `identity-managed-stored-login-org` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## Decisions

- `CLAUDE_CODE_EXTRA_BODY`: api=clear managed=clear
- `ANTHROPIC_PROFILE`: api=keep managed=keep
- `CLAUDE_CODE_API_BASE_URL`: api=keep managed=keep
- `ANTHROPIC_CONFIG_DIR`: api=keep managed=keep
- `ANTHROPIC_FEDERATION_RULE_ID`: api=keep managed=keep
- `ANTHROPIC_ORGANIZATION_ID`: api=keep managed=keep
- `ANTHROPIC_WORKSPACE_ID`: api=keep managed=keep
- `ANTHROPIC_SERVICE_ACCOUNT_ID`: api=keep managed=keep
- `ANTHROPIC_SCOPE`: api=keep managed=keep
- `CLAUDE_CODE_FEDERATION_CACHE_DIR`: api=keep managed=keep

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

Batch 2 (account, organization and identity):

- The five workload identity federation settings (`ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`,
  `ANTHROPIC_WORKSPACE_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_SCOPE`) and `CLAUDE_CODE_FEDERATION_CACHE_DIR`
  did nothing to an api launch (runs 13 to 16, 21 and 23): with a bearer token, an api key, the placeholder token
  and a stored login present, <A> got one request for the selected model with the launch's own credential and
  the same headers as the baseline, no identity value reached it and no token exchange was made anywhere.
  Nothing was written to the federation cache directory in run 15, the one that named it. The identity token
  they need is one the launch removes (`ANTHROPIC_IDENTITY_TOKEN`, `ANTHROPIC_IDENTITY_TOKEN_FILE`).
- On a managed launch they are one of Claude Code's own sign-in forms, and they come before a stored login. With
  a token file the session's first connection was for `api.anthropic.com:443`, <A> and <B> untouched (run 24);
  the run ends when the proxy refuses it, so the managed evidence covers that connection only. With no token and
  no stored login, the session contacted nothing, as with no sign-in at all, but it ended asking for an identity
  token where the other ended 'Not logged in' (runs 26 and 25): the settings already decide how it signs in.
  With a stored login, `ANTHROPIC_FEDERATION_RULE_ID` and `ANTHROPIC_ORGANIZATION_ID` together took over from it:
  the session contacted nothing and asked for an identity token (runs 27 and 28). Either one alone left the
  stored login's session as it was (runs 29 and 30). They stay, as `ANTHROPIC_PROFILE` does.
- `ANTHROPIC_CONFIG_DIR` names the store whose `active_config` file selects a profile when `ANTHROPIC_PROFILE`
  is not set. On an api launch that did nothing, with every credential the launch can set (runs 17, 18 and 22).
  On a managed launch the active profile decided the session and sent its token exchange to the profile's
  `base_url` <B> (run 19), the same as `ANTHROPIC_PROFILE` (run 7). That is what the store is for: it holds a
  managed launch's own login, and no run used one that points at Anthropic. It stays on both, as the profile does.
- The profile and the config directory also did nothing with the placeholder token an endpoint with no
  credential gets (runs 20 and 22), which settles the api launch for `ANTHROPIC_PROFILE` in every credential
  mode.
