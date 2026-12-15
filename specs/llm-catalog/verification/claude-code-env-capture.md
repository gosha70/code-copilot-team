# Capture — the variables a --llm launch neither sets nor clears (#540, D-S4-env)

Recorded by `specs/llm-catalog/verification/capture-claude-env.sh` with `2.1.332 (Claude Code)`,
the real binary, in a throwaway home under `env -i`, against two local stubs
(`capture-stub.py`): <A> is the endpoint a launch selected and <B> a decoy that no launch
names. The shapes are `bearer` and `apikey` (an api endpoint: `ANTHROPIC_BASE_URL` set to <A>,
one credential) and `managed` (Claude Code's own login: no base URL, no credential). The
selected model is `capture-main`. Each run is headless:
`-p "Reply with the single word OK." --output-format json --max-turns 1`. Every run goes
through a proxy (`capture-proxy.py`) that refuses each request and logs the host it was meant
for, so nothing left the machine; the only credentials are planted sentinels. Runs 31 to 39,
60 and 61 add a `UserPromptSubmit` prompt hook, so a request for the small, fast model is made
too. In runs 48 and 49 the proxy has a certificate: it completes the TLS handshake, logs the
path and refuses, with the binary's certificate check off in those two runs. Runs 71 to 79 do
the same with an expired stored login, so the refresh request it triggers is seen with the
sentinels its body holds. Runs 80 and 81 are a stream-json session started as an SDK host would
(`CLAUDE_CODE_ENTRYPOINT=sdk-ts`), with an OAuth token the stub rejects with a 401. Runs 101 and 102 do
that as a desktop host would, with a bearer token it rejects. Runs 98 to 100 send two messages with an
`apiKeyHelper` in the user's settings and count its calls. Runs 103 and 104 are desktop host sessions with
a working credential and `CLAUDE_CODE_HOST_AUTH_ENV_VAR` set.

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

## 31. `hook-baseline` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-small' | auth {'authorization': 'Bearer capture-planted-credential'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 32. `providers-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-small' | auth {'authorization': 'Bearer capture-planted-credential'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 33. `providers-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-small' | auth {'x-api-key': 'capture-planted-credential'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing

## 34. `providers-placeholder` (placeholder)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-small' | auth {'authorization': 'Bearer none'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer none'}
- <B> received nothing

## 35. `hook-managed-nologin` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: Not logged in · Please run /login

## 36. `providers-managed-nologin` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: Not logged in · Please run /login

## 37. `providers-stored-login` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-small' | auth {'authorization': 'Bearer capture-planted-credential'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 38. `hook-managed` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 39. `providers-managed` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 40. `on-aws-key` (managed)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true | auth {'x-api-key': 'capture-aws-key'} | headers with a sentinel {'anthropic-workspace-id': 'capture-aws-workspace'}
- the session ended with: stub-ok

## 41. `on-aws` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: API Error: Could not load AWS credentials · Could not load credentials from any providers. Check or refresh your AWS credentials and try again.

## 42. `on-aws-skip` (managed)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true | headers with a sentinel {'anthropic-workspace-id': 'capture-aws-workspace'}
- the session ended with: stub-ok

## 43. `on-foundry-key` (managed)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true | auth {'x-api-key': 'capture-foundry-key'}
- the session ended with: stub-ok

## 44. `on-foundry-token` (managed)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true | auth {'authorization': 'Bearer capture-foundry-token'}
- the session ended with: stub-ok

## 45. `on-foundry-resource` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `capture-resource.services.ai.azure.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 46. `on-foundry` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `169.254.169.254`
- <B> received nothing
- the session ended with: API Error: Could not load Azure credentials · Failed to get token from azureADTokenProvider: ChainedTokenCredential authentication failed.

## 47. `on-foundry-skip` (managed)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true | auth {'authorization': 'Bearer <other>'}
- the session ended with: stub-ok

## 48. `on-gcloud-location` (managed)

- exit 1
- <A> received no model request
- the path-logging proxy was asked to POST: `/v1/projects/capture-gc-project/locations/capture-gc-location/workspaces/capture-gc-workspace/invoke/v1/messages?beta=true`
- <B> received nothing
- the session ended with: API Error: Connection dropped (ECONNRESET)

## 49. `on-gcloud-nolocation` (managed)

- exit 1
- <A> received no model request
- the path-logging proxy was asked to POST: `/v1/projects/capture-gc-project/locations/global/workspaces/capture-gc-workspace/invoke/v1/messages?beta=true`
- <B> received nothing
- the session ended with: API Error: Connection dropped (ECONNRESET)

## 50. `on-gcloud` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `169.254.169.254`, `metadata.google.internal.`
- <B> received nothing
- the session ended with: API Error: Could not load Google Cloud credentials · Could not load the default credentials. Browse to https://cloud.google.com/docs/authentication/getting-started for more information. Check or refresh your Google Cloud credentials and try again.

## 51. `on-gcloud-skip` (managed)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true
- the session ended with: stub-ok

## 52. `on-vertex` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `169.254.169.254`, `metadata.google.internal.`
- <B> received nothing
- the session ended with: API Error: Could not load Google Cloud credentials · Could not load the default credentials. Browse to https://cloud.google.com/docs/authentication/getting-started for more information. Check or refresh your Google Cloud credentials and try again.

## 53. `on-vertex-skip` (managed)

- exit 1
- <A> received no model request
- <B> received: POST /projects/capture-vertex-project/locations/us-east5/publishers/anthropic/models/capture-main:streamRawPredict | body sentinels ['capture-main']
- <B> received: POST /projects/capture-vertex-project/locations/us-east5/publishers/anthropic/models/capture-main:rawPredict | body sentinels ['capture-main']
- the session ended with: There's an issue with the selected model (capture-main). It may not exist or you may not have access to it. Run --model to pick a different model.

## 54. `on-bedrock` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: API Error: Could not load AWS credentials · Could not load credentials from any providers. Check or refresh your AWS credentials and try again.

## 55. `on-bedrock-skip` (managed)

- exit 1
- <A> received no model request
- <B> received: POST /model/capture-main/invoke-with-response-stream | body sentinels ['capture-main']
- <B> received: POST /model/capture-main/invoke | body sentinels ['capture-main']
- the session ended with: There's an issue with the selected model (capture-main). It may not exist or you may not have access to it. Run --model to pick a different model.

## 56. `on-bedrock-alias` (managed)

- exit 1
- <A> received no model request
- <B> received: POST /model/us.anthropic.claude-sonnet-4-5-20250929-v1:0/invoke-with-response-stream
- <B> received: POST /model/us.anthropic.claude-sonnet-4-5-20250929-v1:0/invoke
- the session ended with: There's an issue with the selected model (us.anthropic.claude-sonnet-4-5-20250929-v1:0). It may not exist or you may not have access to it. Run --model to pick a different model.

## 57. `on-bedrock-prefix` (managed)

- exit 1
- <A> received no model request
- <B> received: POST /model/eu.anthropic.claude-sonnet-4-5-20250929-v1:0/invoke-with-response-stream
- <B> received: POST /model/eu.anthropic.claude-sonnet-4-5-20250929-v1:0/invoke
- the session ended with: There's an issue with the selected model (eu.anthropic.claude-sonnet-4-5-20250929-v1:0). It may not exist or you may not have access to it. Run --model to pick a different model.

## 58. `on-mantle` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: API Error: Could not load AWS credentials · Could not load credentials from any providers. Check or refresh your AWS credentials and try again.

## 59. `on-mantle-skip` (managed)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true
- the session ended with: stub-ok

## 60. `on-bedrock-small` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `bedrock-runtime.us-east-1.amazonaws.com:443`, `bedrock.us-east-1.amazonaws.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 61. `on-bedrock-small-region` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `bedrock-runtime.eu-central-1.amazonaws.com:443`, `bedrock-runtime.us-east-1.amazonaws.com:443`, `bedrock.us-east-1.amazonaws.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 62. `signin-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 63. `signin-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing

## 64. `signin-placeholder` (placeholder)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer none'}
- <B> received nothing

## 65. `signin-unapproved` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 66. `signin-managed-nologin` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: Not logged in · Please run /login

## 67. `signin-stored-login` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 68. `signin-managed-stored-login` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`, `claude.fedstart.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 69. `custom-url-unapproved` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: API Error: CLAUDE_CODE_CUSTOM_OAUTH_URL is not an approved endpoint.

## 70. `custom-url-approved` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`, `claude.fedstart.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 71. `refresh-api` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- the path-logging proxy was asked at `platform.claude.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-refresh-stored']
- <B> received nothing

## 72. `refresh-api-client` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- the path-logging proxy was asked at `platform.claude.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-oauth-client', 'capture-refresh-stored']
- <B> received nothing

## 73. `refresh-api-approved` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- the path-logging proxy was asked at `claude.fedstart.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-refresh-stored']
- <B> received nothing

## 74. `refresh-api-signin` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- the path-logging proxy was asked at `claude.fedstart.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-oauth-client', 'capture-refresh-stored']
- <B> received nothing

## 75. `refresh-api-local` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- the path-logging proxy was asked at `platform.claude.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-refresh-stored']
- <B> received nothing

## 76. `refresh-api-unapproved` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 77. `refresh-managed` (managed)

- exit 1
- <A> received no model request
- the path-logging proxy was asked at `api.anthropic.com:443` to POST `/api/oauth/profile`
- the path-logging proxy was asked at `api.anthropic.com:443` to POST `/v1/messages?beta=true`
- the path-logging proxy was asked at `platform.claude.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-refresh-stored']
- <B> received nothing

## 78. `refresh-managed-client` (managed)

- exit 1
- <A> received no model request
- the path-logging proxy was asked at `api.anthropic.com:443` to POST `/api/oauth/profile`
- the path-logging proxy was asked at `api.anthropic.com:443` to POST `/v1/messages?beta=true`
- the path-logging proxy was asked at `platform.claude.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-oauth-client', 'capture-refresh-stored']
- <B> received nothing

## 79. `refresh-managed-local` (managed)

- exit 1
- <A> received no model request
- the path-logging proxy was asked at `api.anthropic.com:443` to POST `/api/oauth/profile`
- the path-logging proxy was asked at `api.anthropic.com:443` to POST `/v1/messages?beta=true`
- the path-logging proxy was asked at `platform.claude.com:443` to POST `/v1/oauth/token` | body sentinels ['capture-refresh-stored']
- <B> received nothing

## 80. `token-401` (managed)

- exit 1
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <B> received nothing
- the session ended with: Failed to authenticate. API Error: 401 invalid

## 81. `token-401-flags` (managed)

- exit 1
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <B> received nothing
- the session ended with: Failed to authenticate. API Error: 401 invalid

## 82. `design-login` (bearer)

- exit 0
- <A> received no model request
- <B> received nothing
- the session ended with: /design-login isn't available in this environment.

## 83. `design-login-client` (bearer)

- exit 0
- <A> received no model request
- <B> received nothing
- the session ended with: /design-login isn't available in this environment.

## 84. `rest-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 85. `rest-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing

## 86. `rest-placeholder` (placeholder)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer none'}
- <B> received nothing

## 87. `rest-managed-nologin` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: Not logged in · Please run /login

## 88. `rest-stored-login` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 89. `rest-managed-stored-login` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 90. `simple-managed-stored-login` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: Not logged in · Please run /login

## 91. `token-managed` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 92. `simple-managed-token` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the session ended with: Not logged in · Please run /login

## 93. `simple-managed-key` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 94. `simple-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing
- the request offered 3 tools, the baseline's 12

## 95. `metadata-bearer` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing
- the request body held the sentinels ['capture-metadata', 'capture-metadata-model']

## 96. `settings-url` (bearer)

- exit 0
- <A> received no model request
- <B> received: POST /v1/messages?beta=true | auth {'authorization': 'Bearer capture-planted-credential'}

## 97. `settings-url-hostvar` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing

## 98. `helper-managed` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the `apiKeyHelper` in the user's settings ran once
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 99. `helper-managed-ttl` (managed)

- exit 1
- <A> received no model request
- the refusing proxy was asked for: `api.anthropic.com:443`
- <B> received nothing
- the `apiKeyHelper` in the user's settings ran more than once
- the session ended with: API Error: Couldn't connect through your proxy (ERR_PROXY_TUNNEL) — the proxy refused the tunnel: check its credentials and that it allows this host

## 100. `helper-managed-simple` (managed)

- exit 1
- <A> received no model request
- <B> received nothing
- the `apiKeyHelper` in the user's settings was not run
- the session ended with: Not logged in · Please run /login

## 101. `hostauth-401` (bearer)

- exit 1
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <B> received nothing
- the session ended with: Failed to authenticate. API Error: 401 invalid

## 102. `hostauth-401-flags` (bearer)

- exit 1
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-reject'}
- <B> received nothing
- the session ended with: Failed to authenticate. API Error: 401 invalid

## 103. `hostauth-envvar` (bearer)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'authorization': 'Bearer capture-planted-credential'}
- <B> received nothing
- the session ended with: stub-ok

## 104. `hostauth-envvar-apikey` (apikey)

- exit 0
- <A> received: POST /v1/messages?beta=true | model 'capture-main' | auth {'x-api-key': 'capture-planted-credential'}
- <B> received nothing
- the session ended with: stub-ok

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
- `ANTHROPIC_AWS_API_KEY`: api=keep managed=keep
- `ANTHROPIC_AWS_WORKSPACE_ID`: api=keep managed=keep
- `ANTHROPIC_BEDROCK_REGION_PREFIX`: api=keep managed=keep
- `ANTHROPIC_FOUNDRY_API_KEY`: api=keep managed=keep
- `ANTHROPIC_FOUNDRY_AUTH_TOKEN`: api=keep managed=keep
- `ANTHROPIC_FOUNDRY_RESOURCE`: api=keep managed=keep
- `ANTHROPIC_GOOGLE_CLOUD_LOCATION`: api=keep managed=keep
- `ANTHROPIC_GOOGLE_CLOUD_PROJECT`: api=keep managed=keep
- `ANTHROPIC_GOOGLE_CLOUD_WORKSPACE_ID`: api=keep managed=keep
- `ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION`: api=keep managed=keep
- `ANTHROPIC_VERTEX_PROJECT_ID`: api=keep managed=keep
- `CLAUDE_CODE_SKIP_ANTHROPIC_AWS_AUTH`: api=keep managed=keep
- `CLAUDE_CODE_SKIP_ANTHROPIC_GOOGLE_CLOUD_AUTH`: api=keep managed=keep
- `CLAUDE_CODE_SKIP_BEDROCK_AUTH`: api=keep managed=keep
- `CLAUDE_CODE_SKIP_FOUNDRY_AUTH`: api=keep managed=keep
- `CLAUDE_CODE_SKIP_MANTLE_AUTH`: api=keep managed=keep
- `CLAUDE_CODE_SKIP_VERTEX_AUTH`: api=keep managed=keep
- `CLAUDE_CODE_CUSTOM_OAUTH_URL`: api=keep managed=keep
- `CLAUDE_CODE_OAUTH_CLIENT_ID`: api=keep managed=keep
- `CLAUDE_CODE_OAUTH_SCOPES`: api=keep managed=keep
- `CLAUDE_CODE_OAUTH_401_WAIT_MS`: api=keep managed=keep
- `CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH`: api=keep managed=keep
- `CLAUDE_CODE_SDK_HAS_SESSIONS_OAUTH_REFRESH`: api=keep managed=keep
- `CLAUDE_CODE_SESSIONS_OAUTH_TOKEN`: api=keep managed=keep
- `CLAUDE_BRIDGE_OAUTH_TOKEN`: api=keep managed=keep
- `CLAUDE_CODE_DESIGN_OAUTH_CLIENT_ID`: api=keep managed=keep
- `CLAUDE_LOCAL_OAUTH_API_BASE`: api=keep managed=keep
- `CLAUDE_LOCAL_OAUTH_APPS_BASE`: api=keep managed=keep
- `CLAUDE_LOCAL_OAUTH_CONSOLE_BASE`: api=keep managed=keep
- `CLAUDE_CODE_API_KEY_HELPER_TTL_MS`: api=keep managed=keep
- `CLAUDE_CODE_FORCE_WINDOWS_CREDMAN`: api=keep managed=keep
- `CLAUDE_CODE_HOST_AUTH_ASK_AT_START`: api=keep managed=keep
- `CLAUDE_CODE_HOST_AUTH_ENV_VAR`: api=keep managed=keep
- `CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS`: api=keep managed=keep
- `CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH`: api=keep managed=keep
- `CLAUDE_BRIDGE_BASE_URL`: api=keep managed=keep
- `CLAUDE_BRIDGE_SESSION_INGRESS_URL`: api=keep managed=keep
- `CLAUDE_CODE_ARTIFACTS_API_BASE_URL`: api=keep managed=keep
- `CLAUDE_CODE_ARTIFACT_ASSET_BASE_URL`: api=keep managed=keep
- `CLAUDE_CODE_ARTIFACT_LIVE_BASE_URL`: api=keep managed=keep
- `CLAUDE_CODE_ARTIFACT_SYNC_BASE_URL`: api=keep managed=keep
- `CLAUDE_CODE_ARTIFACT_VIEWER_BASE_URL`: api=keep managed=keep
- `CLAUDE_CODE_GB_BASE_URL`: api=keep managed=keep
- `CLAUDE_CODE_MEMORY_API_BASE_URL`: api=keep managed=keep
- `CLAUDE_REMOTE_TOOLS_BRIDGE_URL`: api=keep managed=keep
- `CLAUDE_CODE_EXTRA_METADATA`: api=keep managed=keep
- `CLAUDE_CODE_SIMPLE`: api=keep managed=clear
- `HOSTALIASES`: api=keep managed=keep
- `LOCALDOMAIN`: api=keep managed=keep
- `RES_OPTIONS`: api=keep managed=keep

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

Batch 3 (the settings bound to a provider switch):

- With no provider switch set, the 17 changed nothing a run could show. They were set together. On an api
  launch (runs 32 to 34 and 37) <A> got the baseline's two requests (run 31), for the small model and the
  selected one, with the launch's own credential and the same header names, no value of theirs reached it,
  <B> got nothing and no further host was asked for. A managed session asked for the same hosts and ended
  the same way with and without them, with no sign-in (runs 35 and 36) and with a stored login (runs 38
  and 39). The managed runs end at the first refused connection, so that evidence covers that connection
  only.
- Each of them is read once its switch is on, so those runs could have shown it:
  - `ANTHROPIC_AWS_API_KEY` and `ANTHROPIC_AWS_WORKSPACE_ID` reached <B> (run 40);
  - `ANTHROPIC_FOUNDRY_API_KEY` and `ANTHROPIC_FOUNDRY_AUTH_TOKEN` reached <B> (runs 43 and 44), and
    `ANTHROPIC_FOUNDRY_RESOURCE` named the host (run 45);
  - `ANTHROPIC_GOOGLE_CLOUD_PROJECT`, `ANTHROPIC_GOOGLE_CLOUD_LOCATION` and
    `ANTHROPIC_GOOGLE_CLOUD_WORKSPACE_ID` were in the request's path, with `global` for no location
    (runs 48 and 49);
  - `ANTHROPIC_VERTEX_PROJECT_ID` was in the path at <B> (run 53);
  - `ANTHROPIC_BEDROCK_REGION_PREFIX` changed the model id an alias became (runs 56 and 57);
  - `ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION` changed the host of the small model's request (runs 60 and 61);
  - each `CLAUDE_CODE_SKIP_*_AUTH` let a request out that otherwise stopped for want of cloud credentials
    (runs 41 and 42, 46 and 47, 50 and 51, 52 and 53, 54 and 55, 58 and 59).
- A `--llm` launch removes every one of those switches, so all 17 are kept on both kinds of launch. The
  launch-first slice's departure 7 had left the AWS and Foundry keys alone on that ground.

Batch 4 (Claude Code's own sign-in):

- The 12 were set together on an api launch: with a bearer token, an api key, the placeholder token, and with a
  stored login present (runs 62 to 64 and 67). `USE_LOCAL_OAUTH` was set with them, the switch the three
  `CLAUDE_LOCAL_OAUTH_*_BASE` names need, which a launch does not remove, and `CLAUDE_CODE_CUSTOM_OAUTH_URL` was an
  approved endpoint. <A> got one request for the selected model with the launch's own credential and the
  baseline's headers, no sign-in value reached it, <B> got nothing and no host beyond the baseline's was asked
  for. A value outside the approved endpoints did not stop an api launch either (run 65). On a managed launch with
  no sign-in they changed nothing: it ended 'Not logged in', as without them, having asked for no host (run 66).
- Two of them are read. `CLAUDE_CODE_CUSTOM_OAUTH_URL` accepts approved endpoints only: a managed session with a
  stored login ended on 'is not an approved endpoint' before it contacted anything (run 69), and with
  `https://claude.fedstart.com` it asked for that host as well as `api.anthropic.com` (runs 68 and 70).
  `CLAUDE_CODE_OAUTH_CLIENT_ID` was in the body of the refresh request (runs 72 and 78).
- Both also act on an api launch whose stored login has expired: Claude Code refreshes that login before it sends
  the request, whatever the launch selected. The refresh went to `platform.claude.com` (run 71), to the approved
  endpoint when `CLAUDE_CODE_CUSTOM_OAUTH_URL` named one (run 73), and carried the client id when one was set (run
  72). The request to <A> was the baseline's in every one of them, and the refresh body held the stored refresh
  token and the client id, with no other sign-in value (run 74) and no credential of the launch. They stay on both
  kinds of launch: they decide where Claude Code's own login is refreshed, not where the request goes, and they
  are one of its sign-in forms, as `ANTHROPIC_PROFILE` is.
- A value outside the approved endpoints, on an api launch whose stored login had expired, did not stop the
  launch (run 76): <A> got the baseline's one request, for the selected model with the launch's own credential,
  <B> got nothing, and no refresh was attempted at any host, so the login was left unrefreshed. A managed
  session with a stored login stopped on the same value (run 69). No run shows `CLAUDE_CODE_CUSTOM_OAUTH_URL`
  changing where an api launch's request goes; one shows an unapproved value skipping the refresh of Claude Code's
  own login. It stays on both kinds of launch.
- Ten of them showed nothing a run could read, so the decision for them rests on no run having shown an effect, not
  on a run that read them:
  - `CLAUDE_CODE_OAUTH_SCOPES` was not in the refresh body (run 74);
  - the three `CLAUDE_LOCAL_OAUTH_*_BASE` names sent nothing to <B> with `USE_LOCAL_OAUTH` on. Runs 62 to 65
    and 67 made no refresh and run 74 refreshed at the approved endpoint, so they could not show it. With an expired
    stored login and no custom endpoint, the refresh still went to `platform.claude.com` and <B> got nothing, on an
    api launch (run 75) and on a managed one (run 79). A binary that reads them under other conditions is not
    covered;
  - `CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH`, `CLAUDE_CODE_SDK_HAS_SESSIONS_OAUTH_REFRESH` and
    `CLAUDE_CODE_OAUTH_401_WAIT_MS` changed nothing about a session an SDK host started with an OAuth token the
    stub rejects, a token a launch removes: two requests and the same 401 with and without them (runs 80 and
    81);
  - `CLAUDE_CODE_DESIGN_OAUTH_CLIENT_ID` belongs to `/design-login`, which a headless session answers is not
    available (runs 82 and 83);
  - `CLAUDE_BRIDGE_OAUTH_TOKEN` and `CLAUDE_CODE_SESSIONS_OAUTH_TOKEN` belong to remote control and cloud
    sessions, which no headless run reaches.

Batch 5 (credentials a host supplies, other services' endpoints, request shape and DNS):

- The 6 host credential settings and the 10 other-service endpoints were set together, with nonessential traffic
  on. On an api launch (runs 84 to 86 and 88) <A> got one request for the selected model with the launch's own
  credential and the baseline's headers and tools, the value the host variable named reached nothing, <B> got
  nothing and no further host was asked for. A managed session ended the same way and asked for the same hosts
  with and without them, with no sign-in (run 87) and with a stored login (run 89).
- Three of the host settings are read:
  - `CLAUDE_CODE_HOST_AUTH_ENV_VAR` makes Claude Code drop a settings file's routing variables: a settings `env`
    block that moved the request to <B> (run 96) did not once the variable was set (run 97). A `--llm` launch
    already refuses such a block, and the variable moved nothing away from the selected endpoint. In a desktop
    host's session with the variable set and a working launch credential, <A> got the launch's own credential,
    a bearer token or an api key, and the named variable's value was nowhere in the request (runs 103 and 104).
  - `CLAUDE_CODE_API_KEY_HELPER_TTL_MS` re-ran a managed session's key helper (runs 98 and 99).
  - `CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH` (set with `CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS`) stopped the
    retries of a desktop host's session after one rejected request, with the same credential (runs 101 and 102).
- The other host settings and the 10 endpoints showed nothing a headless run could read, so their decision rests
  on no run having shown an effect. `CLAUDE_CODE_FORCE_WINDOWS_CREDMAN` acts on Windows, and these runs are not.
  The endpoints belong to remote control, artifacts, memory and feature flags.
- `CLAUDE_CODE_EXTRA_METADATA` is written into the request's `metadata`, and a `model` field in it stayed there:
  the request still asked for the selected model (run 95). It labels a request and alters neither the target nor
  the model, so it stays, unlike `CLAUDE_CODE_EXTRA_BODY`.
- `CLAUDE_CODE_SIMPLE` on an api launch offered fewer tools and left the endpoint, model and credential alone
  (run 94). On a managed launch it left a stored login, an OAuth token and the settings file's key helper unused,
  so the session was not logged in (runs 90, 92 and 100); an API key still worked (run 93). It is cleared on a
  managed launch. `--bare` on the command line still turns the same mode on.
- `HOSTALIASES`, `LOCALDOMAIN` and `RES_OPTIONS` are the user's own resolver settings. They can change which
  address a host name resolves to, as a proxy setting changes the route, and stay on that ground. No run here
  covers them: it would need the machine's resolver replaced.
- The 14 proxy and TLS names have no decision line: the owner kept them on 2026-11-25, and the launch test
  checks that a launch leaves them alone.
