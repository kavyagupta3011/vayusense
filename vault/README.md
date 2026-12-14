# Vault

Vault keeps every VayuSense secret. Jenkins reads its secrets with an AppRole that can
only read the paths in `policies/jenkins.hcl`. The data scripts use a short token with the
`data-tools` policy (`policies/data-tools.hcl`), which can only read the API keys.

## Everyday use

```bash
docker compose -f vault/docker-compose.yml up -d   # start (it also starts with Docker)
docker exec vault vault status                     # Sealed: true after a restart
docker exec -it vault vault operator unseal        # paste the unseal key
```

The unseal key and root token are never stored in this repo.

## What is stored

| Path | Keys | Who can read |
|------|------|--------------|
| `secret/vayusense/dockerhub` | `username`, `token` | root, `jenkins` policy |
| `secret/vayusense/jenkins-trigger` | `user`, `token` | root, `jenkins` policy |
| `secret/vayusense/gmail` | `username`, `app_password` | root, `jenkins` policy |
| `secret/vayusense/github-webhook` | `secret` | root, `jenkins` policy |
| `secret/vayusense/github-pat` | `token` | root, `jenkins` policy |
| `secret/vayusense/data-apis` | `purpleair_api_key`, `openaq_api_key` | root, `data-tools` policy |
| `secret/vayusense/elk` | `elastic_password`, `kibana_password`, `logstash_password` | root only |

## Jenkins login (AppRole)

- Role: `jenkins`, policy `jenkins` (see `policies/jenkins.hcl`), token lives 20 minutes
- Jenkins credentials: `vault-role-id` and `vault-secret-id` (Secret text), used by the Ansible roles
- `vault-approle` (Vault App Role Credential), used by the HashiCorp Vault plugin at `http://127.0.0.1:8200`, K/V version 2
- These AppRole logins are the only secrets stored in Jenkins itself: something has to unlock Vault,
  so they can't live inside it. The Secret ID does not expire; the tokens it gives live 20 minutes.

## Jenkins credentials that come from Vault

The HashiCorp Vault plugin reads these at the moment they are used, so Jenkins stores only the path:

| Jenkins ID | Kind | Vault path and key | Used by |
|------------|------|--------------------|---------|
| `gmail-smtp` | Vault Username-Password | `secret/vayusense/gmail` (`username`, `app_password`) | Extended E-mail Notification |
| `github-webhook-secret` | Vault Secret Text | `secret/vayusense/github-webhook` (`secret`) | GitHub plugin, webhook signature check |
| `github-pat-secret` | Vault Secret Text | `secret/vayusense/github-pat` (`token`) | GitHub server setting |

To change one of these secrets, change it in Vault only (`vault kv patch ...`).
For the webhook secret, also paste the new value into GitHub → Settings → Webhooks.

## Root token

The root token is kept outside the repo (in `~/vault-keys.txt`, mode 600), next to the unseal key.
Do not revoke it: since Vault 2.0, `operator generate-root` also needs a valid token,
so revoking the only root token locks admin access out for good.

```bash
docker exec -it vault vault login        # paste the root token, then run admin commands
docker exec vault sh -c 'rm -f ~/.vault-token'   # log the CLI out again when finished
```
